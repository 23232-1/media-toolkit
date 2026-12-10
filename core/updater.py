# -*- coding: utf-8 -*-
"""检查更新：查询 GitHub Release 接口，比较版本号。

只做「查有没有新版本」，不下载、不替换文件 —— 下载交给浏览器。
网络不通时返回 ok=False，绝不抛异常、不阻塞界面。
"""

import json
import re
import urllib.request

API = "https://api.github.com/repos/23232-1/media-toolkit/releases/latest"
FALLBACK = "https://github.com/23232-1/media-toolkit/releases/latest"
TIMEOUT = 6


def parse_ver(text):
    """'v1.4.2' → (1, 4, 2)；取不到数字返回 None。"""
    m = re.search(r"(\d+(?:\.\d+)*)", str(text or ""))
    if not m:
        return None
    return tuple(int(x) for x in m.group(1).split("."))


def is_newer(latest, current):
    """latest 是否比 current 新。无法解析时返回 False（不误报有新版本）。"""
    a, b = parse_ver(latest), parse_ver(current)
    if a is None or b is None:
        return False
    n = max(len(a), len(b))
    return a + (0,) * (n - len(a)) > b + (0,) * (n - len(b))


def _opener():
    """显式禁用系统代理。

    办公电脑的 IE 代理可能指向一个已经停用的端口，urllib 默认会走它，
    表现是连不上或超时；这里绕过，直连 GitHub。
    """
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _reason(exc):
    name = type(exc).__name__
    text = str(exc)
    if "Timeout" in name or "timed out" in text:
        return "连接超时"
    if "SSL" in name or "URLError" in name or "Connection" in name:
        return "无法连接更新服务器"
    if "HTTPError" in name:
        return "更新服务器返回错误"
    return "检查失败（%s）" % name


def check(current):
    """查询最新版本。

    返回 dict：
      ok        True 表示查询成功
      version   最新版本号（如 v1.5.0）
      newer     是否比 current 新
      notes     更新说明（可能为空）
      url       下载页面
      published 发布日期（可能为空）
      error     失败原因（ok=False 时有值）
    """
    req = urllib.request.Request(
        API,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "media-toolkit-update-check",
        },
    )
    try:
        with _opener().open(req, timeout=TIMEOUT) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception as e:
        return {"ok": False, "error": _reason(e)}

    tag = data.get("tag_name") or ""
    return {
        "ok": True,
        "version": tag,
        "newer": is_newer(tag, current),
        "notes": (data.get("body") or "").strip(),
        "url": data.get("html_url") or FALLBACK,
        "published": (data.get("published_at") or "")[:10],
    }
