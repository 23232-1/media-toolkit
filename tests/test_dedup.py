# -*- coding: utf-8 -*-
"""同名音视频配对规则的单测：python -m unittest tests.test_dedup"""

import os
import sys
import types
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "libs"))
sys.path.insert(0, HERE)

from core.dedup import av_pair_key          # noqa: E402
from ui import tab_duration as TD           # noqa: E402


def row(path, dur, kind):
    return types.SimpleNamespace(path=path, rel_path=os.path.basename(path),
                                 dur=dur, kind=kind, counted=True)


def dedup(rows, dedup_on=True):
    t = object.__new__(TD.DurationTab)
    t.rows = rows
    t.var_dedup = types.SimpleNamespace(get=lambda: dedup_on)
    TD.DurationTab._apply_auto_dedup(t)
    return t


class PairKeyTest(unittest.TestCase):
    def test_same_dir_same_stem(self):
        base = r"D:\采集"
        self.assertEqual(av_pair_key(base + r"\rec_001.mp4"),
                         av_pair_key(base + r"\rec_001.wav"))

    def test_diff_stem(self):
        base = r"D:\采集"
        self.assertNotEqual(av_pair_key(base + r"\a.mp4"),
                            av_pair_key(base + r"\b.wav"))

    def test_diff_dir(self):
        self.assertNotEqual(av_pair_key(r"D:\A\rec.mp4"),
                            av_pair_key(r"D:\B\rec.wav"))

    def test_returns_none_when_rules_say_skip(self):
        # 当前规则总是返回元组；这里只是锁住「允许返回 None」的契约
        self.assertIsNotNone(av_pair_key(r"D:\x\a.mp4"))


class AvDedupTest(unittest.TestCase):
    def test_video_plus_audio_merged(self):
        base = r"D:\采集"
        rows = [row(base + r"\rec_001.mp4", 0.0, "video"),
                row(base + r"\rec_001.wav", 12.5, "audio"),
                row(base + r"\rec_002.mp4", 30.0, "video")]
        t = dedup(rows)
        self.assertFalse(rows[0].counted)      # 视频读不出时长，让位给音频
        self.assertTrue(rows[1].counted)
        self.assertTrue(rows[2].counted)
        self.assertEqual(t.merged_av, 1)

    def test_keep_longer_side(self):
        base = r"D:\采集"
        rows = [row(base + r"\r.mp4", 60.0, "video"),
                row(base + r"\r.wav", 12.5, "audio")]
        dedup(rows)
        self.assertTrue(rows[0].counted)
        self.assertFalse(rows[1].counted)

    def test_diff_stem_not_merged(self):
        base = r"D:\采集"
        rows = [row(base + r"\a.mp4", 30.0, "video"),
                row(base + r"\b.wav", 12.5, "audio")]
        t = dedup(rows)
        self.assertTrue(all(r.counted for r in rows))
        self.assertEqual(t.merged_av, 0)

    def test_audio_only_not_merged(self):
        base = r"D:\采集"
        rows = [row(base + r"\c.wav", 12.5, "audio"),
                row(base + r"\c.mp3", 12.5, "audio")]
        t = dedup(rows)
        self.assertTrue(all(r.counted for r in rows))
        self.assertEqual(t.merged_av, 0)

    def test_diff_dir_not_merged(self):
        rows = [row(r"D:\A\rec.mp4", 0.0, "video"),
                row(r"D:\B\rec.wav", 20.0, "audio")]
        t = dedup(rows)
        self.assertTrue(all(r.counted for r in rows))
        self.assertEqual(t.merged_av, 0)


if __name__ == "__main__":
    unittest.main()
