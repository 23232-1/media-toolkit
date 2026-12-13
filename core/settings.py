# -*- coding: utf-8 -*-
"""应用级设置：默认启动页 + 时长统计的默认选项。"""

import json
import os

DEFAULTS = {
    "default_tab": "duration",      # duration / rename
    "duration_dedup": True,         # 多视角视频只计一次
    "duration_fast": True,          # 快速模式（只读摘要）
    "duration_auto": True,          # 读取后自动导出 Excel
}


def load(path):
    data = dict(DEFAULTS)
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            tab = raw.get("default_tab")
            if tab in ("duration", "rename"):
                data["default_tab"] = tab
            for k in ("duration_dedup", "duration_fast", "duration_auto"):
                if isinstance(raw.get(k), bool):
                    data[k] = raw[k]
    except Exception:
        pass
    return data


def save(path, data):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
    except Exception:
        pass
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
        return True
    except Exception:
        return False
