# -*- coding: utf-8 -*-
"""共享 UI 组件：拖拽区、统计卡片、按钮、Treeview 配置。

统一使用 Windows 原生观感：能走 ttk 的全部用 ttk 默认样式，
必须用 tk 控件的地方取系统色（SystemButtonFace / SystemWindow）。
"""

import os
import tkinter as tk
from tkinter import filedialog, ttk

from . import theme as T


def parse_drop_paths(tk_root, data):
    """把 tkdnd 的 <<Drop>> 数据解析成「真实存在」的路径列表。"""
    try:
        paths = list(tk_root.splitlist(data))
    except Exception:
        paths = [data]
    out = []
    for p in paths:
        p = str(p).strip().strip("{}").strip('"')
        if p and os.path.exists(p):
            out.append(p)
    return out


# ---------------- 拖拽区 ----------------
class DropZone(tk.Frame):
    """支持「拖入 / 点击选择」的区域：保留两个入口，走系统原生对话框。"""

    def __init__(self, master, text, hint, on_paths, height=96):
        super().__init__(master, bg="SystemButtonFace", relief="groove",
                         borderwidth=2, cursor="hand2")
        self.on_paths = on_paths
        self._last_dir = None

        self.title = tk.Label(self, text=text, font=T.font(12, bold=True),
                              bg="SystemButtonFace", fg="SystemWindowText",
                              justify="center")
        self.title.pack(pady=(T.S(8), 0))

        self.hint = tk.Label(self, text=hint, font=T.font(11),
                             bg="SystemButtonFace", fg="SystemGrayText",
                             justify="center")
        self.hint.pack(pady=(T.S(3), 0))

        row = tk.Frame(self, bg="SystemButtonFace")
        row.pack(pady=(T.S(4), T.S(6)))
        self.link_dir = self._link(row, "选择目录", self.pick_dir)
        tk.Label(row, text="|", font=T.font(11), bg="SystemButtonFace",
                 fg="SystemGrayText").pack(side="left", padx=T.S(12))
        self.link_file = self._link(row, "选择文件", self.pick_files)

        for w in (self, self.title, self.hint, row,
                  self.link_dir, self.link_file):
            self._hook(w)

    # ---- 交互 ----
    def _link(self, parent, text, cmd):
        lbl = tk.Label(parent, text=text, font=T.font(11),
                       bg="SystemButtonFace", fg="#0b5cd5", cursor="hand2")
        lbl.pack(side="left")
        lbl.bind("<Button-1>", lambda e: cmd())
        return lbl

    def _hook(self, w):
        # tkdnd 在某些控件上注册会失败（如 ttk 内部元素），失败即跳过
        try:
            w.drop_target_register("*")
            w.dnd_bind("<<Drop>>", self._on_drop)
            w.dnd_bind("<<DropEnter>>", self._on_enter)
            w.dnd_bind("<<DropLeave>>", self._on_leave)
        except Exception:
            pass

    def _tint(self, color):
        def walk(w):
            try:
                w.configure(bg=color)
            except Exception:
                pass
            for c in w.winfo_children():
                walk(c)
        walk(self)

    def _on_enter(self, event):
        self._tint("#eaf1fe")
        return event.action

    def _on_leave(self, event):
        self._tint("SystemButtonFace")
        return event.action

    def _on_drop(self, event):
        self._tint("SystemButtonFace")
        paths = parse_drop_paths(self.tk, event.data)
        if paths:
            self._remember(paths[0])
            self.on_paths(paths)
        return "copy"

    def _remember(self, path):
        self._last_dir = path if os.path.isdir(path) else os.path.dirname(path)

    # ---- 点击选择 ----
    def pick_dir(self):
        """系统「选择文件夹」对话框。"""
        path = filedialog.askdirectory(
            title="选择要处理的文件夹", initialdir=self._last_dir or None)
        if path:
            self._remember(path)
            self.on_paths([path])

    def pick_files(self):
        """系统「打开」对话框，可多选文件。"""
        paths = filedialog.askopenfilenames(
            title="选择媒体文件", initialdir=self._last_dir or None,
            filetypes=[("媒体 / MCAP 文件",
                        "*.mcap *.mp4 *.mov *.mkv *.avi *.mp3 *.wav *.flac *.m4a *.aac *.ogg *.wma"),
                       ("所有文件", "*.*")],
        )
        if paths:
            paths = list(paths)
            self._remember(paths[0])
            self.on_paths(paths)


# ---------------- 统计卡片 ----------------
class StatCard(ttk.LabelFrame):
    """原生分组框样式的统计卡片。"""

    def __init__(self, master, label, initial="0", value_size=18):
        super().__init__(master, text=label, padding=(T.S(8), T.S(1), T.S(8), T.S(5)))
        # readonly Entry：外观与纯文字一致，但可以用鼠标选中、Ctrl+C 复制
        self._var = tk.StringVar(value=str(initial))
        self.value = tk.Entry(
            self, textvariable=self._var, state="readonly", width=10,
            font=T.font(value_size, bold=True),
            readonlybackground="SystemButtonFace",
            foreground="SystemWindowText",
            relief="flat", borderwidth=0, highlightthickness=0,
            selectbackground="SystemHighlight",
            selectforeground="SystemHighlightText",
            justify="left",
        )
        self.value.pack(fill="x")

    def set(self, text, color=None):
        self._var.set(str(text))
        if color:
            self.value.configure(foreground=color)


# ---------------- 按钮 ----------------
def make_button(master, text, command, kind="default", width=None, state="normal"):
    """统一走 ttk.Button 原生外观（kind 仅为兼容调用方保留）。"""
    b = ttk.Button(master, text=text, command=command,
                   padding=(T.S(8), T.S(3)))
    # ttk 默认 width=-11（11 字符），不指定时改回 -1 按内容自适应
    b.configure(width=width if width else -1)
    b.configure(state=state)
    return b


def make_check(master, text, var):
    return ttk.Checkbutton(master, text=text, variable=var)


# ---------------- Treeview ----------------
def setup_tree(tree, hbar=True):
    tree.configure(show="headings", selectmode="browse")
    sb = ttk.Scrollbar(tree.master, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=sb.set)
    sb.pack(side="right", fill="y")
    if hbar:
        hb = ttk.Scrollbar(tree.master, orient="horizontal", command=tree.xview)
        tree.configure(xscrollcommand=hb.set)
        hb.pack(side="bottom", fill="x")
    return sb


def configure_tree_style(style):
    """表格外观：只调行高与字体，颜色全部交给系统主题。"""
    style.configure("Treeview", rowheight=T.S(26), font=T.font(11))
    style.configure("Treeview.Heading", font=T.font(11, bold=True),
                    padding=(T.S(4), T.S(4)))


def configure_tab_style(style):
    """标签页外观：选中/未选中同样字号，加大内边距。"""
    style.configure("TNotebook.Tab", font=T.font(14, bold=True),
                    padding=(T.S(30), T.S(10)))
