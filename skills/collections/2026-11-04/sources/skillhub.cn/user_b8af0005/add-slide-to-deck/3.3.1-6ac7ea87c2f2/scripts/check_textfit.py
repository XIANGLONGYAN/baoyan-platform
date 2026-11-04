#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 法律科技实务工具 · 维护者陆凌燕律师（北京德恒·无锡）
# © 2024-2026 陆凌燕（北京德恒（无锡）律师事务所）. Licensed under MIT.
"""
check_textfit.py — 文字是否装得下（只读，不改文件）

为什么要它
    稿子看着"没毛病"，但某条文字其实比它的文本框还宽，于是折行；
    折下来的字又压住下一条（独立文本框不会自己让位）。
    这类缺陷**几何检查抓不到** —— 坐标全是对齐的，问题出在文字宽度上。
    `check_alignment.py` 管"位置对不对"，本脚本管"**装不装得下**"。

判据（10pt 全角 = 0.1389″；数字与拉丁字母按 0.55 em 计）
    ① 残行：估算行数 ≥ 2 且末行只剩 ≤ 3 个字（孤字/孤行），一定难看
    ② 压字：同一列里，上一个形状的估算底边压到了下一个的顶边
       （文本框不会自己让位，折下来的字直接盖住下一条）
    ③ 余量不足（需 `--margin 0.04` 才查）：单行文字离装不下只剩一点点，
       换个字体或渲染器就会折 —— 这类最爱在别人机器上翻车

估算口径与已知误差
    CJK 与全角标点严格 1 em/字；数字、拉丁字母按 0.55 em。
    ⚠ ASCII 双引号 `"` 在中文语境下**按全角计**：实测某条 15 汉字 + 2 个 ASCII 引号
    在 2.2694″ 框里于第 16 字断行，只有按全角才解释得通。
    行高优先取段落 `<a:lnSpc><a:spcPts>`（该页统一 18pt = 0.25″），
    取不到时按 1.25 × 字号兜底。
    本脚本给的是**候选清单**，不是判决 —— 正文段落本来就该折行，
    报告里只列上面三类异常，正常折行不报。

用法
    python3 check_textfit.py <解压目录>
    python3 check_textfit.py <解压目录> --page 5 --text
    python3 check_textfit.py <解压目录> --margin 0.04     # 放宽余量阈值

退出码：0 未发现；1 发现（只读，不修改任何文件）。
"""
import argparse
import math
import os
import re
import sys

EMU = 914400
SP_RE = re.compile(r'<p:(sp|pic)\b[^>]*>.*?</p:\1>', re.S)
GRP_RE = re.compile(r'<p:grpSp\b[^>]*>.*?</p:grpSp>', re.S)
XFRM_RE = re.compile(r'<a:off x="(-?\d+)" y="(-?\d+)"/>\s*<a:ext cx="(\d+)" cy="(\d+)"/>')
GRPXFRM_RE = re.compile(
    r'<a:off x="(-?\d+)" y="(-?\d+)"/>\s*<a:ext cx="(\d+)" cy="(\d+)"/>\s*'
    r'<a:chOff x="(-?\d+)" y="(-?\d+)"/>\s*<a:chExt cx="(\d+)" cy="(\d+)"/>')
CJK = re.compile(r'[\u2E80-\u9FFF\uF900-\uFAFF\uFF00-\uFFEF\u3000-\u303F]')


def _em(text):
    """估算文字宽度，单位 em。"""
    n = 0.0
    for ch in text:
        if CJK.match(ch):
            n += 1.0
        elif ch in '"\'':
            n += 1.0            # 中文语境下的引号按全角（见模块说明）
        else:
            n += 0.55
    return n


def _collect(text, conv):
    out = []
    for m in SP_RE.finditer(text):
        b = m.group(0)
        xm = XFRM_RE.search(b)
        if not xm:
            continue
        x, y, cx, cy = (int(v) for v in xm.groups())
        if conv:
            x, y, cx, cy = conv(x, y, cx, cy)
        t = ''.join(re.findall(r'<a:t[^>]*>(.*?)</a:t>', b, re.S)).strip()
        if not t:
            continue
        szs = [int(v) for v in re.findall(r'sz="(\d+)"', b)]
        ln = re.search(r'<a:lnSpc><a:spcPts val="(\d+)"/>', b)
        nm = re.search(r'<p:cNvPr id="(\d+)"[^>]*name="([^"]*)"', b)
        out.append(dict(id=nm.group(1) if nm else '-', name=nm.group(2) if nm else '-',
                        text=t.replace('&quot;', '"').replace('&amp;', '&'),
                        x=x, y=y, cx=cx, cy=cy,
                        sz=max(szs) if szs else 1800,
                        lnspc=int(ln.group(1)) if ln else None))
    return out


def parse_page(raw):
    shapes, spans = [], []
    for m in GRP_RE.finditer(raw):
        gm = GRPXFRM_RE.search(m.group(0))
        if not gm:
            continue
        gx, gy, gcx, gcy, chx, chy, chcx, chcy = (int(v) for v in gm.groups())
        spans.append((m.start(), m.end()))
        xfrm = (gx, gy, gcx, gcy, chx, chy, chcx, chcy)

        def conv(x, y, cx, cy, _f=xfrm):
            gx, gy, gcx, gcy, chx, chy, chcx, chcy = _f
            return (round(gx + (x - chx) * gcx / chcx), round(gy + (y - chy) * gcy / chcy),
                    round(cx * gcx / chcx), round(cy * gcy / chcy))

        inner = re.sub(r'<p:grpSpPr>.*?</p:grpSpPr>', '', m.group(0), flags=re.S)
        shapes += _collect(inner, conv)
    masked = raw
    for s, e in reversed(spans):
        masked = masked[:s] + masked[e:]
    shapes += _collect(masked, None)
    return shapes


def analyse(shapes, margin):
    """给每个文字形状补上估算值，返回 (残行, 溢出, 压字) 三类发现。"""
    rows = []
    for s in shapes:
        em = _em(s['text'])
        pt = s['sz'] / 100.0
        need = em * pt / 72.0                       # 所需宽度（英寸）
        box = s['cx'] / EMU
        lines = max(1, math.ceil(need / box - 1e-9))
        # 末行字数
        per = max(1, int(box / (pt / 72.0)))
        tail = len(s['text']) - per * (lines - 1)
        lh = (s['lnspc'] / 100.0 / 72.0) if s['lnspc'] else (pt * 1.25 / 72.0)
        rows.append(dict(s, need=need, box=box, lines=lines, tail=tail,
                         lh=lh, est_h=lines * lh))

    residual, tight = [], []
    for r in rows:
        # ① 残行：折了行、但末行只剩 ≤3 个字（孤字/孤行）
        if r['lines'] >= 2 and r['tail'] <= 3:
            residual.append(r)
        # ④ 余量不足（仅在给了 --margin 时查）：单行文字离"装不下"只剩一点点，
        #    换个字体/换个渲染器就会折 —— 这类最容易在别人机器上翻车。
        if margin > 0 and r['lines'] == 1 and r['need'] > r['box'] * (1 - margin):
            tight.append(r)

    # ② 压住下一条：独立文本框不会自己让位，上一行折下来的字会盖住下一条
    overlap = []
    for a in rows:
        if a['lines'] < 2:
            continue
        abottom = a['y'] + a['est_h'] * EMU
        for b in rows:
            if b is a or b['y'] <= a['y']:
                continue
            if abs(b['x'] - a['x']) > int(0.20 * EMU):
                continue
            gap = b['y'] - a['y']
            if abottom > b['y'] and gap <= a['est_h'] * EMU * 1.6:
                overlap.append((a, b))
    return residual, tight, overlap


def main():
    ap = argparse.ArgumentParser(description='PPTX 文字装得下吗（只读）')
    ap.add_argument('dir')
    ap.add_argument('--page', type=int, default=None)
    ap.add_argument('--margin', type=float, default=0.0, help='框宽余量，英寸（默认 0）')
    ap.add_argument('--text', action='store_true', help='报告中带文字')
    args = ap.parse_args()

    sl = os.path.join(args.dir, 'ppt', 'slides')
    if not os.path.isdir(sl):
        raise SystemExit('✗ 找不到 %s' % sl)
    files = sorted((f for f in os.listdir(sl) if re.fullmatch(r'slide\d+\.xml', f)),
                   key=lambda f: int(re.findall(r'\d+', f)[0]))
    n_page = n_find = 0
    print('=' * 78)
    print(' 文字装得下吗（只读）— 报两类：残行（孤字）/ 压住下一条；给 --margin 再加报「余量不足」')
    print('=' * 78)

    for f in files:
        pos = int(re.findall(r'\d+', f)[0])
        if args.page and pos != args.page:
            continue
        shapes = parse_page(open(os.path.join(sl, f), encoding='utf-8').read())
        residual, tight, overlap = analyse(shapes, args.margin)
        if not (residual or tight or overlap):
            continue
        n_page += 1
        print('\n位次 %d' % pos)
        for r in residual:
            n_find += 1
            print('  ▸ 残行（末行只剩 %d 字）  框 %.3f" / 需 %.3f" → %d 行'
                  % (r['tail'], r['box'], r['need'], r['lines']))
            if args.text:
                print('        %s' % r['text'][:40])
        for r in tight:
            n_find += 1
            print('  ▸ 余量不足  框 %.3f" / 需 %.3f"（只剩 %.0f%%）'
                  % (r['box'], r['need'], 100 * (r['box'] - r['need']) / r['need']))
            if args.text:
                print('        %s' % r['text'][:40])
        for a, b in overlap:
            n_find += 1
            print('  ▸ 压住下一条  本条约占 %.3f"，与下一条只隔 %.3f"'
                  % (a['est_h'], (b['y'] - a['y']) / EMU))
            if args.text:
                print('        %s' % a['text'][:34])
                print('        ↳ %s' % b['text'][:34])

    print('\n' + '-' * 78)
    if n_find:
        print(' 小结：%d 页 / %d 处 —— 放不下时的正解见 SKILL.md「模块对齐速查」'
              % (n_page, n_find))
    else:
        print(' 小结：未发现放不下的文字')
    return 1 if n_find else 0


if __name__ == '__main__':
    sys.exit(main())
