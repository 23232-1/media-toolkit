# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：便携版（onedir）。

用法（在 media_toolkit 目录）：
    set PYTHONPATH=<工作区>\_pyi
    python -m PyInstaller --clean --noconfirm ^
        --workpath build\_work --distpath dist build\app.spec
"""

import os
import sys

from PyInstaller.utils.hooks import collect_all

ROOT = os.path.abspath(os.path.join(SPECPATH, os.pardir))
ICON = os.path.join(ROOT, "build", "icon.ico")

# libs 里的第三方包（tksheet 等）必须先能被 import，collect_all 才找得到
_LIBS = os.path.join(ROOT, "libs")
if _LIBS not in sys.path:
    sys.path.insert(0, _LIBS)

datas, binaries, hiddenimports = collect_all("tkinterdnd2")
_d2, _b2, _h2 = collect_all("tksheet")
datas += _d2
binaries += _b2
hiddenimports += _h2

hiddenimports += [
    # mcap 官方库
    "mcap", "mcap.reader", "mcap.summary", "mcap.stream_reader",
    "mcap.records", "mcap.exceptions", "mcap.writer",
    # 表格导出
    "openpyxl", "openpyxl.workbook", "openpyxl.workbook.workbook",
    "openpyxl.styles", "openpyxl.utils",
    # mcap 分块压缩
    "zstandard", "lz4", "lz4.frame", "lz4.block",
    # 本项目模块
    "core.mcap_reader", "core.media_probe", "core.renamer", "core.exporter",
    "ui.theme", "ui.widgets", "ui.tab_rename", "ui.tab_duration",
    "tksheet", "tksheet.sheet", "tksheet.main_table", "tksheet.column_headers",
    "tksheet.functions", "tksheet.other_functions", "tksheet.row_index",
]

excludes = [
    "numpy", "pandas", "matplotlib", "scipy", "PIL",
    "pytest", "setuptools", "pip", "wheel", "pydoc_data",
    "IPython", "jupyter", "notebook",
]

a = Analysis(
    [os.path.join(ROOT, "app.py")],
    pathex=[ROOT, os.path.join(ROOT, "libs")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="音视频工具集",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=ICON,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="音视频工具集",
)
