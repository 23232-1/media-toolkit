# -*- coding: utf-8 -*-
"""重命名业务逻辑：规则存储、前缀生成、预览计划、执行。"""

import json
import os
import random
from pathlib import Path

from .media_probe import MEDIA_EXTS

LIST_FIELDS = ("scene1", "scene2", "task")
FIELD_LABELS = {"scene1": "一级场景", "scene2": "二级场景", "task": "任务类型"}

DEFAULT_RULES = {
    "scene1": "",
    "scene2": "",
    "task": "",
    "date": "",
    "start_num": 1,
    "digits": 2,
}


class RuleStore:
    """规则（当前值 + 历史选项）持久化。"""

    def __init__(self, path):
        self.path = Path(path)
        self.current = dict(DEFAULT_RULES)
        self.options = {k: [] for k in LIST_FIELDS}
        self.load()

    # ---- 读写 ----
    def load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            return
        if not isinstance(data, dict):
            return
        for k in DEFAULT_RULES:
            if k in data:
                self.current[k] = data[k]
        for k in LIST_FIELDS:
            vals = data.get(k + "_list") or []
            if isinstance(vals, list):
                self.options[k] = [str(v) for v in vals if str(v).strip()]
        # 兼容旧文件可能把当前值存在同一层
        for k in LIST_FIELDS:
            if isinstance(data.get(k), str) and data[k]:
                self.current[k] = data[k]
                if data[k] not in self.options[k]:
                    self.options[k].insert(0, data[k])

    def save(self):
        data = dict(self.current)
        for k in LIST_FIELDS:
            data[k + "_list"] = self.options[k]
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)
            return True
        except Exception:
            return False

    # ---- 选项管理 ----
    def add_option(self, field, value):
        value = (value or "").strip()
        if not value:
            return
        lst = self.options.setdefault(field, [])
        if value in lst:
            lst.remove(value)
        lst.insert(0, value)
        del lst[50:]
        self.current[field] = value
        self.save()

    def remove_option(self, field, value=None):
        value = value if value is not None else self.current.get(field, "")
        lst = self.options.setdefault(field, [])
        if value in lst:
            lst.remove(value)
        if self.current.get(field) == value:
            self.current[field] = lst[0] if lst else ""
        self.save()

    # ---- 取值 ----
    def get(self, field, default=""):
        v = self.current.get(field, default)
        return v if isinstance(v, str) else str(v)

    def get_int(self, field, default, lo=1, hi=999):
        try:
            v = int(self.current.get(field, default))
        except (TypeError, ValueError):
            v = default
        return max(lo, min(hi, v))

    def effective_date(self):
        # 留空就表示「不要日期段」，不再回退到今天
        return self.get("date").strip()

    def separator(self):
        """段与段之间的分隔符（可为空）。"""
        return self.get("separator", " ")

    def date_sep(self):
        """日期内部的分隔符（把 2026-12-09 里的 - 换掉）。"""
        return self.get("date_sep", "-")

    def date_text(self):
        return self.effective_date().replace("-", self.date_sep())

    def prefix_parts(self):
        parts = [self.get(k).strip() for k in LIST_FIELDS if self.get(k).strip()]
        date = self.date_text()
        if date:
            parts.append(date)
        return parts

    def prefix_text(self):
        return self.separator().join(self.prefix_parts())


def make_new_name(prefix, index, start_num, digits, suffix, sep=" "):
    num = str(start_num + index).zfill(digits)
    if sep:
        return "%s%s%s%s" % (prefix, sep, num, suffix)
    return "%s%s%s" % (prefix, num, suffix)


def _display_name(path, is_dir):
    return path.name if is_dir else path.stem


def is_already_named(path, prefix, start_num, digits, is_dir=False, sep=" "):
    """名称是否已经是「前缀 + 分隔符 + 纯数字」形式。"""
    stem = _display_name(Path(path), is_dir)
    head = (prefix + sep) if prefix else ""
    if head and not stem.startswith(head):
        return False
    rest = stem[len(head):]
    return rest.isdigit() and len(rest) >= digits


class PlanItem:
    __slots__ = ("path", "old_name", "new_name", "skipped", "is_dir")

    def __init__(self, path, old_name, new_name, skipped, is_dir=False):
        self.path = Path(path)
        self.old_name = old_name
        self.new_name = new_name
        self.skipped = skipped
        self.is_dir = is_dir


def build_plan(targets, store, shuffle=False, skip_named=True):
    """生成重命名计划。

    targets: [(Path, is_dir), ...]
    返回 (items, prefix)
    """
    targets = [(Path(p), bool(d)) for p, d in targets]
    if shuffle:
        random.shuffle(targets)
    else:
        targets.sort(key=lambda x: (str(x[0].parent).lower(), x[0].name.lower()))

    prefix = store.prefix_text()
    sep = store.separator()
    start = store.get_int("start_num", 1)
    digits = store.get_int("digits", 2, 1, 9)

    items = []
    counter = 0
    for p, is_dir in targets:
        old_name = p.name
        if is_already_named(p, prefix, start, digits, is_dir, sep) and skip_named:
            items.append(PlanItem(p, old_name, "跳过（已符合规则）", True, is_dir))
            continue
        suffix = "" if is_dir else p.suffix
        new_name = make_new_name(prefix, counter, start, digits, suffix, sep)
        items.append(PlanItem(p, old_name, new_name, False, is_dir))
        counter += 1
    return items, prefix


def execute_plan(items):
    """执行重命名。先处理文件再处理文件夹，避免父目录改名导致路径失效。

    返回 (成功数, 失败列表[(名字, 原因)])。
    """
    ordered = [it for it in items if not it.is_dir] + [it for it in items if it.is_dir]
    ok = 0
    errors = []
    for it in ordered:
        if it.skipped:
            continue
        src = it.path
        dst = src.with_name(it.new_name)
        if dst == src:
            ok += 1
            continue
        if dst.exists() and os.path.normcase(str(dst)) != os.path.normcase(str(src)):
            errors.append((src.name, "目标已存在"))
            continue
        try:
            src.rename(dst)
            ok += 1
        except Exception as e:
            errors.append((src.name, str(e)))
    return ok, errors


def collect_targets(paths, mode="file"):
    """按模式收集待重命名对象。

    mode: 'file' 仅音视频文件 | 'dir' 仅直接子文件夹 | 'both' 两者
    返回 [(Path, is_dir), ...]
    """
    out = []
    seen = set()

    def add(p, is_dir):
        try:
            key = str(p.resolve()).lower()
        except Exception:
            key = str(p).lower()
        if key in seen:
            return
        seen.add(key)
        out.append((p, is_dir))

    for raw in paths:
        p = Path(raw)
        try:
            if p.is_dir():
                if mode in ("dir", "both"):
                    subs = sorted(
                        (x for x in p.iterdir()
                         if x.is_dir() and not x.name.startswith(".")),
                        key=lambda x: x.name.lower(),
                    )
                    for s in subs:
                        add(s, True)
                if mode in ("file", "both"):
                    files = sorted(
                        (x for x in p.rglob("*")
                         if x.is_file() and x.suffix.lower() in MEDIA_EXTS),
                        key=lambda x: str(x).lower(),
                    )
                    for f in files:
                        add(f, False)
            elif p.is_file():
                if mode in ("file", "both") and p.suffix.lower() in MEDIA_EXTS:
                    add(p, False)
        except Exception:
            continue
    return out
