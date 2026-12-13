# -*- coding: utf-8 -*-
"""音视频去重的「配对规则」——只放判断逻辑，改规则只改这里。

去重流程在 ``ui/tab_duration.py`` 的 ``_apply_auto_dedup``：

1. MCAP 多通道：同一个 mcap 文件的多路视频 → 按文件去重
2. 散装多视角视频：上级目录相同 + 时长相近 → 按视角去重
3. 同名视频 + 音频：靠本文件里的 ``av_pair_key`` 配对

第 3 条是专门为「视频被加密、读不出真实时长，靠同名的独立音频补时长」这个场景加的。
一旦遇到新的文件命名方式，改 ``av_pair_key`` 即可，去重主流程不用动。
"""

import os


def av_pair_key(path):
    """返回用于「视频 + 音频同源」配对的分组键；返回 None 表示不参与配对。

    当前规则（v1.5.6）
    ------------------
    同一目录 + 去掉扩展名后的主干完全相同::

        D:\\采集\\rec_001.mp4   ->  (d:\\采集, rec_001)
        D:\\采集\\rec_001.wav   ->  (d:\\采集, rec_001)   ← 同键，会被合并

        D:\\采集\\rec_001.mp4
        D:\\采集\\rec_002.wav   ->  (d:\\采集, rec_002)   ← 不同键，不合并

    为什么要求「同目录 + 主干相同」
        视频和音频是同一台设备同一次录制导出的两个文件，命名通常只差扩展名；
        不同目录/不同名字的更可能是两段独立素材，合并会少算时长。

    以后要放宽时怎么改（只改这个函数）
    ----------------------------------
    1. 音频带后缀，如 ``rec_001.mp4`` + ``rec_001_audio.wav``::

           stem = re.sub(r"[_-](audio|video|mic|sound)$", "", stem)

    2. 音频在子目录，如 ``rec_001\\rec_001.mp4`` + ``rec_001\\audio.wav``::

           把 d 换成父目录的父目录（祖父目录），或改成「向上找两级」

    3. 只要求前缀一致，如 ``cam_001.mp4`` + ``cam_001_20261208.wav``::

           键里用 stem[:7]（视实际命名定长度）

    改完跑一遍 ``python -m unittest discover -s tests`` 里的去重用例，
    或者直接看界面：拖一组样例进去，状态栏会写「N 组同名音视频计一次」。
    """
    p = os.path.abspath(path)
    parent = os.path.normcase(os.path.dirname(p))
    stem = os.path.normcase(os.path.splitext(os.path.basename(p))[0])
    return (parent, stem)
