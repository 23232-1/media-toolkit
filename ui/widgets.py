# -*- coding: utf-8 -*-
"""共享 UI 组件：拖拽区、统计卡片、按钮、Treeview 配置。

统一使用 Windows 原生观感：能走 ttk 的全部用 ttk 默认样式，
必须用 tk 控件的地方取系统色（SystemButtonFace / SystemWindow）。
"""

import os
import tkinter as tk
from tkinter import filedialog, ttk
import tkinter.font as tkfont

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


# ---------------- 分组卡片 ----------------
class Card(ttk.Frame):
    """无边框分组卡片：标题 + 细分隔线 + 内容区（往 card.body 里放控件）。"""

    def __init__(self, master, title="", **kw):
        super().__init__(master, **kw)
        pad = T.S(10)
        if title:
            ttk.Label(self, text=title, font=T.font(11, bold=True)).pack(
                anchor="w", padx=pad, pady=(T.S(4), 0))
            ttk.Separator(self, orient="horizontal").pack(
                fill="x", padx=pad, pady=(T.S(4), T.S(8)))
        self.body = ttk.Frame(self)
        self.body.pack(fill="both", expand=True, padx=pad, pady=(0, T.S(10)))


class StatCell(tk.Entry):
    """统计表里的数值单元格：只读、居中、可选中复制。"""

    def __init__(self, master, text="", size=18):
        self._var = tk.StringVar(value=str(text))
        super().__init__(master, textvariable=self._var, state="readonly",
                         font=T.font(size, bold=True), justify="center",
                         readonlybackground="#ffffff",
                         foreground="SystemWindowText",
                         relief="flat", borderwidth=0, highlightthickness=0,
                         selectbackground="SystemHighlight",
                         selectforeground="SystemHighlightText")

    def set(self, text):
        self._var.set(str(text))


def stat_separator(master):
    """统计卡片之间的竖线：tk.Frame + 指定颜色，比 ttk.Separator 明显。"""
    color = T.LINE_DARK if dark_mode() else T.LINE
    return tk.Frame(master, width=T.S(1), bg=color)


# ---------------- 统计卡片 ----------------
class StatCard(ttk.LabelFrame):
    """原生分组框样式的统计卡片（标题嵌在边框上，数值可选中复制）。"""

    def __init__(self, master, label, initial="0", value_size=18):
        super().__init__(master, text=label,
                         padding=(T.S(8), T.S(1), T.S(8), T.S(5)))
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


def make_check(master, text, var, command=None):
    return ttk.Checkbutton(master, text=text, variable=var, command=command)


# ---------------- Treeview ----------------
def dark_mode():
    """系统是否为深色模式（读注册表，取不到就当浅色）。"""
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
        try:
            val = winreg.QueryValueEx(key, "AppsUseLightTheme")[0]
        finally:
            winreg.CloseKey(key)
        return not bool(val)
    except Exception:
        return False


ZEBRA_LIGHT = "#f1f4f9"
ZEBRA_DARK = "#2b2d30"


def zebra_bg():
    """斑马纹底色，跟随深浅色主题。"""
    return ZEBRA_DARK if dark_mode() else ZEBRA_LIGHT


def setup_tree(tree, hbar=True):
    tree.configure(show="headings", selectmode="browse")
    tree.tag_configure("zebra",
                       background=ZEBRA_DARK if dark_mode() else ZEBRA_LIGHT)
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
    style.configure("Treeview", rowheight=T.S(30), font=T.font(11))
    style.configure("Treeview.Heading", font=T.font(11, bold=True),
                    padding=(T.S(4), T.S(4)))



def fit_columns(tree, ncols, stretch=None):
    """容器比列宽总和大时，把余量平分给 stretch 指定的列。"""
    idx = list(range(ncols)) if stretch is None else list(stretch)
    if not idx:
        return

    def _on_conf(e):
        try:
            cur = list(tree.get_column_widths())
        except Exception:
            return
        total = sum(cur)
        if e.width <= total + T.S(4):
            return
        extra = (e.width - total - T.S(4)) // len(idx)
        if extra <= 0:
            return
        for i in idx:
            if i < len(cur):
                cur[i] += extra
        try:
            tree.set_column_widths(cur)
        except Exception:
            pass

    tree.bind("<Configure>", _on_conf, add="+")


def autofit_columns(tree, heads, pad=None):
    """按「表头与所有单元格文本里最长的那个」重设列宽。"""
    pad = T.S(14) if pad is None else pad
    try:
        data = tree.get_sheet_data()
    except Exception:
        return
    if not data:
        return
    f = tkfont.Font(font=T.font(11))
    hf = tkfont.Font(font=T.font(11, bold=True))
    widths = []
    for j, head in enumerate(heads):
        need = hf.measure(head)
        for row in data:
            if j < len(row):
                need = max(need, f.measure(str(row[j] or "")))
        widths.append(need + pad)
    try:
        tree.set_column_widths(widths)
    except Exception:
        pass
