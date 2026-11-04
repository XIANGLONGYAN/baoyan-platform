#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 法律科技实务工具 · 维护者陆凌燕律师（北京德恒·无锡）
# © 2024-2026 陆凌燕（北京德恒（无锡）律师事务所）. Licensed under MIT.
"""probe_style.py — 参照页样式探针（只读，不修改任何文件）

目的:
    往既有 PPT 加页之前，必须先从「与目标页同构的现成页」上把样式量出来 ——
    配色、字体、字号、页头几何、文本可用宽度。凭记忆或沿用上一份 deck 的数值，
    新页一定与原文格格不入；而换一份 PPT 这些值全部要重新量。

为什么必须脚本化:
    「量参照页」是纯粹的机械提取，规则固定；手工做要临场写几十行 Python，
    每次任务写法还不一样，且容易漏（比如只看字号不看框宽，写文案时才折行）。
    本脚本把这件事收成一条命令。

用法:
    python3 probe_style.py <解压目录>                    # 全篇概览：色板/字体/字号频次
    python3 probe_style.py <解压目录> --page 12          # 位次 12 的形状详表（按 y 排序）
    python3 probe_style.py <解压目录> --page 12 --page 13 --json

设计要点（都是踩过的坑）:
    * 页头元素不在固定 y 上 —— 只输出「按 y 排序的前 N 块」，由使用者判断哪块是 kicker。
      脚本不自作主张命名，也不硬编码坐标（换一份 deck 坐标即失效）
    * 坐标一律 EMU → inch（÷914400），与 PowerPoint 里看到的一致
    * 文本可用宽度 = 框宽 − 左右内边距（默认各 0.1"）。
      12pt 中文每行字数 ≈ 可用宽度(inch) ÷ 0.1667 —— 写文案前先算，别等渲染才发现折行
    * 色板 / 字体 / 字号只报频次，不替使用者挑「主色」—— 频次最高的未必是主色
    * 多 run 块会把每个 run 单独列出 —— 这是「整块替换会写重」的现场证据，
      改编号前必须看清 run 边界
"""

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scan_numbering import EXT_RE, OFF_RE, SZ_RE, SP_RE, T_RE, page_order, read  # noqa: E402

EMU = 914400.0
PIC_RE = re.compile(r'<p:pic>.*?</p:pic>', re.S)
OFF_ABS_RE = re.compile(r'<a:off x="(-?\d+)" y="(-?\d+)"/>')
EXT_ABS_RE = re.compile(r'<a:ext cx="(\d+)" cy="(\d+)"/>')
GEOM_RE = re.compile(r'<a:prstGeom prst="([^"]+)"')
CLR_RE = re.compile(r'<a:srgbClr val="([0-9A-Fa-f]{6})"')
TYPEFACE_RE = re.compile(r'typeface="([^"]+)"')
BLIP_RE = re.compile(r'r:embed="(rId\d+)"')
RUN_RE = re.compile(r'<a:r>(.*?)</a:r>', re.S)
T_ONE_RE = re.compile(r'<a:t>(.*?)</a:t>', re.S)


def inch(emu):
    return round(int(emu) / EMU, 3)


def runs_of_block(block):
    out = []
    for m in RUN_RE.finditer(block):
        inner = m.group(1)
        t = T_ONE_RE.search(inner)
        sz = SZ_RE.search(inner)
        clr = CLR_RE.search(inner)
        b = '<a:b/>' in inner or 'b="1"' in inner
        out.append({
            'text': t.group(1) if t else '',
            'sz': int(sz.group(1)) / 100 if sz else None,
            'bold': b,
            'color': clr.group(1) if clr else None,
        })
    return out


def shape_rows(xml):
    """切出所有带坐标的形状（文本框 + 图片），按 y 排序。"""
    rows = []
    for m in SP_RE.finditer(xml):
        block = m.group(0)
        off, ext = OFF_RE.search(block), EXT_RE.search(block)
        if not off:
            continue
        geom = GEOM_RE.search(block)
        fill = CLR_RE.search(block)
        runs = runs_of_block(block)
        text = ''.join(r['text'] for r in runs).strip()
        rows.append({
            'kind': 'sp',
            'x': inch(off.group(1)), 'y': inch(off.group(2)),
            'w': inch(ext.group(1)) if ext else None,
            'h': inch(ext.group(2)) if ext else None,
            'geom': geom.group(1) if geom else None,
            'fill': fill.group(1) if fill else None,
            'runs': runs,
            'text': text,
        })
    for m in PIC_RE.finditer(xml):
        block = m.group(0)
        off = OFF_ABS_RE.search(block)
        ext = EXT_ABS_RE.search(block)
        if not off:
            continue
        blip = BLIP_RE.search(block)
        rows.append({
            'kind': 'pic',
            'x': inch(off.group(1)), 'y': inch(off.group(2)),
            'w': inch(ext.group(1)) if ext else None,
            'h': inch(ext.group(2)) if ext else None,
            'geom': None, 'fill': None, 'runs': [],
            'text': '<图片 %s>' % (blip.group(1) if blip else '?'),
        })
    rows.sort(key=lambda r: (r['y'], r['x']))
    return rows


def counts(root):
    """全篇色板 / 字体 / 字号频次。"""
    colors, fonts, sizes = {}, {}, {}
    for _pos, fname in page_order(root):
        p = os.path.join(root, 'ppt', 'slides', fname)
        if not os.path.isfile(p):
            continue
        xml = read(p)
        for c in CLR_RE.findall(xml):
            colors[c] = colors.get(c, 0) + 1
        for f in TYPEFACE_RE.findall(xml):
            fonts[f] = fonts.get(f, 0) + 1
        for s in SZ_RE.findall(xml):
            pt = int(s) / 100
            sizes[pt] = sizes.get(pt, 0) + 1
    top = lambda d, n: sorted(d.items(), key=lambda kv: -kv[1])[:n]  # noqa: E731
    return {
        'colors': top(colors, 12),
        'fonts': top(fonts, 8),
        'sizes': top(sizes, 12),
    }


def main():
    ap = argparse.ArgumentParser(description='PPTX 参照页样式探针（只读）')
    ap.add_argument('unpacked_dir')
    ap.add_argument('--page', type=int, action='append', default=[],
                    help='要展开的页位次（可多次；不给则只出全篇概览）')
    ap.add_argument('--head', type=int, default=5, help='每页列出最靠上的几个块作为页头候选')
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args()

    root = args.unpacked_dir
    if not os.path.isfile(os.path.join(root, 'ppt', 'presentation.xml')):
        sys.exit('✗ %s 里找不到 ppt/presentation.xml —— 请先 unzip 源 pptx' % root)

    order = page_order(root)
    stats = counts(root)
    pages = {}
    for pos in args.page:
        if not 1 <= pos <= len(order):
            sys.exit('✗ 位次 %d 超出范围（1–%d）' % (pos, len(order)))
        pages[pos] = shape_rows(read(os.path.join(root, 'ppt', 'slides', order[pos - 1][1])))

    if args.json:
        print(json.dumps({
            'total_pages': len(order),
            'counts': stats,
            'pages': {str(k): v for k, v in pages.items()},
        }, ensure_ascii=False, indent=2))
        return

    print('=' * 78)
    print(' 样式探针 — %s（共 %d 页）' % (root, len(order)))
    print('=' * 78)
    print('\n【色板频次】srgbClr 出现次数（不替你挑主色，自己看语境）')
    for c, n in stats['colors']:
        print('  #%-8s %d 次' % (c, n))
    print('\n【字体频次】typeface')
    for f, n in stats['fonts']:
        print('  %-28s %d 次' % (f, n))
    print('\n【字号频次】pt')
    for s, n in stats['sizes']:
        print('  %-6s pt  %d 次' % (s, n))

    for pos, rows in pages.items():
        print('\n' + '-' * 78)
        print(' 位次 %d · %s   （共 %d 个形状，按 y 排序）'
              % (pos, order[pos - 1][1], len(rows)))
        print('-' * 78)
        for i, r in enumerate(rows):
            avail = round(r['w'] - 0.2, 3) if r['w'] else None
            head = '  %2d %-3s y=%-6s x=%-6s %sx%s' % (
                i, r['kind'], r['y'], r['x'], r['w'], r['h'])
            if r['geom']:
                head += ' %s' % r['geom']
            print(head)
            if r['kind'] == 'pic':
                print('      %s' % r['text'])
                continue
            for j, run in enumerate(r['runs']):
                print('      run%d sz=%s b=%s #%s %r' % (
                    j, run['sz'], int(run['bold']), run['color'] or '-', run['text']))
            if avail and r['text']:
                print('      可用文本宽 %.3f" → 12pt 中文约 %d 字/行（可容字数 ≈ 宽 ÷ 0.1667）'
                      % (avail, int(avail / 0.1667)))
        print('  ↑ 页头候选 = 最靠上的 %d 块；kicker 与标题不在固定 y 上，自己看文本判断'
              % args.head)
        print('  ↑ 一个块出现多个 run = 改文字时必须「只写第一个 run、其余置空」，否则写重')


if __name__ == '__main__':
    main()
