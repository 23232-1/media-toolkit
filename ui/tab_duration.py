# -*- coding: utf-8 -*-
"""音视频时长统计标签页（MCAP / 视频 / 音频）。"""

import datetime
import os
import queue
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk, messagebox

import tksheet

from core import exporter
from core.dedup import av_pair_key
from core.media_probe import (MEDIA_EXTS, MCAP_EXT, kind_of, probe_media_batch)
from core.mcap_reader import read_mcap, read_mcap_fast
from . import theme as T
from . import widgets as W

MAX_DIRS = 4

KIND_LABEL = {"mcap": "录制包", "video": "视频", "audio": "音频"}


def _fit_heading(widths, heads):
    """把每列宽度撑到至少放得下表头文字，避免标题被截断。"""
    try:
        hf = tkfont.Font(font=T.font(11, bold=True))
    except Exception:
        return widths
    out = dict(widths)
    for c, txt in heads.items():
        if c not in out:
            continue
        # 默认列宽贴合表头文字，内容超长可在表头边界拖动加宽
        out[c] = hf.measure(txt) + T.S(14)
    return out



class Row:
    __slots__ = ("parts", "filename", "rel_path", "kind", "channel",
                 "dur", "frames", "fps", "t0", "t1", "size", "note", "path",
                 "counted")

    def __init__(self, parts, filename, rel_path, kind, channel="", dur=0.0,
                 frames=None, fps=None, t0="", t1="", size=0, note="", path=""):
        self.parts = parts
        self.filename = filename
        self.rel_path = rel_path
        self.kind = kind
        self.channel = channel
        self.dur = dur
        self.frames = frames
        self.fps = fps
        self.t0 = t0
        self.t1 = t1
        self.size = size
        self.note = note
        self.path = path
        self.counted = True


class DurationTab(ttk.Frame):
    def __init__(self, master, output_dir):
        super().__init__(master, padding=T.S(10))
        self.output_dir = output_dir
        self.rows = []
        self.files = []           # [(path, parts)]
        self.total_duration = 0.0  # 按「计入」行累加的总时长
        self.merged_chan = 0
        self.merged_views = 0
        self._last_msg = ""
        self.n_dirs = 1
        self._q = queue.Queue()
        self._worker = None
        self._fast_used = False   # 本轮是否用快速模式（主线程快照，供状态栏用）
        self._run_fast = False    # 本轮快速模式开关（主线程快照，工作线程只读它）
        self.var_auto = tk.BooleanVar(value=True)
        self.on_options_changed = None    # App 挂上来：勾选后把配置落盘
        self.var_dedup = tk.BooleanVar(value=True)
        self.var_fast = tk.BooleanVar(value=True)

        self._build()
        self.after(120, self._poll)

    # ---------------- 构建 ----------------
    def _build(self):
        outer = ttk.Frame(self)
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        outer.grid(row=0, column=0, sticky="nsew")
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(2, weight=1)

        self.drop = W.DropZone(
            outer,
            "把文件夹或文件拖到这里",
            "支持 .mcap 录制包与 mp4 / mov / mkv / mp3 / wav / flac 等音视频，可批量",
            self._on_paths,
        )
        self.drop.grid(row=0, column=0, sticky="ew", pady=(0, T.S(10)))

        bar = ttk.Frame(outer)
        bar.grid(row=1, column=0, sticky="ew", pady=(0, T.S(8)))
        W.make_button(bar, "清空", self._clear).pack(side="left")
        W.make_button(bar, "导出 Excel", self._export_excel).pack(
            side="left", padx=(T.S(6), 0))
        W.make_button(bar, "导出 CSV", self._export_csv).pack(
            side="left", padx=(T.S(6), 0))
        W.make_button(bar, "打开输出目录", self._open_output).pack(
            side="left", padx=(T.S(6), 0))
        ttk.Frame(bar).pack(side="left", fill="x", expand=True)
        W.make_check(bar, "自动去重（多视角 / 同名音视频）", self.var_dedup,
                    command=self._notify_options).pack(
            side="left", padx=(0, T.S(3)))
        link = tk.Label(bar, text="规则说明", fg=T.ACCENT, bg=T.BG, cursor="hand2",
                        font=T.font(9))
        link.pack(side="left", padx=(0, T.S(12)))
        link.bind("<Button-1>", lambda e: self._show_dedup_rules())
        W.make_check(bar, "快速模式（只读摘要）", self.var_fast,
                    command=self._notify_options).pack(
            side="left", padx=(T.S(8), T.S(4)))
        W.make_check(bar, "读取后自动导出 Excel", self.var_auto,
                    command=self._notify_options).pack(side="left")

        self._build_status(outer)
        self._build_stats(outer)
        self._build_table(outer)

    def _notify_options(self):
        """三个勾选项变了就通知外部保存（Tk 的 set() 不触发 command，只有用户点击才走这里）。"""
        cb = self.on_options_changed
        if cb:
            cb()

    def _build_table(self, outer):
        dark = W.dark_mode()
        border = T.GRID_DARK if dark else T.GRID
        card = tk.Frame(outer, highlightthickness=1,
                        highlightbackground=border, highlightcolor=border,
                        bg=T.BG if not dark else T.BG_DARK)
        card.grid(row=2, column=0, sticky="nsew")
        card.rowconfigure(0, weight=1)
        card.columnconfigure(0, weight=1)
        # 普通视频/音频无「起始/结束时间」，这两列默认收起
        self.tree = tksheet.Sheet(
            card,
            headers=[],
            data=[],
            show_row_index=False,
            show_top_left=False,
            theme="dark" if dark else "light blue",
            font=T.font(11),
            header_font=T.font(11, bold=True),
            row_height=T.S(26),
            header_height=T.S(28),
        )
        self.tree.enable_bindings((
            "single_select", "row_select", "column_width_resize",
            "arrowkeys", "copy",
        ))
        self.tree.grid(row=0, column=0, sticky="nsew")
        self.tree.bind("<Double-Button-1>", self._on_tree_double)
        self._build_columns(1)

    def _build_stats(self, outer):
        """底部汇总卡片（合计时长 / 文件数等）。

        与上方「数据表格」是两块独立区域，命名和注释都要区分开。
        """
        self.stats = ttk.Frame(outer)
        self.stats.grid(row=3, column=0, sticky="ew", pady=(T.S(8), 0))

        defs = [
            ("total", "总时长", "0:00:00"),
            ("hours", "总时长(小时)", "0.00"),
            ("minutes", "总时长(分钟)", "0.00"),
            ("files", "文件数", "0"),
            ("secs", "总秒数", "0"),
        ]
        self.cards = {}
        ttk.Frame(self.stats).pack(side="left", fill="x", expand=True)
        for i, (key, label, initial) in enumerate(defs):
            card = W.StatCard(self.stats, label=label, initial=initial,
                              value_size=18)
            card.pack(side="left", padx=(0 if i == 0 else T.S(8), 0))
            self.cards[key] = card
        ttk.Frame(self.stats).pack(side="left", fill="x", expand=True)

    def _build_status(self, outer):
        bar = ttk.Frame(outer)
        bar.grid(row=4, column=0, sticky="ew", pady=(T.S(6), 0))
        self.lbl_status = ttk.Label(bar, text="等待选择文件")
        self.lbl_status.pack(side="left")
        self.bar = ttk.Progressbar(bar, mode="determinate", length=T.S(140))

    # ---------------- 列 ----------------
    def _build_columns(self, n_dirs):
        self.n_dirs = max(1, n_dirs)
        cols = ["idx", "count"]
        for i in range(self.n_dirs):
            cols.append("d%d" % i)
        cols += ["file", "kind", "channel", "dur", "hms", "hours", "minutes",
                 "frames", "fps", "t0", "t1", "size", "note"]
        self.columns = cols

        widths = {"idx": 46, "count": 54, "file": 185, "kind": 72,
                  "channel": 232, "dur": 92,
                  "hms": 100, "hours": 68, "minutes": 70, "frames": 72, "fps": 62,
                  "t0": 122, "t1": 122, "size": 78, "note": 90}
        for i in range(self.n_dirs):
            widths["d%d" % i] = 212

        heads = {"idx": "#", "count": "计入", "file": "文件名", "kind": "类型",
                 "channel": "通道",
                 "dur": "时长(秒)",
                 "hms": "时:分:秒", "hours": "小时",
                 "minutes": "分钟", "frames": "帧数", "fps": "FPS",
                 "t0": "起始", "t1": "结束", "size": "大小", "note": "备注"}
        for i in range(self.n_dirs):
            heads["d%d" % i] = "文件夹%d" % (i + 1)
        widths = _fit_heading(widths, heads)

        self._heads = [heads[c] for c in cols]
        self.tree.headers(self._heads)
        # tksheet 的列宽依赖 col_positions，空表时设置会越界，
        # 先用一行占位数据把列建出来
        self.tree.set_sheet_data([[""] * len(cols)])
        self.tree.set_column_widths([widths[c] for c in cols])
        self.tree.align_columns(list(range(len(cols))), "center",
                                align_header=True)
        grow = [i for i, c in enumerate(cols)
                if c in ("file", "channel")
                or (c.startswith("d") and c[1:].isdigit())]
        W.fit_columns(self.tree, len(cols), grow)
        # 注：tksheet 的 hide_columns 与 set_column_widths 组合会触发
        # column_headers 索引越界，这里不隐藏列，超宽时横向滚动
        self._sheet_reset()

    # ---------------- 展开 ----------------
    def _expand(self, paths):
        items = []
        seen = set()
        for raw in paths:
            p = os.path.abspath(raw)
            if os.path.isdir(p):
                base = os.path.basename(p.rstrip("\\/"))
                for root, dirs, files in os.walk(p):
                    dirs[:] = sorted(d for d in dirs if not d.startswith("."))
                    for f in sorted(files):
                        low = f.lower()
                        if low.endswith(MCAP_EXT) or os.path.splitext(low)[1] in MEDIA_EXTS:
                            full = os.path.join(root, f)
                            key = full.lower()
                            if key in seen:
                                continue
                            seen.add(key)
                            rel = os.path.relpath(root, p)
                            chain = [base] if rel in (".", "") else [base] + rel.split(os.sep)
                            items.append((full, chain))
            elif os.path.splitext(p)[1].lower() in MEDIA_EXTS or p.lower().endswith(MCAP_EXT):
                parent = os.path.basename(os.path.dirname(p)) or "根目录"
                key = p.lower()
                if key not in seen:
                    seen.add(key)
                    items.append((p, [parent]))
        return items

    def _on_paths(self, paths):
        items = self._expand(paths)
        if not items:
            self._status("没有找到可识别的文件（.mcap / 音视频）", "warn")
            return
        self.files = items
        depth = max(len(parts) for _, parts in items)
        self._build_columns(max(1, min(depth, MAX_DIRS)))
        self._start()

    def _sheet_reset(self):
        """清空表格数据，但保留表头、列定义与列宽。"""
        n = self.tree.get_total_rows()
        if n:
            self.tree.del_rows(range(n))

    def _clear(self):
        self.rows = []
        self.files = []
        self.total_duration = 0.0
        self.merged_chan = 0
        self.merged_views = 0
        self._last_msg = ""
        self._sheet_reset()
        self._update_stats(0, 0, 0, 0, 0)
        self._status("等待选择文件")
        self.bar.pack_forget()

    # ---------------- 读取 ----------------
    def _start(self):
        if self._worker and self._worker.is_alive():
            messagebox.showinfo("提示", "正在读取中，请稍候")
            return
        self._sheet_reset()
        self.rows = []
        self.total_duration = 0.0
        self._status("正在读取 %d 个文件…" % len(self.files))
        self.bar.configure(value=0, maximum=max(1, len(self.files)))
        self.bar.pack(side="right")
        # Tk 变量只能在主线程读，这里取快照，工作线程只读快照
        self._run_fast = bool(self.var_fast.get())
        self._fast_used = self._run_fast
        self._worker = threading.Thread(target=self._run, daemon=True)
        self._worker.start()

    def _run(self):
        items = list(self.files)
        media = [(p, parts) for p, parts in items if kind_of(p) in ("video", "audio")]
        mcaps = [(p, parts) for p, parts in items if kind_of(p) == "mcap"]
        total = len(items)
        done = 0

        # 1) 普通音视频批量
        if media:
            paths = [p for p, _ in media]
            durs = {}
            try:
                durs = probe_media_batch(paths)
            except Exception:
                durs = {}
            for p, parts in media:
                d = durs.get(p, 0.0)
                self._q.put(("row", self._media_row(p, parts, d)))
                done += 1
                self._q.put(("prog", done, total))

        # 2) MCAP 并行（IO 密集，线程池足够）
        #    办公机多为老双核/四核 + 机械盘，并发不宜超过核数，也不超过 4
        if mcaps:
            fast = self._run_fast
            fn = read_mcap_fast if fast else read_mcap
            cores = os.cpu_count() or 2
            cap = 4 if fast else min(4, max(2, cores))
            workers = max(1, min(cap, cores, len(mcaps)))
            with ThreadPoolExecutor(max_workers=workers) as ex:
                futs = {}
                for p, parts in mcaps:
                    futs[ex.submit(fn, p)] = (p, parts)
                for fut in as_completed(futs):
                    p, parts = futs[fut]
                    try:
                        res = fut.result()
                    except Exception:
                        res = None
                    if res is None or getattr(res, "error", None):
                        note = getattr(res, "error", None) or "读取失败"
                        self._q.put(("row", self._mcap_error_row(p, parts, note)))
                    else:
                        for r in self._mcap_rows(p, parts, res):
                            self._q.put(("row", r))
                    done += 1
                    self._q.put(("prog", done, total))

        self._q.put(("done", None, None))

    def _media_row(self, path, parts, dur):
        kind = kind_of(path)
        return Row(parts, os.path.basename(path), self._rel(parts, path), kind,
                   "", dur, None, None, "", "", _size(path),
                   "" if dur > 0 else "未读取到时长", path=path)

    def _mcap_error_row(self, path, parts, note):
        return Row(parts, os.path.basename(path), self._rel(parts, path), "mcap",
                   "", 0.0, None, None, "", "", _size(path), note, path=path)

    def _mcap_rows(self, path, parts, res):
        size = getattr(res, "size", 0) or _size(path)
        if getattr(res, "error", None):
            return [self._mcap_error_row(path, parts, res.error)]
        videos = getattr(res, "videos", [])
        if not videos:
            return [Row(parts, os.path.basename(path), self._rel(parts, path),
                        "mcap", "-", getattr(res, "span", 0.0), None, None,
                        "", "", size, "无视频通道", path=path)]
        fast = getattr(res, "fast", False)
        out = []
        for ch in videos:
            out.append(Row(
                parts, os.path.basename(path), self._rel(parts, path), "mcap",
                getattr(ch, "topic", ""), getattr(ch, "duration", 0.0),
                getattr(ch, "count", None), getattr(ch, "fps", None),
                "" if fast else T.fmt_time_ns(getattr(ch, "t0", 0)),
                "" if fast else T.fmt_time_ns(getattr(ch, "t1", 0)),
                size, "", path=path,
            ))
        return out

    def _rel(self, parts, path):
        name = os.path.basename(path)
        if len(parts) <= MAX_DIRS:
            return os.path.join(*parts, name) if parts else name
        head = list(parts[:MAX_DIRS - 1])
        tail = os.path.join(*parts[MAX_DIRS - 1:])
        return os.path.join(*head, tail, name)

    def _dir_cells(self, parts):
        cells = list(parts)
        if len(cells) > MAX_DIRS:
            head = cells[:MAX_DIRS - 1]
            tail = "/".join(cells[MAX_DIRS - 1:])
            cells = head + [tail]
        while len(cells) < self.n_dirs:
            cells.append("")
        return cells

    # ---------------- 队列 ----------------
    def _poll(self):
        try:
            for _ in range(300):          # 限流：避免一次刷几千行卡住界面
                item = self._q.get_nowait()
                kind = item[0]
                a = item[1] if len(item) > 1 else None
                b = item[2] if len(item) > 2 else None
                if kind == "row":
                    self._add_row(a)
                elif kind == "prog":
                    self.bar.configure(value=a, maximum=max(1, b))
                elif kind == "done":
                    self._finish()
        except queue.Empty:
            pass
        self.after(80, self._poll)

    def _add_row(self, row):
        self.rows.append(row)
        cells = ["", "✓"] + self._dir_cells(row.parts) + [
            row.filename,
            KIND_LABEL.get(row.kind, row.kind),
            row.channel or "-",
            T.fmt_secs(row.dur) if row.dur else "-",
            T.fmt_hms(row.dur) if row.dur else "-",
            T.fmt_hours(row.dur) if row.dur else "-",
            T.fmt_minutes(row.dur) if row.dur else "-",
            str(row.frames) if row.frames else "-",
            ("%.2f" % row.fps) if row.fps else "-",
            row.t0 or "-",
            row.t1 or "-",
            T.fmt_size(row.size),
            row.note,
        ]
        tag = "bad" if (row.dur <= 0 and row.kind != "mcap") else row.kind
        n = self.tree.get_total_rows()
        self.tree.insert_row(row=cells, idx=n)
        color = {"mcap": "#1d4ed8", "video": T.TEXT,
                 "audio": "#7c3aed", "bad": T.ERR}.get(tag)
        bg = W.zebra_bg() if n % 2 else None
        if color or bg:
            self.tree.highlight_rows([n], bg=bg, fg=color)
        # insert_row 会把新行设为当前选中行，逐行清掉避免整表泛蓝
        try:
            self.tree.set_currently_selected(0, 0)
        except Exception:
            pass

    def _finish(self):
        # 数据齐了再按最长的单元格重设列宽
        W.autofit_columns(self.tree, self._heads)
        self._apply_auto_dedup()
        try:
            self.tree.set_currently_selected(0, 0)
        except Exception:
            pass
        self._refresh_totals()
        self.bar.pack_forget()

        tail = "  ·  快速模式（时长取全局值）" if self._fast_used else ""
        if self.var_auto.get() and self.rows:
            path = self._export_excel(silent=True)
            if path:
                self._status(self._msg_line() + tail + "  ·  已导出 "
                             + os.path.basename(path), "ok")
        else:
            self._status(self._msg_line() + tail)

    def _media_group_indices(self):
        """把普通视频/音频按「上级目录 + 时长档（0.5 秒）」分组，返回行下标。"""
        groups = {}
        for i, r in enumerate(self.rows):
            if r.kind not in ("video", "audio"):
                continue
            p = os.path.abspath(r.path or r.rel_path)
            parent = os.path.dirname(p)
            grand = os.path.dirname(parent)
            bucket = int(round((r.dur or 0.0) * 2))
            groups.setdefault((os.path.normcase(grand), bucket), []).append(i)
        return groups

    def _show_dedup_rules(self):
        """弹出「自动去重」用到哪几条规则。"""
        messagebox.showinfo(
            "自动去重规则",
            "勾选后，以下三条规则生效：\n\n"
            "1. MCAP 多通道\n"
            "   同一个 mcap 里多路相机拍同一段时间，按文件只计一次。\n"
            "   （这一条始终生效，不受本开关影响）\n\n"
            "2. 散装多视角视频\n"
            "   上级目录相同、时长相差不到 0.5 秒、分散在不同子目录的视频，\n"
            "   按同一段录制只计一次，取最长的一路。\n\n"
            "3. 同名视频 + 音频\n"
            "   同一目录下主干同名（如 rec_001.mp4 与 rec_001.wav），\n"
            "   视为同一段录制只计一次，取两者中较长的时长。\n"
            "   视频被加密读不出时长时，靠这条用音频补上。\n\n"
            "表格仍保留每一行明细，只有底部汇总去重；\n"
            "需要临时排除某一行，双击「计入」列改成 ✗ 即可。",
            parent=self)

    def _apply_auto_dedup(self):
        """按自动规则预置每行的「计入」状态，用户之后双击可以改。"""
        for r in self.rows:
            r.counted = True
        self.merged_chan = 0
        self.merged_views = 0
        self.merged_av = 0
        if not self.rows:
            return

        # 1) MCAP：同一文件的多个视频通道时间完全重叠，只留时长最长的一行
        by_file = {}
        for i, r in enumerate(self.rows):
            if r.kind != "mcap":
                continue
            by_file.setdefault(os.path.normcase(r.path or r.rel_path), []).append(i)
        for idxs in by_file.values():
            if len(idxs) > 1:
                best = max(idxs, key=lambda i: self.rows[i].dur or 0.0)
                for i in idxs:
                    self.rows[i].counted = (i == best)
                self.merged_chan += len(idxs) - 1

        # 2) 散装多视角视频：上层目录相同、时长相近、分散在不同子目录的只留一行
        if not self.var_dedup.get():
            return
        for idxs in self._media_group_indices().values():
            if len(idxs) < 2:
                continue
            parents = set()
            for i in idxs:
                p = os.path.abspath(self.rows[i].path or self.rows[i].rel_path)
                parents.add(os.path.normcase(os.path.dirname(p)))
            if len(parents) > 1:
                best = max(idxs, key=lambda i: self.rows[i].dur or 0.0)
                for i in idxs:
                    self.rows[i].counted = (i == best)
                self.merged_views += len(idxs) - 1

        # 3) 同一个目录下主干同名的视频 + 音频：其实是同一段录制
        #    （视频被加密后读不出真实时长，靠同名的独立音频补时长）
        by_stem = {}
        for i, r in enumerate(self.rows):
            if r.kind not in ("video", "audio"):
                continue
            key = av_pair_key(r.path or r.rel_path)
            if key is None:          # 规则文件里约定：返回 None 表示不参与配对
                continue
            by_stem.setdefault(key, []).append(i)
        for idxs in by_stem.values():
            if len(idxs) < 2:
                continue
            kinds = {self.rows[i].kind for i in idxs}
            if len(kinds) < 2:
                continue          # 全是视频或全是音频，不属于这种情况
            best = max(idxs, key=lambda i: self.rows[i].dur or 0.0)
            for i in idxs:
                self.rows[i].counted = (i == best)
            self.merged_av += len(idxs) - 1

    def _refresh_totals(self):
        """按每行的「计入」状态重算合计，并刷新表格、卡片、状态栏。"""
        total = sum((r.dur or 0.0) for r in self.rows if r.counted)
        self.total_duration = total

        n_files = len(self.files)
        n_video = len({os.path.normcase(r.path or r.rel_path)
                       for r in self.rows if r.kind == "video"})
        n_audio = len({os.path.normcase(r.path or r.rel_path)
                       for r in self.rows if r.kind == "audio"})
        n_mcap = len({os.path.normcase(r.path or r.rel_path)
                      for r in self.rows if r.kind == "mcap"})
        self._update_stats(total, n_files, n_video, n_audio, n_mcap)

        for i in range(min(self.tree.get_total_rows(), len(self.rows))):
            row = self.rows[i]
            vals = list(self.tree.get_row_data(i))
            if len(vals) > 1:
                vals[0] = str(i + 1)
                vals[1] = "✓" if row.counted else "✗"
                self.tree.set_row_data(i, values=vals)

        notes = []
        if self.merged_chan:
            notes.append("%d 通道计一次" % self.merged_chan)
        if self.merged_views:
            notes.append("%d 个视角计一次" % self.merged_views)
        if getattr(self, "merged_av", 0):
            notes.append("%d 组同名音视频计一次" % self.merged_av)
        excluded = sum(1 for r in self.rows if not r.counted)
        if excluded:
            notes.append("%d 行未计入" % excluded)
        extra = (" · " + "，".join(notes)) if notes else ""

        msg = ("完成 %d 个文件%s · 合计 %s（%s 小时 / %s 分钟）" % (
            n_files, extra,
            T.fmt_hms(total).split(".")[0], T.fmt_hours(total), T.fmt_minutes(total)))
        self._last_msg = msg
        self._status(self._msg_line(), "ok")

    def _msg_line(self):
        return self._last_msg

    def _on_tree_double(self, event):
        """双击「计入」列，切换该行是否参与合计。"""
        try:
            r = self.tree.identify_row(event)
            c = self.tree.identify_column(event)
        except Exception:
            return
        if r is None or c is None:
            return
        if not (0 <= c < len(self.columns)) or self.columns[c] != "count":
            return
        if not (0 <= r < len(self.rows)):
            return
        self.rows[r].counted = not self.rows[r].counted
        self._refresh_totals()

    def _update_stats(self, total, n_files, n_video, n_audio, n_mcap):
        # 卡片里只显示到秒，毫秒留在表格与导出文件里
        self.cards["total"].set(T.fmt_hms(total).split(".")[0])
        self.cards["hours"].set(T.fmt_hours(total))
        self.cards["minutes"].set(T.fmt_minutes(total))
        self.cards["files"].set(str(n_files))
        self.cards["secs"].set("%.0f" % float(total or 0))


    def _status(self, text, kind="info"):
        self.lbl_status.configure(
            text=text, foreground=T.STATUS_COLORS.get(kind, "SystemGrayText"))

    # ---------------- 导出 ----------------
    def _export_headers(self):
        return ["序号"] + ["文件夹%d" % (i + 1) for i in range(self.n_dirs)] + [
            "计入", "文件名",
            "时长(秒)", "时长(时:分:秒)", "时长(小时)", "时长(分钟)",
            "相对路径", "类型", "通道", "实际FPS",
            "起始时间", "结束时间", "文件大小", "备注",
        ]

    def _export_widths(self):
        return [6] + [17] * self.n_dirs + [
            6, 24, 10, 15, 12, 13, 46, 9, 22, 10, 13, 13, 11, 26,
        ]

    def _export_formats(self):
        """「时长」四列的 Excel 数字格式，键是 1 起始的列号。"""
        h = self._export_headers()
        return {
            h.index("时长(秒)") + 1: "0",
            h.index("时长(时:分:秒)") + 1: "[h]:mm:ss",
            h.index("时长(小时)") + 1: "0.00",
            h.index("时长(分钟)") + 1: "0.00",
        }

    def _export_rows(self):
        out = []
        for i, r in enumerate(self.rows, 1):
            dur = r.dur or 0.0
            out.append([i] + self._dir_cells(r.parts) + [
                "是" if r.counted else "否",
                r.filename,
                round(dur) if dur else "",
                (dur / 86400.0) if dur else "",
                round(dur / 3600.0, 2) if dur else "",
                round(dur / 60.0, 2) if dur else "",
                r.rel_path, KIND_LABEL.get(r.kind, r.kind),
                r.channel or "", round(r.fps, 2) if r.fps else "",
                r.t0, r.t1, T.fmt_size(r.size), r.note,
            ])
        return out

    def _csv_rows(self):
        """CSV 用文本形式，避免时间/小数丢精度。"""
        out = []
        for row in self._export_rows():
            row = list(row)
            h = self._export_headers()
            i = h.index("时长(时:分:秒)")
            if isinstance(row[i], (int, float)):
                row[i] = T.fmt_hms(row[i] * 86400.0).split(".")[0]
            out.append(row)
        return out

    def _total_row(self):
        total = getattr(self, "total_duration", None)
        if total is None:
            total = sum((r.dur or 0.0) for r in self.rows if r.counted)
        n_used = sum(1 for r in self.rows if r.counted)
        row = ["合计"] + [""] * self.n_dirs + [
            "%d/%d 行" % (n_used, len(self.rows)),
            "",
            round(total) if total else "",
            (total / 86400.0) if total else "",
            round(total / 3600.0, 2) if total else "",
            round(total / 60.0, 2) if total else "",
            "", "", "", "",
            "", "", "", "",
        ]
        return row + [""] * (len(self._export_headers()) - len(row))

    def _export_excel(self, silent=False):
        if not self.rows:
            if not silent:
                messagebox.showinfo("提示", "还没有可导出的数据")
            return None
        os.makedirs(self.output_dir, exist_ok=True)
        name = "音视频时长统计_%s.xlsx" % exporter.stamp()
        path = os.path.join(self.output_dir, name)
        try:
            saved = exporter.export_xlsx(
                path,
                "音视频时长统计",
                self._export_headers(),
                self._export_rows(),
                widths=self._export_widths(),
                total_row=self._total_row(),
                formats=self._export_formats(),
                subtitle="生成时间 %s  · 共 %d 个文件  · 合计 %s" % (
                    datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    len(self.files),
                    T.fmt_hms(getattr(self, "total_duration", 0.0))),
            )
        except Exception as e:
            self._status("导出失败：%s" % e, "error")
            if not silent:
                messagebox.showerror("导出失败", str(e))
            return None
        if not silent:
            self._status("已导出 " + os.path.basename(saved), "ok")
        return saved

    def _export_csv(self):
        if not self.rows:
            messagebox.showinfo("提示", "还没有可导出的数据")
            return
        os.makedirs(self.output_dir, exist_ok=True)
        path = os.path.join(self.output_dir, "音视频时长统计_%s.csv" % exporter.stamp())
        try:
            saved = exporter.export_csv(path, self._export_headers(), self._csv_rows())
        except Exception as e:
            messagebox.showerror("导出失败", str(e))
            return
        self._status("已导出 " + os.path.basename(saved), "ok")

    def _open_output(self):
        os.makedirs(self.output_dir, exist_ok=True)
        try:
            os.startfile(self.output_dir)
        except Exception:
            pass


def _size(path):
    try:
        return os.path.getsize(path)
    except Exception:
        return 0
