# -*- coding: utf-8 -*-
"""共享主题：颜色、字体、DPI 缩放、格式化函数。"""

# ---------------- 配色（全部走 Windows 系统色，跟随系统主题） ----------------
BG = "SystemButtonFace"
TEXT = "SystemWindowText"
DIM = "SystemGrayText"
MUTED = "SystemGrayText"
ACCENT = "SystemHighlight"
OK = "#1a7f37"
WARN = "#b45309"
ERR = "#c62828"
# 自定义标签栏：选中项与内容区连成一片
TAB_ON_BG = "#dbe6f6"
TAB_ON_FG = "#17365d"
# 表格网格线 / 统计卡片边框
LINE = "#a8b2c0"
LINE_DARK = "#4b515a"
CARD_BORDER = "#d6dbe2"
CARD_BORDER_DARK = "#3a3f47"
# tksheet 表格外框网格线
GRID = "#c7ccd4"
GRID_DARK = "#3f444c"
BG_DARK = "#1e1f22"

# 状态栏文字颜色：kind -> color
STATUS_COLORS = {
    "info": "SystemGrayText",
    "ok": OK,
    "warn": WARN,
    "error": ERR,
}

FONT_FAMILY = "Segoe UI"
MONO_FAMILY = "Consolas"

_scale = 1.0


def init(root):
    """在 Tk() 之后调用一次：取 DPI 缩放倍率。"""
    global _scale
    try:
        _scale = float(root.winfo_fpixels("1i")) / 96.0
    except Exception:
        _scale = 1.0
    if _scale <= 0.5:
        _scale = 1.0
    return _scale


def S(v):
    """像素尺寸按 DPI 缩放。"""
    return int(round(v * _scale))


def font(size=10, bold=False, mono=False):
    """返回三元组字体描述。

    tksheet 等控件会直接索引 font[2]，二元组会越界，所以统一补全 weight。
    """
    fam = MONO_FAMILY if mono else FONT_FAMILY
    return (fam, size, "bold" if bold else "normal")


# ---------------- 格式化 ----------------
def fmt_hms(sec):
    """秒 -> H:MM:SS.mmm。"""
    sec = float(sec or 0)
    neg = sec < 0
    sec = abs(sec)
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60
    out = "%d:%02d:%06.3f" % (h, m, s) if h else "%d:%06.3f" % (m, s)
    return "-" + out if neg else out


def fmt_hours(sec):
    return "%.2f" % (float(sec or 0) / 3600.0)


def fmt_minutes(sec):
    return "%.2f" % (float(sec or 0) / 60.0)


def fmt_secs(sec):
    return "%.3f" % float(sec or 0)


def fmt_time_ns(ns, tz_offset=8):
    """Unix 纳秒 -> HH:MM:SS.mmm。"""
    try:
        sec = ns / 1_000_000_000 + tz_offset * 3600
        total = int(sec)
        frac = sec - total
        h = (total // 3600) % 24
        m = (total % 3600) // 60
        s = total % 60
        return "%02d:%02d:%02d.%03d" % (h, m, s, int(frac * 1000))
    except Exception:
        return "-"


def fmt_size(size_bytes):
    s = float(size_bytes or 0)
    if s < 1024:
        return "%.0f B" % s
    if s < 1024 * 1024:
        return "%.1f KB" % (s / 1024)
    if s < 1024 ** 3:
        return "%.1f MB" % (s / 1024 ** 2)
    return "%.2f GB" % (s / 1024 ** 3)
