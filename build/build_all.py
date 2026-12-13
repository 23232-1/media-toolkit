# -*- coding: utf-8 -*-
"""一键构建：PyInstaller -> 便携版 zip -> 安装包 exe。

用法（在 media_toolkit 目录）：
    python build/build_all.py
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PYI = os.path.join(os.path.dirname(ROOT), "_pyi")      # PyInstaller 解压目录
INNO = os.path.join(os.path.dirname(ROOT), "_inno", "ISCC.exe")


def run(cmd, env=None):
    print(">>", " ".join(cmd[:3]), "...", flush=True)
    r = subprocess.run(cmd, cwd=ROOT, env=env)
    if r.returncode != 0:
        sys.exit("失败，退出码 %d" % r.returncode)


def main():
    env = dict(os.environ)
    env["PYTHONPATH"] = PYI
    run([sys.executable, "-m", "PyInstaller", "--clean", "--noconfirm",
         "--workpath", "build/_work", "--distpath", "dist", "build/app.spec"], env)
    run([sys.executable, "build/package.py"], env)
    if not os.path.isfile(INNO):
        sys.exit("找不到 ISCC.exe：%s" % INNO)
    run([INNO, "build/setup.iss"], env)
    print("完成：dist/ + release/")


if __name__ == "__main__":
    main()