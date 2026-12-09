# -*- coding: utf-8 -*-
"""音视频时长探测（Windows 原生优先，ISO BMFF 兜底）。

时长来源优先级：
  1. PowerShell 批量查询 Shell 属性 ``System.Media.Duration``
     （与资源管理器"时长"列同一数据源，无第三方依赖）
  2. 内置 ISO BMFF 解析器（MP4 / MOV / M4A / M4B / 3GP / F4V）
"""

import os
import base64
import struct
import tempfile
import subprocess

# ---------------- 扩展名 ----------------
VIDEO_EXTS = {
    ".mp4", ".avi", ".mov", ".mkv", ".flv", ".wmv", ".m4v",
    ".mpg", ".mpeg", ".ts", ".webm", ".3gp", ".rmvb", ".vob",
}

AUDIO_EXTS = {
    ".mp3", ".wav", ".flac", ".aac", ".m4a", ".m4b", ".m4p",
    ".ogg", ".oga", ".opus", ".wma", ".ape", ".aiff", ".aif",
    ".alac", ".amr", ".mka", ".ac3", ".dts", ".mid", ".midi",
}

MEDIA_EXTS = VIDEO_EXTS | AUDIO_EXTS | {".mcap"}
MCAP_EXT = ".mcap"

ISO_BMFF_EXTS = {".mp4", ".mov", ".m4v", ".m4a", ".m4b", ".m4p", ".3gp", ".f4v"}

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

# 时长缓存：路径 -> 秒
_CACHE = {}


def ext_of(path):
    return os.path.splitext(str(path))[1].lower()


def kind_of(path):
    """返回 'mcap' / 'video' / 'audio' / ''。"""
    e = ext_of(path)
    if e == MCAP_EXT:
        return "mcap"
    if e in VIDEO_EXTS:
        return "video"
    if e in AUDIO_EXTS:
        return "audio"
    return ""


# ---------------- PowerShell 批量查询 ----------------
def _run_powershell(script, timeout=300):
    """用 -EncodedCommand 执行 PowerShell，避免引号与编码问题。"""
    try:
        encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    except Exception:
        return None
    try:
        return subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
             "-EncodedCommand", encoded],
            capture_output=True, text=True, timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )
    except Exception:
        return None


def _q(p):
    return p.replace("'", "''")


def batch_probe_powershell(files):
    """一次性批量查询媒体时长，返回 {绝对路径: seconds}（未取到的不出现）。"""
    files = [os.path.abspath(str(f)) for f in files]
    if os.name != "nt" or not files:
        return {}

    fd, list_path = tempfile.mkstemp(suffix=".txt", prefix="mt_list_")
    fd_out, out_path = tempfile.mkstemp(suffix=".txt", prefix="mt_out_")
    os.close(fd_out)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write("\n".join(files))

        script = (
            "$ErrorActionPreference = 'SilentlyContinue';"
            "$shell = New-Object -ComObject Shell.Application;"
            f"$paths = [System.IO.File]::ReadAllLines('{_q(list_path)}', [System.Text.Encoding]::UTF8);"
            "$lines = New-Object System.Collections.Generic.List[string];"
            "foreach ($p in $paths) {"
            "  if (-not $p) { continue }"
            "  $val = 0;"
            "  try {"
            "    $dir = [System.IO.Path]::GetDirectoryName($p);"
            "    $name = [System.IO.Path]::GetFileName($p);"
            "    $folder = $shell.Namespace($dir);"
            "    if ($folder) {"
            "      $item = $folder.ParseName($name);"
            "      if ($item) {"
            "        $dur = $item.ExtendedProperty('System.Media.Duration');"
            "        if ($dur) { $val = [int64]$dur }"
            "      }"
            "    }"
            "  } catch { $val = 0 }"
            "  $lines.Add(\"$p`t$val\");"
            "}"
            f"$lines -join \"`n\" | Out-File -FilePath '{_q(out_path)}' -Encoding UTF8"
        )

        if _run_powershell(script) is None:
            return {}
        try:
            with open(out_path, "r", encoding="utf-8-sig") as f:
                content = f.read()
        except Exception:
            return {}

        out = {}
        for line in content.splitlines():
            if not line or "\t" not in line:
                continue
            path, val = line.rsplit("\t", 1)
            try:
                iv = int(val)
            except ValueError:
                continue
            if iv > 0:
                out[path] = iv / 10_000_000.0
        return out
    finally:
        for p in (list_path, out_path):
            try:
                os.unlink(p)
            except Exception:
                pass


# ---------------- ISO BMFF 兜底解析 ----------------
def _read_box_header(f, pos, file_size):
    f.seek(pos)
    header = f.read(8)
    if len(header) < 8:
        return None
    size, box_type = struct.unpack(">I4s", header)
    extra = 0
    if size == 1:
        b = f.read(8)
        if len(b) < 8:
            return None
        size = struct.unpack(">Q", b)[0]
        extra = 8
    elif size == 0:
        size = file_size - pos
    if size < 8 + extra:
        return None
    start = pos + 8 + extra
    end = min(pos + size, file_size)
    return box_type, start, end, size


def _find_box(f, start, end, target, file_size):
    pos = start
    while pos < end:
        r = _read_box_header(f, pos, file_size)
        if r is None:
            return None
        box_type, cs, ce, size = r
        if box_type == target:
            return cs, ce
        pos += size
    return None


def _parse_mdhd(f, start, end):
    f.seek(start)
    ver = f.read(4)
    if len(ver) < 4:
        return None
    if ver[0] == 1:
        f.read(16)
        ts = f.read(4)
        dur = f.read(8)
        if len(ts) < 4 or len(dur) < 8:
            return None
        timescale = struct.unpack(">I", ts)[0]
        duration = struct.unpack(">Q", dur)[0]
    else:
        f.read(8)
        ts = f.read(4)
        dur = f.read(4)
        if len(ts) < 4 or len(dur) < 4:
            return None
        timescale = struct.unpack(">I", ts)[0]
        duration = struct.unpack(">I", dur)[0]
    if timescale <= 0:
        return None
    return duration / timescale


def _handler_type(f, trak_start, trak_end, file_size):
    mdia = _find_box(f, trak_start, trak_end, b"mdia", file_size)
    if not mdia:
        return None
    hdlr = _find_box(f, mdia[0], mdia[1], b"hdlr", file_size)
    if not hdlr:
        return None
    f.seek(hdlr[0])
    f.read(8)
    htype = f.read(4)
    return htype if len(htype) == 4 else None


def _trak_duration(f, trak_start, trak_end, file_size):
    mdia = _find_box(f, trak_start, trak_end, b"mdia", file_size)
    if not mdia:
        return None
    mdhd = _find_box(f, mdia[0], mdia[1], b"mdhd", file_size)
    if not mdhd:
        return None
    return _parse_mdhd(f, mdhd[0], mdhd[1])


def iso_bmff_duration(path):
    """解析 MP4/MOV/M4A… 时长：优先视频轨，其次音频轨，最后 mvhd。"""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            moov = _find_box(f, 0, size, b"moov", size)
            if not moov:
                return 0.0
            mvhd_dur = None
            video_dur = None
            audio_dur = None
            pos = moov[0]
            while pos < moov[1]:
                r = _read_box_header(f, pos, size)
                if r is None:
                    break
                box_type, cs, ce, box_size = r
                if box_type == b"mvhd":
                    mvhd_dur = _parse_mdhd(f, cs, ce)
                elif box_type == b"trak":
                    h = _handler_type(f, cs, ce, size)
                    if h in (b"vide", b"soun"):
                        d = _trak_duration(f, cs, ce, size)
                        if d and d > 0:
                            if h == b"vide":
                                video_dur = max(video_dur or 0, d)
                            else:
                                audio_dur = max(audio_dur or 0, d)
                pos += box_size
            if video_dur:
                return video_dur
            if audio_dur:
                return audio_dur
            return mvhd_dur or 0.0
    except Exception:
        return 0.0


# ---------------- 对外接口 ----------------
def probe_media_batch(paths, progress=None):
    """批量探测普通音视频时长，返回 {path: seconds}（0 表示取不到）。

    progress(done, total) 会在 PowerShell 返回后被调用一次。
    """
    paths = [str(p) for p in paths]
    result = {}
    todo = []
    for p in paths:
        if p in _CACHE:
            result[p] = _CACHE[p]
        else:
            todo.append(p)

    if todo:
        # 缓存不设上限会让长时间运行的进程一直涨
        if len(_CACHE) > 5000:
            _CACHE.clear()
        if os.name == "nt":
            abs_map = {p: os.path.abspath(p) for p in todo}
            got = batch_probe_powershell(list(abs_map.values()))
            got_by_abs = {os.path.abspath(k): v for k, v in got.items()}
            for p in todo:
                v = got_by_abs.get(abs_map[p])
                if v and v > 0:
                    result[p] = v
                    _CACHE[p] = v
        if progress:
            progress(len(todo), len(todo))

        # 兜底：ISO BMFF
        for p in todo:
            if result.get(p, 0) > 0:
                continue
            if ext_of(p) in ISO_BMFF_EXTS:
                d = iso_bmff_duration(p)
                if d > 0:
                    result[p] = d
                    _CACHE[p] = d
            result.setdefault(p, 0.0)
    return result


def probe_media(path):
    """单文件时长（秒），取不到返回 0.0。"""
    return probe_media_batch([path]).get(str(path), 0.0)


def clear_cache():
    _CACHE.clear()
