# -*- coding: utf-8 -*-
"""音视频工具集 —— 主窗口（Windows 原生外观）。

标签页：
  1. 重命名          批量按「场景/任务/日期/编号」规则改名
  2. 音视频时长统计   MCAP 录制包 + 普通音视频的时长统计与导出
"""

import os
import platform
import sys
import threading
import traceback
import webbrowser

FROZEN = getattr(sys, "frozen", False)
if FROZEN:
    # 打包后：程序目录 = exe 所在目录，依赖已内置，不再走 libs
    HERE = os.path.dirname(os.path.abspath(sys.executable))
else:
    HERE = os.path.dirname(os.path.abspath(__file__))
    for _p in (os.path.join(HERE, "libs"), HERE):
        if _p not in sys.path:
            sys.path.insert(0, _p)

import tkinter as tk
from tkinter import messagebox, ttk

try:
    from tkinterdnd2 import TkinterDnD
    _BASE = TkinterDnD.Tk
    DND_OK = True
except Exception:
    _BASE = tk.Tk
    DND_OK = False

from core import updater
from ui import theme as T
from ui import widgets as W
from ui.tab_duration import DurationTab
from ui.tab_rename import RenameTab

APP_TITLE = "音视频工具集"
APP_VER = "v1.5.0"


def _windows_note():
    """老系统兼容提示。返回 (标题, 正文) 或 None。"""
    if os.name != "nt":
        return None
    try:
        v = sys.getwindowsversion()
    except Exception:
        return None
    if v.major >= 10:
        return None
    if v.major == 6 and v.minor >= 3:
        return ("系统版本提示",
                "当前系统是 Windows 8.1。\n\n"
                "本程序以 Windows 10 为基准开发和测试，\n"
                "在 8.1 上可能出现界面或编码异常，建议升级到 Windows 10。")
    return ("系统版本不受支持",
            "当前系统版本低于 Windows 8.1，本程序无法保证正常运行。\n"
            "请改用 Windows 10 及以上版本。")


def _win_label():
    try:
        v = sys.getwindowsversion()
        return "Windows %d.%d（build %d）" % (v.major, v.minor, v.build)
    except Exception:
        return platform.platform()


def _enable_dpi():
    if os.name != "nt":
        return
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


class App(_BASE):
    def __init__(self):
        super().__init__()
        T.init(self)
        self.title("%s %s" % (APP_TITLE, APP_VER))
        self._center(1450, 810)
        self.report_callback_exception = self._on_error

        style = ttk.Style(self)
        for name in ("vista", "winnative", "xpnative", "clam"):
            try:
                style.theme_use(name)
                break
            except Exception:
                continue
        W.configure_tree_style(style)

        self._build_menu()
        self._build_tabs()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _on_close(self):
        try:
            self.tab_rename.save_config()
            self.tab_rename.store.save()
        except Exception:
            pass
        self.destroy()

    # ---------------- 界面 ----------------
    def _center(self, w, h):
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w = min(w, int(sw * 0.92))
        h = min(h, int(sh * 0.88))
        self.geometry("%dx%d+%d+%d" % (w, h, (sw - w) // 2, (sh - h) // 3))
        self.minsize(1100, 660)


    # ---------------- 全局拖拽 ----------------
    def _bind_global_drop(self):
        """让整个窗口都能接收拖入的文件 / 文件夹，而不只是拖拽区。"""
        def walk(w):
            if isinstance(w, W.DropZone):
                return          # 拖拽区自己已经处理，避免重复触发
            try:
                w.drop_target_register("*")
                w.dnd_bind("<<Drop>>", self._global_drop)
            except Exception:
                pass
            for c in w.winfo_children():
                walk(c)

        walk(self)

    def _global_drop(self, event):
        out = W.parse_drop_paths(self.tk, event.data)
        if not out:
            return "copy"
        try:
            idx = self.nb.index(self.nb.select())
        except Exception:  # 尚未选中任何标签页时按时长统计页处理
            idx = 1
        tab = self.tab_rename if idx == 0 else self.tab_duration
        tab._on_paths(out)
        return "copy"

    def _build_menu(self):
        menubar = tk.Menu(self)

        m_file = tk.Menu(menubar, tearoff=0)
        m_file.add_command(label="选择目录…", command=lambda: self._pick("dir"))
        m_file.add_command(label="选择文件…", command=lambda: self._pick("file"))
        m_file.add_separator()
        m_file.add_command(label="退出", command=self._on_close)
        menubar.add_cascade(label="文件", menu=m_file)

        m_help = tk.Menu(menubar, tearoff=0)
        m_help.add_command(label="使用说明", command=self._open_manual)
        m_help.add_separator()
        m_help.add_command(label="检查更新…", command=self._check_update)
        m_help.add_separator()
        m_help.add_command(label="关于", command=self._about)
        menubar.add_cascade(label="帮助", menu=m_help)

        self.configure(menu=menubar)

    # ---------------------------------------------------------- 检查更新
    def _check_update(self):
        """后台查询最新版本，结果回到主线程提示。"""
        if getattr(self, "_checking", False):
            return
        self._checking = True
        threading.Thread(target=self._update_worker, daemon=True).start()

    def _update_worker(self):
        try:
            info = updater.check(APP_VER)
        except Exception as e:                      # 兜底：绝不让线程崩掉
            info = {"ok": False, "error": "检查失败（%s）" % type(e).__name__}
        self.after(0, lambda: self._update_done(info))

    def _update_done(self, info):
        self._checking = False
        if not info.get("ok"):
            messagebox.showwarning(
                "检查更新",
                "暂时无法检查更新：%s\n\n"
                "这台电脑可能没有外网，或网络受限。\n"
                "不影响程序使用，需要新版时可以手动到下载页面获取。"
                % info.get("error", "未知原因"),
                parent=self)
            return
        latest = info.get("version") or "?"
        if not info.get("newer"):
            messagebox.showinfo("检查更新", "已是最新版本 %s。" % APP_VER,
                                parent=self)
            return

        notes = (info.get("notes") or "").strip()
        if len(notes) > 700:
            notes = notes[:700].rstrip() + "…"
        lines = ["发现新版本 %s" % latest, "", "当前版本：%s" % APP_VER]
        if info.get("published"):
            lines.append("发布时间：%s" % info["published"])
        if notes:
            lines += ["", "更新说明：", notes]
        lines += ["", "是否打开下载页面？"]
        if messagebox.askyesno("检查更新", "\n".join(lines), parent=self):
            try:
                webbrowser.open(info.get("url") or updater.FALLBACK)
            except Exception:
                pass

    def _open_manual(self):
        """打开程序目录下的使用说明；找不到就提示。"""
        candidates = [
            os.path.join(HERE, "使用说明.html"),
            os.path.join(HERE, "使用说明.HTML"),
            os.path.join(HERE, "release", "使用说明.html"),
        ]
        for path in candidates:
            if os.path.exists(path):
                try:
                    os.startfile(path)
                except Exception as e:
                    messagebox.showwarning("打开失败", "无法打开使用说明：\n%s" % e,
                                           parent=self)
                return
        messagebox.showinfo(
            "使用说明",
            "未找到「使用说明.html」。\n\n已查找：\n%s" % "\n".join(candidates),
            parent=self)

    def _about(self):
        messagebox.showinfo(
            "关于",
            "%s %s\n\n批量重命名  ·  MCAP / 音视频时长统计\n\n"
            "纯本地处理，不上传任何文件。\n仅在手动点「检查更新」时访问 GitHub 查询版本号。\n\n"
            "运行环境：%s\nPython：%s"
            % (APP_TITLE, APP_VER, _win_label(), platform.python_version()),
        )

    def _pick(self, kind="dir"):
        """菜单入口：当前页选目录或选文件。"""
        try:
            idx = self.nb.index(self.nb.select())
        except Exception:  # 尚未选中任何标签页时按时长统计页处理
            idx = 1
        drop = self.tab_rename.drop if idx == 0 else self.tab_duration.drop
        if kind == "file":
            drop.pick_files()
        else:
            drop.pick_dir()

    def _build_tabs(self):
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=T.S(6), pady=T.S(6))

        self.tab_rename = RenameTab(self.nb, os.path.join(HERE, "config.json"))
        self.tab_duration = DurationTab(self.nb, os.path.join(HERE, "output"))

        self.nb.add(self.tab_rename, text="  重命名  ")
        self.nb.add(self.tab_duration, text="  时长统计  ")
        self.nb.select(1)
        self._bind_global_drop()

    # ---------------- 异常 ----------------
    def _on_error(self, exc, val, tb):
        detail = "".join(traceback.format_exception(exc, val, tb))
        try:
            with open(os.path.join(HERE, "error.log"), "a", encoding="utf-8") as f:
                f.write(detail + "\n")
        except Exception:
            pass
        messagebox.showerror("程序错误", "%s\n\n详情已写入 error.log" % val)


def _self_check():
    """供 启动.bat 调用：检查运行环境，返回退出码。"""
    print("Python :", sys.version.split()[0])
    print("系统   :", _win_label())
    _n = _windows_note()
    if _n:
        print("兼容   :", _n[1].replace("\n", " "))
    print("可执行 :", sys.executable)
    print("程序目录:", HERE)
    ok = True
    for name in ("tkinter", "tkinterdnd2", "mcap", "openpyxl"):
        try:
            __import__(name)
            print("  %-12s OK" % name)
        except Exception as e:
            ok = False
            print("  %-12s 失败：%s" % (name, e))
    print("结论   :", "环境正常" if ok else "环境异常")
    return 0 if ok else 1


def _fatal(title, detail):
    try:
        with open(os.path.join(HERE, "error.log"), "a", encoding="utf-8") as f:
            f.write(detail + "\n")
    except Exception:
        pass
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, detail[-1500:], title, 0x10)
    except Exception:
        print(detail)


def main():
    if "--check" in sys.argv:
        sys.exit(_self_check())
    try:
        _enable_dpi()
        app = App()
        note = _windows_note()
        if note:
            app.after(500, lambda: messagebox.showwarning(note[0], note[1], parent=app))
        rename_mode = "--rename" in sys.argv
        paths = [p for p in sys.argv[1:] if os.path.exists(p)]
        if rename_mode:
            app.nb.select(0)
            if paths:
                app.after(300, lambda: app.tab_rename._on_paths(paths))
        elif paths:
            app.after(300, lambda: app.tab_duration._on_paths(paths))
        app.mainloop()
    except Exception:
        _fatal("音视频工具集 启动失败", traceback.format_exc())
        raise


if __name__ == "__main__":
    main()
