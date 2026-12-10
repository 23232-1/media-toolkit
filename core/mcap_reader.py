# -*- coding: utf-8 -*-
"""MCAP 解析核心：读取视频通道时长、帧数、起止时间。

只依赖标准库（可选 zstandard / lz4 用于解压 Chunk）。
"""

import mmap
import os
import struct
import time

MAGIC = b"\x89MCAP0\r\n"

OP_HEADER = 0x01
OP_FOOTER = 0x02
OP_SCHEMA = 0x03
OP_CHANNEL = 0x04
OP_MESSAGE = 0x05
OP_CHUNK = 0x06
OP_DATA_END = 0x0F
OP_STATISTICS = 0x0B


def _sane_ns(v):
    return 1_000_000_000_000_000_000 < v < 2_500_000_000_000_000_000


class ChannelStat:
    __slots__ = ("cid", "topic", "encoding", "schema", "count", "t0", "t1")

    def __init__(self, cid, topic, encoding, schema):
        self.cid = cid
        self.topic = topic
        self.encoding = encoding
        self.schema = schema
        self.count = 0
        self.t0 = None
        self.t1 = None

    def add(self, ts):
        if self.t0 is None or ts < self.t0:
            self.t0 = ts
        if self.t1 is None or ts > self.t1:
            self.t1 = ts
        self.count += 1

    @property
    def duration(self):
        if self.t0 is None or self.t1 is None:
            return 0.0
        return (self.t1 - self.t0) / 1e9

    @property
    def fps(self):
        d = self.duration
        return (self.count - 1) / d if d > 0 else 0.0

    @property
    def is_video(self):
        t = self.topic.lower()
        s = (self.schema or "").lower()
        return ("video" in t or "image" in t or "camera" in t
                or "compressedvideo" in s or "compressedimage" in s)


class FileResult:
    def __init__(self, path):
        self.path = path
        self.name = os.path.basename(path)
        self.size = 0
        self.error = None
        self.span = None          # (t0, t1) 全文件跨度
        self.channels = []        # list[ChannelStat]
        self.chunk_count = 0
        self.compressed_chunks = 0
        self.elapsed = 0.0
        self.fast = False        # True = 只读了 summary，通道起止为全局值

    @property
    def videos(self):
        v = [c for c in self.channels if c.is_video]
        return v

    @property
    def duration(self):
        """以视频通道为准的时长；无视频则用全文件跨度。"""
        vids = self.videos
        if vids:
            return max(c.duration for c in vids)
        if self.span:
            return (self.span[1] - self.span[0]) / 1e9
        return 0.0


def _read_footer(mm, size):
    if size < 37:
        return None
    tail = mm[size - 37:size]
    if tail[29:] != MAGIC or tail[0] != OP_FOOTER:
        return None
    return struct.unpack_from("<QQI", tail, 9)


def _summary_stats(mm, start, stop):
    """从 summary 区读 Statistics，返回 (t0, t1) 或 None。"""
    pos = start
    while pos + 9 <= stop:
        op = mm[pos]
        (ln,) = struct.unpack_from("<Q", mm, pos + 1)
        body = pos + 9
        if op == OP_STATISTICS:
            p = mm[body:body + ln]
            for off in (24, 25, 26):
                if off + 16 <= len(p):
                    t0, t1 = struct.unpack_from("<QQ", p, off)
                    if _sane_ns(t0) and _sane_ns(t1) and t1 > t0:
                        return t0, t1
            return None
        pos = body + ln
    return None


def _decompress(comp, buf, usize):
    try:
        if comp == b"zstd" or comp == b"ZSTD":
            import zstandard
            return zstandard.ZstdDecompressor().decompress(buf, max_output_size=max(usize, len(buf) * 8))
        if comp == b"lz4":
            import lz4.frame
            return lz4.frame.decompress(buf)
    except Exception:
        return None
    return None


def _parse_channel(buf, body, ln):
    cid, sid = struct.unpack_from("<HH", buf, body)
    r = body + 4
    n = struct.unpack_from("<I", buf, r)[0]
    topic = bytes(buf[r + 4:r + 4 + n]).decode("utf-8", "replace")
    r += 4 + n
    n = struct.unpack_from("<I", buf, r)[0]
    enc = bytes(buf[r + 4:r + 4 + n]).decode("utf-8", "replace")
    return cid, sid, topic, enc


def _parse_schema(buf, body, ln):
    sid = struct.unpack_from("<H", buf, body)[0]
    r = body + 2
    n = struct.unpack_from("<I", buf, r)[0]
    name = bytes(buf[r + 4:r + 4 + n]).decode("utf-8", "replace")
    return sid, name


def read_with_mcap_lib(path, res):
    """用官方 mcap 库再统计一遍（兼容特殊写入方 / 压缩 Chunk）。"""
    try:
        from mcap.reader import make_reader
    except Exception:
        return False
    stats = {}
    with open(path, "rb") as f:
        reader = make_reader(f)
        for schema, channel, msg in reader.iter_messages(log_time_order=False):
            c = stats.get(channel.id)
            if c is None:
                c = stats[channel.id] = ChannelStat(
                    channel.id, channel.topic, channel.message_encoding,
                    schema.name if schema else "?")
            c.add(msg.log_time)
    if not stats:
        return False
    res.channels = sorted(stats.values(), key=lambda c: c.cid)
    t0s = [c.t0 for c in res.channels if c.t0 is not None]
    t1s = [c.t1 for c in res.channels if c.t1 is not None]
    if t0s and t1s:
        res.span = (min(t0s), max(t1s))
    return True


def read_mcap_fast(path):
    """只读 MCAP 末尾的 summary 区（几 KB），毫秒级拿到时长与帧数。

    Statistics 里直接有全局起止时间和每通道消息数，所以：
      * 时长 = 全局 message_end_time - message_start_time（所有视频通道共用）
      * 帧数 = 每通道 channel_message_counts，精确
    拿不到的是「每个通道各自的起止时间」，调用方应把起止列显示为占位符。
    文件没有 summary 时自动回退到 read_mcap()。
    """
    t_start = time.time()
    res = FileResult(path)
    try:
        res.size = os.path.getsize(path)
    except OSError as e:
        res.error = "读不到文件：%s" % e
        return res
    try:
        from mcap.reader import make_reader
    except Exception:
        return read_mcap(path)
    try:
        with open(path, "rb") as f:
            summary = make_reader(f).get_summary()
    except Exception as e:
        res.error = "读取摘要失败：%s" % e
        res.elapsed = time.time() - t_start
        return res

    st = summary.statistics if summary else None
    if st is None or not st.message_start_time or not st.message_end_time:
        out = read_mcap(path)          # 没有 summary，走全量扫描
        out.fast = False
        return out

    res.span = (st.message_start_time, st.message_end_time)
    counts = dict(st.channel_message_counts or {})
    schemas = {}
    for sid, sch in (summary.schemas or {}).items():
        schemas[sid] = getattr(sch, "name", "?")
    chans = []
    for cid, ch in (summary.channels or {}).items():
        c = ChannelStat(cid, ch.topic, ch.message_encoding,
                        schemas.get(ch.schema_id, "?"))
        c.count = int(counts.get(cid, 0))
        c.t0 = st.message_start_time
        c.t1 = st.message_end_time
        chans.append(c)
    res.channels = sorted(chans, key=lambda c: c.cid)
    res.fast = True
    res.elapsed = time.time() - t_start
    return res


def read_mcap(path, progress=None):
    import time
    t_start = time.time()
    res = FileResult(path)
    with open(path, "rb") as f:
        size = os.fstat(f.fileno()).st_size
        res.size = size
        if size < 9:
            res.error = "文件过小，不是 MCAP"
            return res
        mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        try:
            if mm[:8] != MAGIC:
                res.error = "magic 不匹配，不是 MCAP 文件"
                return res

            summary_start = 0
            foot = _read_footer(mm, size)
            if foot:
                summary_start = foot[0]

            data_end = summary_start if summary_start and summary_start < size else size - 8

            if summary_start:
                res.span = _summary_stats(mm, summary_start, size - 8)
                if progress:
                    progress("summary")

            chans = {}
            schemas = {}
            pending = []

            def add_msg(cid, ts):
                c = chans.get(cid)
                if c is None:
                    chans[cid] = ChannelStat(cid, f"<cid {cid}>", "?", "?")
                    c = chans[cid]
                c.add(ts)

            def scan_buffer(buf, start, stop):
                pos = start
                while pos + 9 <= stop:
                    op = buf[pos]
                    (ln,) = struct.unpack_from("<Q", buf, pos + 1)
                    body = pos + 9
                    if body + ln > stop:
                        break
                    if op == OP_MESSAGE:
                        cid, _seq, ts, _pub = struct.unpack_from("<HIQQ", buf, body)
                        c = chans.get(cid)
                        if c is None:
                            c = chans[cid] = ChannelStat(cid, f"<cid {cid}>", "?", "?")
                        c.add(ts)
                    elif op == OP_CHANNEL:
                        cid, sid, topic, enc = _parse_channel(buf, body, ln)
                        chans.setdefault(cid, ChannelStat(cid, topic, enc, "?"))
                        chans[cid].topic = topic
                        chans[cid].encoding = enc
                        pending.append((OP_CHANNEL, sid, cid))
                    elif op == OP_SCHEMA:
                        sid, name = _parse_schema(buf, body, ln)
                        schemas[sid] = name
                    else:
                        pass
                    pos = body + ln

            pos = 8
            while pos + 9 <= data_end:
                op = mm[pos]
                (ln,) = struct.unpack_from("<Q", mm, pos + 1)
                body = pos + 9
                if body + ln > size:
                    break
                if op == OP_CHUNK:
                    res.chunk_count += 1
                    r = body
                    _cst, _cet, _usz = struct.unpack_from("<QQQ", mm, r); r += 24
                    r += 4  # uncompressed_crc
                    n = struct.unpack_from("<I", mm, r)[0]; r += 4
                    comp = bytes(mm[r:r + n]); r += n
                    (rlen,) = struct.unpack_from("<Q", mm, r); r += 8
                    raw = mm[r:r + rlen]
                    if comp:
                        res.compressed_chunks += 1
                        out = _decompress(comp, raw, _usz)
                        if out is not None:
                            scan_buffer(out, 0, len(out))
                        else:
                            res.error = None  # 保持可读，仅通道统计不全
                    else:
                        scan_buffer(mm, r, r + rlen)
                elif op == OP_MESSAGE:
                    cid, _seq, ts, _pub = struct.unpack_from("<HIQQ", mm, body)
                    c = chans.get(cid)
                    if c is None:
                        c = chans[cid] = ChannelStat(cid, f"<cid {cid}>", "?", "?")
                    c.add(ts)
                elif op == OP_CHANNEL:
                    cid, sid, topic, enc = _parse_channel(mm, body, ln)
                    c = chans.setdefault(cid, ChannelStat(cid, topic, enc, "?"))
                    c.topic, c.encoding = topic, enc
                    pending.append((OP_CHANNEL, sid, cid))
                elif op == OP_SCHEMA:
                    sid, name = _parse_schema(mm, body, ln)
                    schemas[sid] = name
                elif op == OP_DATA_END:
                    break
                pos = body + ln

            for _k, sid, cid in pending:
                if cid in chans and sid in schemas:
                    chans[cid].schema = schemas[sid]

            res.channels = sorted(chans.values(), key=lambda c: c.cid)
            if res.channels:
                t0s = [c.t0 for c in res.channels if c.t0 is not None]
                t1s = [c.t1 for c in res.channels if c.t1 is not None]
                if t0s and t1s:
                    res.span = (min(t0s), max(t1s))
        finally:
            mm.close()
        if not any(c.is_video for c in res.channels):
            try:
                read_with_mcap_lib(path, res)
            except Exception:
                pass
        res.elapsed = time.time() - t_start
    return res
