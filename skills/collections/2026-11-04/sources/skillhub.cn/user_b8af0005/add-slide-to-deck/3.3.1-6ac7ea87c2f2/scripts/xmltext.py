#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 法律科技实务工具 · 维护者陆凌燕律师（北京德恒·无锡）
# © 2024-2026 陆凌燕（北京德恒（无锡）律师事务所）. Licensed under MIT.
"""xmltext.py — PPTX slide XML 的「块定位 + 安全改字」原语（共用模块，不直接运行）

目的:
    「按块定位文本」与「改写块内文本」是 clone_slide.py / renumber.py 共用的核心动作，
    也是踩坑最集中的地方。两份各写一遍必然漂移，故抽成本模块统一固化。

本模块固化的三条铁律:
    ① 切块必须用 <p:sp>.*?</p:sp> **逐块切**，绝不用 <p:sp>.*?关键词.*?</p:sp> 跨块搜 ——
       关键词若落在下一块，`.*?` 会一路吞过本块的 </p:sp>，连带删掉中间其他形状，
       **且不报任何错**（实测踩过）
    ② 改写文本时先试「单 run 内命中」——命中就只改那个 run，样式零副作用；
       跨 run 才退化为「合并式」：整块新文本写进第一个 run，其余 <a:t> 置空。
       直接整块替换会写出 `2.172.17` 这种重复（原本是 ['2.', '20'] 拆成两个 run）
    ③ 切片替换一律**从后往前**做，否则前面的偏移会让后面的切片错位

调用方注意:
    * 每次改写后偏移全部失效 —— 改一块就重新 blocks() 一次，不要缓存
    * 命中块数能用 assert 断言就断言（关键词必须选独有串）
"""

import re

SP_RE = re.compile(r'<p:sp>.*?</p:sp>', re.S)
A_T_RE = re.compile(r'<a:t(?:\s[^>]*)?>(.*?)</a:t>', re.S)


def blocks(xml):
    """切出所有含文本的形状块。

    返回 [{start, end, text, spans, runs}]：
        text  = 块内所有 <a:t> 拼接后的文本（**必须先拼接再匹配**，见铁律②）
        spans = 块内每个 <a:t> 内容的绝对偏移 (a, b)
        runs  = 每个 run 的原始文本
    """
    out = []
    for m in SP_RE.finditer(xml):
        spans, runs = [], []
        for t in A_T_RE.finditer(m.group(0)):
            spans.append((m.start() + t.start(1), m.start() + t.end(1)))
            runs.append(t.group(1))
        out.append({
            'start': m.start(),
            'end': m.end(),
            'text': ''.join(runs),
            'spans': spans,
            'runs': runs,
        })
    return out


def set_texts(xml, blk, texts):
    """把块内各 <a:t> 的内容替换为 texts（等长），从后往前切片，偏移不失效。"""
    assert len(texts) == len(blk['spans']), 'texts 数必须与 run 数一致'
    out = xml
    for (a, b), t in sorted(zip(blk['spans'], texts), key=lambda x: -x[0][0]):
        out = out[:a] + t + out[b:]
    return out


def merge_to_first(xml, blk, new_text):
    """合并式改写：整块文本写进第一个 run，其余 run 的 <a:t> 置空（rPr 保留）。"""
    texts = [''] * len(blk['spans'])
    if texts:
        texts[0] = new_text
    return set_texts(xml, blk, texts)


def replace_in_block(xml, blk, old, new):
    """块内把 old 换成 new。返回 (新xml, 说明) 或 (None, None) 表示未命中。

    单 run 内命中 → 精确替换；跨 run → 合并式（说明里带 ⚠）。
    """
    if old not in blk['text']:
        return None, None
    for i, t in enumerate(blk['runs']):
        if old in t:
            texts = list(blk['runs'])
            texts[i] = t.replace(old, new)
            return set_texts(xml, blk, texts), 'run%d 精确替换' % i
    n = len(blk['spans'])
    note = ('⚠ 跨 %d 个 run → 合并式替换（其余 run 置空，块内混合样式会统一）' % n) \
        if n > 1 else '单 run 替换'
    return merge_to_first(xml, blk, blk['text'].replace(old, new)), note


def replace_regex_in_block(xml, blk, pattern, repl):
    """块内按正则替换（如把「场景 15」改成「场景 7」）。语义同 replace_in_block。"""
    new_text, cnt = pattern.subn(repl, blk['text'])
    if cnt == 0:
        return None, None
    if len(blk['spans']) == 1:
        return set_texts(xml, blk, [new_text]), '单 run 正则替换 %d 处' % cnt
    for i, t in enumerate(blk['runs']):
        if pattern.search(t):
            texts = list(blk['runs'])
            texts[i] = pattern.sub(repl, t)
            return set_texts(xml, blk, texts), 'run%d 正则替换' % i
    return (merge_to_first(xml, blk, new_text),
            '⚠ 跨 %d 个 run → 合并式替换（块内混合样式会统一）' % len(blk['spans']))


def apply_pairs(xml, blk, pairs):
    """对同一块依次应用多组 (old, new)。

    全部能在单个 run 内命中 → 零副作用；只要有一组跨 run → 整块退化为合并式。
    同一块被多条 --replace 命中时用它，避免对失效偏移重复切片。
    """
    texts = list(blk['runs'])
    for old, new in pairs:
        for i, t in enumerate(texts):
            if old in t:
                texts[i] = t.replace(old, new)
                break
        else:
            whole = blk['text']
            for o, n in pairs:
                whole = whole.replace(o, n)
            return (merge_to_first(xml, blk, whole),
                    '⚠ %d 组替换中有跨 run 项 → 合并式（其余 run 置空）' % len(pairs))
    return set_texts(xml, blk, texts), '精确替换 %d 处' % len(pairs)
