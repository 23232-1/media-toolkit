# -*- coding: utf-8 -*-
"""音视频工具集 —— 安装 / 卸载程序。

打包时把便携版目录压成 payload.zip 一起嵌进来（onefile）。
    python -m PyInstaller --onefile --noconsole --add-data "payload.zip;." build/installer.py

运行：
    安装程序.exe               图形化安装
    安装程序.exe --silent D:\\\\ABC    静默安装到指定目录
    安装程序.exe --uninstall   卸载（由安装目录里的「卸载.exe」调用）
"""

import base64
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import winreg
import zipfile

APP_NAME = "音视频工具集"
APP_VER = "1.3.0"
APP_PUBLISHER = "音视频工具集"
EXE_NAME = "音视频工具集.exe"
UNINST_NAME = "卸载.exe"
REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\%s" % APP_NAME
NO_WINDOW = 0x08000000


def resource(name):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


def default_dir():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "Programs", APP_NAME)


def start_menu_dir():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "Microsoft", "Windows", "Start Menu", "Programs")


def desktop_dir():
    return os.path.join(os.path.expanduser("~"), "Desktop")


def _ps(script):
    enc = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
         "-EncodedCommand", enc],
        creationflags=NO_WINDOW, capture_output=True, timeout=60)


def make_shortcut(lnk, target, workdir, icon=""):
    lnk = lnk.replace("'", "''")
    script = (
        "$ws = New-Object -ComObject WScript.Shell;"
        "$s = $ws.CreateShortcut('%s');"
        "$s.TargetPath = '%s';"
        "$s.WorkingDirectory = '%s';"
        "%s"
        "$s.Save()"
    ) % (lnk, target.replace("'", "''"), workdir.replace("'", "''"),
         ("$s.IconLocation = '%s';" % icon.replace("'", "''")) if icon else "")
    _ps(script)


def write_uninstall_key(dest):
    exe = os.path.join(dest, EXE_NAME)
    uninst = os.path.join(dest, UNINST_NAME)
    size = 0
    for base, _dirs, files in os.walk(dest):
        for f in files:
            try:
                size += os.path.getsize(os.path.join(base, f))
            except OSError:
                pass
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_PATH) as k:
        winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
        winreg.SetValueEx(k, "DisplayVersion", 0, winreg.REG_SZ, APP_VER)
        winreg.SetValueEx(k, "Publisher", 0, winreg.REG_SZ, APP_PUBLISHER)
        winreg.SetValueEx(k, "InstallLocation", 0, winreg.REG_SZ, dest)
        winreg.SetValueEx(k, "DisplayIcon", 0, winreg.REG_SZ, exe)
        winreg.SetValueEx(k, "UninstallString", 0, winreg.REG_SZ,
                          '"%s" --uninstall' % uninst)
        winreg.SetValueEx(k, "QuietUninstallString", 0, winreg.REG_SZ,
                          '"%s" --uninstall --silent' % uninst)
        winreg.SetValueEx(k, "EstimatedSize", 0, winreg.REG_DWORD,
                          int(size / 1024))
        winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)


def install(dest, desktop=True, menu=True, on_step=None):
    payload = resource("payload.zip")
    if not os.path.isfile(payload):
        raise RuntimeError("安装文件缺失，请重新下载安装包")

    if on_step:
        on_step("正在准备安装目录…")
    os.makedirs(dest, exist_ok=True)

    if on_step:
        on_step("正在解压程序文件（约 40 MB）…")
    with zipfile.ZipFile(payload) as z:
        z.extractall(dest)

    exe = os.path.join(dest, EXE_NAME)
    if not os.path.isfile(exe):
        raise RuntimeError("解压完成但没有找到 %s" % EXE_NAME)

    if on_step:
        on_step("正在创建开始菜单快捷方式…")
    if menu:
        try:
            sdir = os.path.join(start_menu_dir(), APP_NAME)
            os.makedirs(sdir, exist_ok=True)
            make_shortcut(os.path.join(sdir, "%s.lnk" % APP_NAME), exe, dest, exe)
            make_shortcut(os.path.join(sdir, "卸载 %s.lnk" % APP_NAME),
                          os.path.join(dest, UNINST_NAME), dest, exe)
        except Exception:
            pass

    if desktop:
        if on_step:
            on_step("正在创建桌面快捷方式…")
        try:
            make_shortcut(os.path.join(desktop_dir(), "%s.lnk" % APP_NAME),
                          exe, dest, exe)
        except Exception:
            pass

    if on_step:
        on_step("正在注册卸载信息…")
    try:
        shutil.copy2(sys.executable, os.path.join(dest, UNINST_NAME))
    except Exception:
        pass
    write_uninstall_key(dest)

    if on_step:
        on_step("安装完成")
    return exe


def uninstall(silent=False):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH) as k:
            dest = winreg.QueryValueEx(k, "InstallLocation")[0]
    except OSError:
        dest = os.path.dirname(os.path.abspath(sys.executable))

    # 清理快捷方式
    for lnk in (os.path.join(desktop_dir(), "%s.lnk" % APP_NAME),
                os.path.join(start_menu_dir(), APP_NAME, "%s.lnk" % APP_NAME),
                os.path.join(start_menu_dir(), APP_NAME,
                             "卸载 %s.lnk" % APP_NAME)):
        try:
            os.remove(lnk)
        except OSError:
            pass
    try:
        os.rmdir(os.path.join(start_menu_dir(), APP_NAME))
    except OSError:
        pass

    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, REG_PATH)
    except OSError:
        pass

    # 自身在安装目录里，删不掉自己 —— 复制到 TEMP 再删
    me = os.path.abspath(sys.executable)
    tmp = os.path.join(tempfile.gettempdir(), "_uninst_%s.exe" % APP_NAME)
    try:
        shutil.copy2(me, tmp)
    except Exception:
        tmp = None

    if os.path.basename(me) == UNINST_NAME and tmp:
        subprocess.Popen('cmd /c ping -n 3 127.0.0.1 >nul & del /f /q "%s" '
                         '& rmdir /s /q "%s"' % (tmp, dest),
                         shell=True, creationflags=NO_WINDOW)
        return dest
    shutil.rmtree(dest, ignore_errors=True)
    return dest


# ---------------- 图形界面 ----------------
def run_gui():
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox

    root = tk.Tk()
    root.title("%s %s 安装程序" % (APP_NAME, APP_VER))
    root.resizable(False, False)

    try:
        ctypes = __import__("ctypes")
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        scale = root.winfo_fpixels("1i") / 96.0
    except Exception:
        scale = 1.0

    def S(v):
        return int(round(v * scale))

    root.configure(bg="SystemButtonFace")
    style = ttk.Style(root)
    for theme in ("vista", "winnative", "xpnative", "clam"):
        if theme in style.theme_names():
            style.theme_use(theme)
            break
    root.option_add("*Font", ("Segoe UI", 9))

    frame = ttk.Frame(root, padding=S(18))
    frame.pack(fill="both", expand=True)

    ttk.Label(frame, text="欢迎安装 %s" % APP_NAME,
              font=("Segoe UI", 14, "bold")).pack(anchor="w")
    ttk.Label(frame, text="批量重命名 · MCAP / 音视频时长统计　v%s" % APP_VER,
              foreground="#555").pack(anchor="w", pady=(S(4), S(14)))

    ttk.Label(frame, text="安装位置").pack(anchor="w")
    row = ttk.Frame(frame)
    row.pack(fill="x", pady=(S(4), S(12)))
    path_var = tk.StringVar(value=default_dir())
    entry = ttk.Entry(row, textvariable=path_var, width=52)
    entry.pack(side="left", fill="x", expand=True)

    def browse():
        d = filedialog.askdirectory(initialdir=os.path.dirname(path_var.get()),
                                    title="选择安装位置")
        if d:
            path_var.set(os.path.normpath(os.path.join(d, APP_NAME)))

    ttk.Button(row, text="浏览…", command=browse).pack(side="left", padx=(S(6), 0))

    desk = tk.BooleanVar(value=True)
    menu = tk.BooleanVar(value=True)
    ttk.Checkbutton(frame, text="创建桌面快捷方式", variable=desk).pack(anchor="w")
    ttk.Checkbutton(frame, text="创建开始菜单快捷方式", variable=menu).pack(anchor="w")

    ttk.Separator(frame).pack(fill="x", pady=S(14))

    status = ttk.Label(frame, text="点击「立即安装」开始", foreground="#444")
    status.pack(anchor="w")
    bar = ttk.Progressbar(frame, mode="indeterminate", length=S(420))
    bar.pack(fill="x", pady=(S(6), S(10)))

    btns = ttk.Frame(frame)
    btns.pack(fill="x")

    state = {"done": False, "exe": None}
    q = queue.Queue()

    def poll():
        try:
            while True:
                kind, value = q.get_nowait()
                if kind == "step":
                    status.configure(text=value)
                elif kind == "error":
                    bar.stop()
                    status.configure(text="安装失败：%s" % value)
                    messagebox.showerror("安装失败", str(value))
                    install_btn.configure(state="normal")
                elif kind == "done":
                    bar.stop()
                    state["done"] = True
                    state["exe"] = value
                    status.configure(text="安装完成：%s" % value, foreground="#1a7f37")
                    install_btn.configure(state="disabled", text="已安装")
                    run_btn.configure(state="normal")
                    finish_btn.configure(text="关闭")
        except queue.Empty:
            pass
        root.after(120, poll)

    def worker(dest):
        try:
            exe = install(dest, desktop=desk.get(), menu=menu.get(),
                          on_step=lambda s: q.put(("step", s)))
            q.put(("done", exe))
        except Exception as e:
            q.put(("error", e))

    def start():
        dest = os.path.normpath(path_var.get().strip())
        if not dest or len(dest) < 4:
            messagebox.showwarning("安装位置无效", "请选择一个具体的安装目录")
            return
        try:
            os.makedirs(dest, exist_ok=True)
            probe = os.path.join(dest, ".write_test")
            with open(probe, "w") as f:
                f.write("x")
            os.remove(probe)
        except Exception:
            messagebox.showerror("无法写入", "这个位置没有写入权限，请换一个目录：\n%s" % dest)
            return
        install_btn.configure(state="disabled", text="安装中…")
        entry.configure(state="disabled")
        bar.start(12)
        threading.Thread(target=worker, args=(dest,), daemon=True).start()

    def run_now():
        if state["exe"] and os.path.isfile(state["exe"]):
            try:
                os.startfile(state["exe"])
            except Exception:
                pass

    def finish():
        root.destroy()

    cancel_btn = ttk.Button(btns, text="取消", command=finish)
    cancel_btn.pack(side="right")
    finish_btn = ttk.Button(btns, text="关闭", command=finish)
    finish_btn.pack(side="right", padx=(0, S(8)))
    run_btn = ttk.Button(btns, text="立即运行", command=run_now, state="disabled")
    run_btn.pack(side="right", padx=(0, S(8)))
    install_btn = ttk.Button(btns, text="立即安装", command=start, default="active")
    install_btn.pack(side="right", padx=(0, S(8)))

    root.after(120, poll)
    root.update_idletasks()
    w, h = root.winfo_width(), root.winfo_height()
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    root.geometry("+%d+%d" % ((sw - w) // 2, (sh - h) // 3))
    root.mainloop()


def main():
    args = [a for a in sys.argv[1:]]
    if "--uninstall" in args:
        silent = "--silent" in args
        if not silent:
            import tkinter.messagebox as mb
            import tkinter as tk
            r = tk.Tk()
            r.withdraw()
            if not mb.askyesno("卸载 %s" % APP_NAME,
                               "确定要卸载 %s 吗？\n\n程序文件会被删除，导出的表格不会动。" % APP_NAME):
                return 0
            r.destroy()
        uninstall(silent=silent)
        return 0

    dest = None
    if "--silent" in args:
        i = args.index("--silent")
        if i + 1 < len(args):
            dest = args[i + 1]
        if not dest:
            dest = default_dir()
        try:
            install(dest)
        except Exception as e:
            sys.stderr.write("install failed: %s\n" % e)
            return 1
        return 0

    run_gui()
    return 0


if __name__ == "__main__":
    sys.exit(main())
