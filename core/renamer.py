# -*- coding: utf-8 -*-
"""重命名业务逻辑：规则存储、前缀生成、预览计划、执行。"""

import json
import os
import re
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
    "start_num": "",
    "separator": " ",     # 段间分隔符
    "date_sep": "-",      # 日期内部分隔符（空 = 20261213）
    "mode": "file",      # 重命名对象：file / dir / both
    "shuffle": False,    # 随机打乱顺序
    "skip": True,        # 跳过已符合规则的文件
}



DATE_FIELDS = ("year", "month", "day")


def parse_date(text):
    """把各种写法的日期拆成 (年[, 月[, 日]])，识别不出返回 None。

    完整写法   "2026-11-10" / "2026/11/10" / "2026.11.10" /
               "2026_11_10" / "2026 11 10" / "2026年11月10日" -> ('2026', '11', '10')
    年月       "2026-11" / "202611" / "2026年11月"            -> ('2026', '11')
    年月日连写 "20261110"                                     -> ('2026', '11', '10')
    月日连写   "1210" / "12-10" / "12月10日"                  -> ('12', '10')
    只有年份   "2026" / "2026年"                              -> ('2026',)
    """
    t = text.strip()
    if not t:
        return None
    groups = re.findall(r"\d+", t)
    if not groups:
        return None
    # 中文/符号分隔的多段：按段判断
    if len(groups) >= 3:
        return tuple(groups[:3])
    if len(groups) == 2:
        a, b = groups
        if len(a) == 4:
            return (a, b)          # 年-月
        if len(a) <= 2 and len(b) <= 2:
            return (a, b)          # 月-日
        return (a, b)
    g = groups[0]
    n = len(g)
    if n == 8:
        return (g[:4], g[4:6], g[6:])
    if n == 6:
        return (g[:4], g[4:])
    if n == 4:
        mm, dd = g[:2], g[2:]
        if 1 <= int(mm) <= 12 and 1 <= int(dd) <= 31:
            return (mm, dd)        # 1210 -> 12 月 10 日
        return (g,)                # 2026 -> 年
    if n == 2:
        return (g,)                # 两位按「月」处理
    return None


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

    def number_spec(self):
        """解析起始编号，返回 (起始值, 位数)；留空或非法返回 None（表示不编号）。

        "1" -> (1, 1)，"01" -> (1, 2)，"001" -> (1, 3)。
        位数由你输入的写法决定，编号递增时保持同样的宽度。
        """
        text = self.get("start_num").strip()
        if not text.isdigit():
            return None
        return int(text), len(text)

    def rule_empty(self):
        """场景 / 任务 / 日期 / 起始编号全空 → 没有任何可用的命名段。"""
        if any(self.get(k).strip() for k in LIST_FIELDS):
            return False
        return not self.date_text() and self.number_spec() is None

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
        """把日期输入规范化成「用日期分隔符拼起来」的形式。

        "202611" -> 2026_11、 "1210" -> 12_10、 "2026年11月10日" -> 2026_11_10；
        解析不出来就原样保留（只把 - 换成日期分隔符）。
        """
        raw = self.effective_date()
        if not raw:
            return ""
        parts = parse_date(raw)
        if not parts:
            return raw.replace("-", self.date_sep())
        return self.date_sep().join(parts)

    def prefix_parts(self):
        parts = [self.get(k).strip() for k in LIST_FIELDS if self.get(k).strip()]
        date = self.date_text()
        if date:
            parts.append(date)
        return parts

    def prefix_text(self):
        return self.separator().join(self.prefix_parts())


def make_new_name(prefix, index, spec, suffix, sep=" "):
    """按 prefix + 编号拼新名字；spec 为 None 表示不编号。"""
    parts = [prefix] if prefix else []
    if spec is not None:
        start, width = spec
        parts.append(str(start + index).zfill(width))
    body = (sep.join(parts) if sep else "".join(parts))
    return body + suffix


def _display_name(path, is_dir):
    return path.name if is_dir else path.stem


def is_already_named(path, prefix, spec, is_dir=False, sep=" "):
    """名称是否已经是「前缀 [+ 分隔符 + 纯数字]」形式。

    prefix 是用**当前**分隔符拼出来的，所以分隔符一改，prefix 就对不上，
    旧分隔符的文件不会被判为「已符合规则」，而会被重新改名成新分隔符。
    """
    stem = _display_name(Path(path), is_dir)
    if spec is None:
        return bool(prefix) and stem == prefix
    head = (prefix + sep) if prefix else ""
    if head and not stem.startswith(head):
        return False
    rest = stem[len(head):]
    return rest.isdigit() and len(rest) >= spec[1]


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
    spec = store.number_spec()

    items = []
    counter = 0
    for p, is_dir in targets:
        old_name = p.name
        if is_already_named(p, prefix, spec, is_dir, sep) and skip_named:
            items.append(PlanItem(p, old_name, "跳过（已符合规则）", True, is_dir))
            continue
        suffix = "" if is_dir else p.suffix
        new_name = make_new_name(prefix, counter, spec, suffix, sep)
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
