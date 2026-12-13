# -*- coding: utf-8 -*-
"""打便携版 zip：dist/音视频工具集 + release/使用说明.html。

用法：
    python build/package.py
"""
import os
import re
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DIST = os.path.join(ROOT, "dist", "音视频工具集")
RELEASE = os.path.join(ROOT, "release")
MANUAL = os.path.join(RELEASE, "使用说明.html")
DEDUP = os.path.join(RELEASE, "去重规则说明.md")


def app_version():
    with open(os.path.join(ROOT, "app.py"), encoding="utf-8") as f:
        m = re.search(r'APP_VER\s*=\s*"v([0-9.]+)"', f.read())
    return m.group(1) if m else "0.0.0"


def main():
    if not os.path.isdir(DIST):
        sys.exit("找不到 %s，先跑 PyInstaller" % DIST)
    if not os.path.isfile(MANUAL):
        sys.exit("找不到 %s" % MANUAL)

    exe = os.path.join(DIST, "音视频工具集.exe")
    src = os.path.join(ROOT, "app.py")
    if os.path.isfile(exe) and os.path.getmtime(exe) < os.path.getmtime(src):
        sys.exit("错误：dist 里的 exe 比 app.py 旧，先重跑 PyInstaller（或直接 python build/build_all.py）。\n"
                 "否则打包会把旧代码装进去。")

    ver = app_version()
    out = os.path.join(RELEASE, "音视频工具集_v%s.zip" % ver)
    if os.path.exists(out):
        os.remove(out)

    count = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for root, _dirs, files in os.walk(DIST):
            for name in files:
                full = os.path.join(root, name)
                rel = os.path.relpath(full, os.path.dirname(DIST))
                z.write(full, rel)
                count += 1
        # 使用说明 / 去重规则放在与 exe 同级目录
        z.write(MANUAL, os.path.join(os.path.basename(DIST), "使用说明.html"))
        if os.path.isfile(DEDUP):
            z.write(DEDUP, os.path.join(os.path.basename(DIST), "去重规则说明.md"))
            count += 1

    print("便携版：%s" % out)
    print("  %d 个文件，%.2f MB" % (count, os.path.getsize(out) / 1024 / 1024))


if __name__ == "__main__":
    main()
