# -*- coding: utf-8 -*-
"""重命名标签页（Windows 原生控件）。"""

import os
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk, messagebox

import tksheet

from core import renamer
from core.renamer import RuleStore
from . import theme as T
from . import widgets as W


# 布局常量（设计像素，实际值按 DPI 缩放）
LABEL_W = 64          # 规则卡片里标签列的宽度
LEFT_PANEL_W = 340    # 左侧规则栏的最小宽度（设计像素）
HEAD_PAD = 20          # 表头按文字测量时预留的左右内边距
FIELD_W = 96          # 日期/编号/分隔符输入框的等宽基准（设计像素）
PATH_CHARS = 58       # 状态栏路径显示的最大字符数

SEP_VALUES = [" ", "-", "_", "", ".", "~"]
DSEP_VALUES = ["-", "_", " ", "", ".", "/"]
EMPTY_RULE_HINT = "至少填写一项：场景 / 任务 / 日期 / 起始编号"
MODE_CHOICES = (("file", "音视频文件"),
                ("dir", "文件夹"),
                ("both", "文件和文件夹"))


def _visible(sep):
    """把分隔符渲染成看得见的样子。"""
    if sep == "":
        return "无"
    if sep == " ":
        return "空格"
    return sep


def _label(parent, text):
    return ttk.Label(parent, text=text)


class RenameTab(ttk.Frame):
    def __init__(self, master, config_path):
        super().__init__(master, padding=T.S(10))
        self.store = RuleStore(config_path)
        self.targets = []        # 当前待处理对象 [(Path, is_dir), ...]
        self.source_paths = []   # 用户拖入的原始路径
        self.plan = []
        self._stale = False   # 曾因必填项缺失清空过预览
        self._loading = False  # 正在把 store 灌进控件，此时不回写

        self._build()
        self._load_rules_to_ui()

    # ---------------- 构建 ----------------
    def _build(self):
        """上部拖拽区横跨整宽；下面左边命名规则、右边工具栏 + 表格。"""
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)

        outer = ttk.Frame(self)
        outer.grid(row=0, column=0, sticky="nsew")
        outer.columnconfigure(0, minsize=T.S(LEFT_PANEL_W))
        outer.columnconfigure(1, weight=1)
        outer.rowconfigure(1, weight=1)

        self._build_drop(outer)
        self._build_rules(outer)

        right = ttk.Frame(outer)
        right.grid(row=1, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=1)
        self._build_bar(right)
        self._build_table(right)

        self._build_status(outer)

    def _card(self, master, title):
        return W.Card(master, title)

    def _build_rules(self, outer):
        card = self._card(outer, "命名规则")
        card.grid(row=1, column=0, sticky="nsew", padx=(0, T.S(10)))

        self.combos = {}
        self.vars = {}
        body = card.body
        self._build_scene_rows(body)
        ttk.Separator(body).pack(fill="x", pady=T.S(8))
        self._build_number_grid(body)
        ttk.Separator(body).pack(fill="x", pady=T.S(8))
        self._build_example(body)
        self._build_mode(body)
        self._bind_rule_changes()

    def _build_scene_rows(self, card):
        """一级场景 / 二级场景 / 任务类型：每行一个可保存历史的输入框。"""
        for field in renamer.LIST_FIELDS:
            row = ttk.Frame(card)
            row.pack(fill="x", pady=(0, T.S(5)))
            row.columnconfigure(0, minsize=T.S(LABEL_W))
            row.columnconfigure(1, weight=1)
            ttk.Label(row, text=renamer.FIELD_LABELS[field]).grid(row=0, column=0, sticky="w")
            var = tk.StringVar()
            self.vars[field] = var
            cb = ttk.Combobox(row, textvariable=var, width=10, font=T.font(12))
            cb.grid(row=0, column=1, sticky="ew", padx=(0, T.S(4)))
            self.combos[field] = cb
            W.make_button(row, "保存", lambda f=field: self._save_option(f),
                          width=3).grid(row=0, column=2, padx=(0, T.S(2)))
            W.make_button(row, "删除", lambda f=field: self._delete_option(f),
                          width=3).grid(row=0, column=3)

    def _build_number_grid(self, card):
        """日期 / 日期分隔符 一行，起始编号 / 分隔符 一行，四列网格对齐。"""
        grid = ttk.Frame(card)
        grid.pack(fill="x")
        grid.columnconfigure(0, minsize=T.S(LABEL_W))
        grid.columnconfigure(1, weight=1, uniform="field", minsize=T.S(FIELD_W))
        grid.columnconfigure(2, minsize=T.S(LABEL_W))
        grid.columnconfigure(3, weight=1, uniform="field", minsize=T.S(FIELD_W))

        # 第 1 行：日期 + 日期分隔符
        self.var_date = tk.StringVar()
        _label(grid, "日期").grid(row=0, column=0, sticky="w", pady=(0, T.S(7)))
        ttk.Entry(grid, textvariable=self.var_date, width=10,
                  font=T.font(12)).grid(
            row=0, column=1, sticky="ew", padx=(0, T.S(4)), pady=(0, T.S(7)))
        _label(grid, "日期分隔符").grid(row=0, column=2, sticky="w",
                                       padx=(0, T.S(6)), pady=(0, T.S(7)))
        self.var_dsep = tk.StringVar()
        self.cb_dsep = ttk.Combobox(grid, textvariable=self.var_dsep, width=6,
                                    font=T.font(12), values=DSEP_VALUES)
        self.cb_dsep.grid(row=0, column=3, sticky="ew",
                          padx=(0, T.S(4)), pady=(0, T.S(7)))

        # 第 2 行：起始编号 + 分隔符
        self.var_start = tk.StringVar()
        _label(grid, "起始编号").grid(row=1, column=0, sticky="w")
        ttk.Entry(grid, textvariable=self.var_start, width=10,
                  font=T.font(12)).grid(
            row=1, column=1, sticky="ew", padx=(0, T.S(4)))
        _label(grid, "分隔符").grid(row=1, column=2, sticky="w", padx=(0, T.S(6)))
        self.var_sep = tk.StringVar()
        self.cb_sep = ttk.Combobox(grid, textvariable=self.var_sep, width=6,
                                   font=T.font(12), values=SEP_VALUES)
        self.cb_sep.grid(row=1, column=3, sticky="ew", padx=(0, T.S(4)))

    def _build_example(self, card):
        ttk.Label(card, text="命名示例").pack(anchor="w")
        ex_row = ttk.Frame(card)
        ex_row.pack(anchor="w", pady=(T.S(2), 0))
        self.lbl_example = ttk.Label(ex_row, text="—", font=T.font(12, bold=True),
                                     foreground="SystemHighlight")
        self.lbl_example.pack(side="left")
        self.lbl_sep_hint = ttk.Label(ex_row, text="", font=T.font(10),
                                      foreground="SystemGrayText")
        self.lbl_sep_hint.pack(side="left", padx=(T.S(8), 0))

    def _build_mode(self, card):
        ttk.Label(card, text="重命名对象").pack(anchor="w", pady=(T.S(8), 0))
        self.var_mode = tk.StringVar(value="file")
        mode_row = ttk.Frame(card)
        mode_row.pack(anchor="w", pady=(T.S(2), 0))
        for val, text in MODE_CHOICES:
            ttk.Radiobutton(mode_row, text=text, value=val,
                            variable=self.var_mode).pack(side="left", padx=(0, T.S(6)))

    def _bind_rule_changes(self):
        for v in (self.var_date, self.var_start, self.var_sep, self.var_dsep):
            v.trace_add("write", lambda *a: self._on_rule_change())
        for f in renamer.LIST_FIELDS:
            self.vars[f].trace_add("write", lambda *a: self._on_rule_change())
        self.var_mode.trace_add("write", lambda *a: self._recollect())

    def _on_rule_change(self):
        """规则任一字段变化：刷新示例；必填项缺失时清空预览，恢复后重建。"""
        self._refresh_example()
        if not self.targets:
            return
        if self.store.rule_empty() or self._stale:
            self._preview(False)

    def _recollect(self):
        self._refresh_example()
        if self.source_paths:
            self._on_paths(self.source_paths)

    def _build_drop(self, outer):
        self.drop = W.DropZone(
            outer,
            "把文件夹或音视频文件拖到这里",
            "递归查找 mcap / mp4 / mov / mkv / mp3 / wav 等格式；"
            "重命名文件夹时取拖入目录的直接子文件夹",
            self._on_paths,
        )
        self.drop.grid(row=0, column=0, columnspan=2, sticky="ew",
                       pady=(0, T.S(8)))

    def _build_bar(self, outer):
        bar = ttk.Frame(outer)
        bar.grid(row=0, column=0, sticky="ew", pady=(0, T.S(8)))

        top = ttk.Frame(bar)
        top.pack(fill="x")
        W.make_button(top, "清空", self._clear).pack(side="left")

        self.var_shuffle = tk.BooleanVar(value=False)
        self.var_skip = tk.BooleanVar(value=True)
        W.make_check(top, "随机打乱顺序", self.var_shuffle).pack(
            side="left", padx=(T.S(14), 0))
        W.make_check(top, "跳过已符合规则的文件", self.var_skip).pack(
            side="left", padx=(T.S(10), 0))
        self.var_shuffle.trace_add("write", lambda *a: self._preview(False))

        bottom = ttk.Frame(bar)
        bottom.pack(fill="x", pady=(T.S(2), 0))
        ttk.Frame(bottom).pack(side="left", fill="x", expand=True)
        W.make_button(bottom, "预览", lambda: self._preview(True),
                      width=10).pack(side="left", padx=(0, T.S(8)))
        W.make_button(bottom, "执行重命名", self._run,
                      width=14).pack(side="left")

    def _build_table(self, outer):
        dark = W.dark_mode()
        border = T.GRID_DARK if dark else T.GRID
        holder = tk.Frame(outer, highlightthickness=1,
                          highlightbackground=border, highlightcolor=border,
                          bg=T.BG if not dark else T.BG_DARK)
        holder.grid(row=1, column=0, sticky="nsew")
        holder.rowconfigure(0, weight=1)
        holder.columnconfigure(0, weight=1)
        self.cols = ("idx", "kind", "old", "new", "where")
        self.tree = tksheet.Sheet(
            holder,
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
        self._build_columns()

    def _build_columns(self):
        heads = {"idx": "#", "kind": "对象", "old": "原名称",
                 "new": "新名称", "where": "所在目录"}
        try:
            hf = tkfont.Font(font=T.font(11, bold=True))
        except Exception:
            hf = None
        widths = []
        for c in self.cols:
            need = hf.measure(heads[c]) + T.S(HEAD_PAD) if hf is not None else 0
            # 默认列宽贴合表头文字，内容超长可在表头边界拖动加宽
            widths.append(need)
        self._heads = [heads[c] for c in self.cols]
        self.tree.headers(self._heads)
        # tksheet 的列宽依赖 col_positions，空表时设置会越界，先垫一行占位
        self.tree.set_sheet_data([[""] * len(self.cols)])
        self.tree.set_column_widths(widths)
        self.tree.align_columns(list(range(len(self.cols))), "center",
                                align_header=True)
        W.fit_columns(self.tree, len(self.cols),
                      [i for i, c in enumerate(self.cols)
                       if c in ("old", "new", "where")])

    def _sheet_reset(self):
        """清空表格数据，但保留表头、列定义与列宽。"""
        n = self.tree.get_total_rows()
        if n:
            self.tree.del_rows(range(n))

    def _build_status(self, outer):
        bar = ttk.Frame(outer)
        bar.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(T.S(6), 0))
        self.lbl_status = ttk.Label(bar, text="等待选择文件")
        self.lbl_status.pack(side="left")
        self.lbl_path = ttk.Label(bar, text="", foreground="SystemGrayText")
        self.lbl_path.pack(side="right")

    # ---------------- 规则 ----------------
    def _load_rules_to_ui(self):
        self._loading = True
        try:
            for f in renamer.LIST_FIELDS:
                self.vars[f].set(self.store.get(f))
                self.combos[f].configure(values=self.store.options.get(f, []))
            self.var_date.set(self.store.effective_date())
            self.var_start.set(self.store.get("start_num"))
            self.var_sep.set(self.store.separator())
            self.var_dsep.set(self.store.date_sep())
            mode = self.store.get("mode", "file") or "file"
            self.var_mode.set(mode if mode in ("file", "dir", "both") else "file")
            self.var_shuffle.set(bool(self.store.current.get("shuffle", False)))
            self.var_skip.set(bool(self.store.current.get("skip", True)))
        finally:
            self._loading = False
        self._refresh_example()

    def _sync_store(self):
        for f in renamer.LIST_FIELDS:
            self.store.current[f] = self.vars[f].get().strip()
        self.store.current["date"] = self.var_date.get().strip()
        self.store.current["separator"] = self.var_sep.get()
        self.store.current["date_sep"] = self.var_dsep.get()
        self.store.current["start_num"] = self.var_start.get().strip()
        self.store.current["mode"] = self.var_mode.get() or "file"
        self.store.current["shuffle"] = bool(self.var_shuffle.get())
        self.store.current["skip"] = bool(self.var_skip.get())

    def _example_suffix(self):
        """示例后缀：优先用第一个目标的后缀，没有目标时按模式猜。"""
        if self.targets:
            path, is_dir = self.targets[0]
            return "" if is_dir else path.suffix
        return "" if self.var_mode.get() == "dir" else ".mp4"

    def _refresh_example(self):
        if getattr(self, "_loading", False):
            return
        self._sync_store()

        if self.store.rule_empty():
            self.lbl_example.configure(text="—", foreground=T.DIM)
            if hasattr(self, "lbl_sep_hint"):
                self.lbl_sep_hint.configure(text=EMPTY_RULE_HINT)
            return

        prefix = self.store.prefix_text()
        spec = self.store.number_spec()
        sep = self.store.separator()
        name = renamer.make_new_name(prefix, 0, spec,
                                     self._example_suffix(), sep)
        self.lbl_example.configure(text=name, foreground=T.ACCENT)
        if hasattr(self, "lbl_sep_hint"):
            self.lbl_sep_hint.configure(
                text="段间「%s」 · 日期「%s」" % (_visible(sep),
                                                 _visible(self.store.date_sep()))
            )

    def _save_option(self, field):
        val = self.vars[field].get().strip()
        if not val:
            messagebox.showwarning("提示", "请先填写%s" % renamer.FIELD_LABELS[field])
            return
        self.store.add_option(field, val)
        self.combos[field].configure(values=self.store.options.get(field, []))
        self._refresh_example()
        self._status("%s「%s」已保存" % (renamer.FIELD_LABELS[field], val), "ok")

    def _delete_option(self, field):
        val = self.vars[field].get().strip()
        if not val:
            messagebox.showwarning("提示", "请先选择要删除的选项")
            return
        if not messagebox.askyesno("确认", "从历史下拉中删除「%s」？" % val):
            return
        self.store.remove_option(field, val)
        self.combos[field].configure(values=self.store.options.get(field, []))
        self.vars[field].set(self.store.get(field))
        self._refresh_example()

    # ---------------- 文件 ----------------
    def _on_paths(self, paths):
        self.source_paths = list(paths)
        mode = self.var_mode.get()
        targets = renamer.collect_targets(paths, mode)
        if not targets:
            if mode == "dir":
                self._status("这里的目录下没有子文件夹可供重命名", "warn")
            elif mode == "both":
                self._status("没有找到子文件夹或音视频文件", "warn")
            else:
                self._status("没有找到支持的媒体文件（mcap / mp4 / mov / mkv / mp3 / wav …）", "warn")
            return
        self.targets = targets
        self._refresh_example()
        self._preview(True)
        if len(paths) == 1 and os.path.isdir(paths[0]):
            shown = paths[0]
            if len(shown) > 58:
                shown = "…" + shown[-56:]
            self.lbl_path.configure(text=shown)
        else:
            self.lbl_path.configure(text="已选择 %d 个路径" % len(paths))

    def _clear(self):
        self.targets = []
        self.source_paths = []
        self.plan = []
        self._stale = False
        self._sheet_reset()
        self.lbl_path.configure(text="")
        self._status("等待选择文件")

    def _preview(self, regenerate=True):
        if not self.targets:
            return
        self._sync_store()

        if self.store.rule_empty():
            self.plan = []
            self._stale = True
            self._sheet_reset()
            self._status(EMPTY_RULE_HINT, "warn")
            return

        # regenerate=True 才重新随机排序；改规则时用稳定顺序，避免列表乱跳
        self.plan, prefix = renamer.build_plan(
            self.targets, self.store,
            shuffle=self.var_shuffle.get() if regenerate else False,
            skip_named=self.var_skip.get(),
        )

        self._stale = False
        self._sheet_reset()
        pending = 0
        skipped = 0
        dirs = 0
        for i, it in enumerate(self.plan, 1):
            if it.is_dir:
                dirs += 1
            tag = "skip" if it.skipped else "new"
            n = self.tree.get_total_rows()
            self.tree.insert_row(
                row=(str(i), "文件夹" if it.is_dir else "文件",
                     it.old_name,
                     "" if it.skipped else it.new_name,
                     self._where(it.path)),
                idx=n,
            )
            color = T.MUTED if it.skipped else T.OK
            self.tree.highlight_rows(
                [n], fg=color, bg=W.zebra_bg() if n % 2 else None)
            if it.skipped:
                skipped += 1
            else:
                pending += 1
        msg = ("前缀「%s」· 已加载 %d 个（文件夹 %d）· 待重命名 %d 个 · 跳过 %d 个"
               % (prefix or "（空）", len(self.plan), dirs, pending, skipped))
        try:
            self.tree.set_currently_selected(0, 0)
        except Exception:
            pass
        W.autofit_columns(self.tree, self._heads)
        dup = self.store.number_spec() is None and pending > 1
        if dup:
            msg += "　·　未填起始编号，%d 个对象会重名" % pending
        self._status(msg, "warn" if dup else "info")

    def _where(self, path):
        """相对最近一个拖入根目录的位置。"""
        try:
            ap = os.path.abspath(str(path))
            for root in self.source_paths:
                rp = os.path.abspath(root)
                if os.path.isfile(rp):
                    rp = os.path.dirname(rp)
                low = ap.lower()
                if low == rp.lower() or low.startswith(rp.lower() + os.sep):
                    rel = os.path.relpath(os.path.dirname(ap), rp)
                    return "" if rel == "." else rel
        except ValueError:  # Windows 上跨盘符算相对路径会抛
            pass
        return os.path.dirname(str(path))

    def _run(self):
        # 「执行重命名」是用户认可当前配置的动作，在这里落盘
        self.save_config()
        if self.store.rule_empty():
            messagebox.showwarning("提示", EMPTY_RULE_HINT)
            return
        if not self.plan:
            messagebox.showinfo("提示", "请先选择文件并预览")
            return
        todo = [it for it in self.plan if not it.skipped]
        if not todo:
            messagebox.showinfo("提示", "没有需要重命名的文件")
            return
        n_dir = sum(1 for it in todo if it.is_dir)
        n_file = len(todo) - n_dir
        if not messagebox.askyesno(
            "确认", "将重命名 %d 个文件、%d 个文件夹，继续？" % (n_file, n_dir)
        ):
            return

        ok, errors = renamer.execute_plan(todo)

        if errors:
            detail = "\n".join("%s：%s" % e for e in errors[:8])
            messagebox.showwarning("部分失败", "成功 %d 个，失败 %d 个\n\n%s"
                                   % (ok, len(errors), detail))
            self._status("⚠ 成功 %d 个，失败 %d 个" % (ok, len(errors)), "warn")
        else:
            self._status("✓ 成功重命名 %d 个对象" % ok, "ok")

        # 拖入的是单个文件时，旧路径已失效，换成本次改名后的新路径再重扫
        if any(not os.path.isdir(p) for p in self.source_paths):
            mapping = {str(it.path): str(it.path.with_name(it.new_name))
                       for it in todo if not it.is_dir}
            self.source_paths = [mapping.get(str(p), p) for p in self.source_paths]
        self._on_paths(self.source_paths)

    # ---------------- 状态 ----------------
    def _status(self, text, kind="info"):
        self.lbl_status.configure(
            text=text, foreground=T.STATUS_COLORS.get(kind, T.STATUS_COLORS["info"]))

    def save_config(self):
        """把当前规则写进 config.json（关闭窗口时调用）。"""
        self._sync_store()
        return self.store.save()
