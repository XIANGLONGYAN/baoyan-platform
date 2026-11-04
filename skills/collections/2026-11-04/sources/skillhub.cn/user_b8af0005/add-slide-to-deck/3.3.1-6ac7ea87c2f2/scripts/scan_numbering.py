#!/usr/bin/env python3
# 法律科技实务工具 · 维护者陆凌燕律师（北京德恒·无锡）
# © 2024-2026 陆凌燕（北京德恒（无锡）律师事务所）. Licensed under MIT.
"""scan_numbering.py — PPTX 全篇编号普查（只读，不修改任何文件）

用法:
    python3 scan_numbering.py <解压后的pptx目录> [--top 4] [--json]
    python3 scan_numbering.py <解压后的pptx目录> --kicker-re '^\\d+\\.\\d+$' --scene-re '场景\\s*(\\d+)'

目的:
    动手改编号之前，先把这份 deck 的编号现状摸清 —— 有几套编号、各自序列是什么、
    哪里重复、哪里跳号、同一场景是否被拆成多个号。

    多轮迭代 / 合并过的 deck 里常并存两套编号（页序被改过，但页内编号没跟着重排），
    此时「顺延最大号」会顺延到错误的序列上，越加越乱。本脚本用于在改之前发现这类冲突。

设计要点（都是踩过的坑）:
    * 页序真相不在文件名里 —— 以 presentation.xml 的 <p:sldIdLst> 为准，文件名顺序 ≠ 页序
    * 顶部元素 y 坐标每份 deck 都不同 —— 不写死坐标，取「最靠上的匹配块」
    * 同一段视觉文字可能横跨多个 <a:t> —— 拼接整块所有 run 后再匹配，
      否则 ['2.', '20'] 这种拆分匹配不上，而它恰恰是替换时最容易写重的元凶
    * 版本号禁用浮点比较 —— float('2.10') < float('2.2') 为真，会报出假乱序，一律用 tuple
    * 【假阳性防线】同一编号连续出现在多页是**正常的**（一节多页），
      必须先折叠成「运行段」再判断；否则一份 92 页的 deck 会报出几十条假冲突，
      把真实病灶淹掉 —— 这正是本脚本第一版踩过的坑
"""

import argparse
import json
import os
import re
import sys

# 切形状块：必须用非贪婪的 <p:sp>...</p:sp> 逐块切，不能用 <p:sp>.*?关键词.*?</p:sp> 去搜关键词
SP_RE = re.compile(r'<p:sp>.*?</p:sp>', re.S)
T_RE = re.compile(r'<a:t>(.*?)</a:t>', re.S)
OFF_RE = re.compile(r'<a:off x="(-?\d+)" y="(-?\d+)"/>')
EXT_RE = re.compile(r'<a:ext cx="(\d+)" cy="(\d+)"/>')
SZ_RE = re.compile(r'sz="(\d+)"')
SHICAO_RE = re.compile(r'^实操\s*(\d+)$')


def read(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


def page_order(root):
    """位次 → slide 文件名的映射。以 sldIdLst 为准，文件名顺序不等于页序。"""
    pres = read(os.path.join(root, 'ppt', 'presentation.xml'))
    rels = read(os.path.join(root, 'ppt', '_rels', 'presentation.xml.rels'))

    rid2tgt = {}
    for tag in re.findall(r'<Relationship\b[^>]*/>', rels):
        rid = re.search(r'Id="(rId\d+)"', tag)
        tgt = re.search(r'Target="([^"]+)"', tag)
        if rid and tgt:
            rid2tgt[rid.group(1)] = tgt.group(1)

    out = []
    for i, (_sid, rid) in enumerate(
            re.findall(r'<p:sldId id="(\d+)" r:id="(rId\d+)"/>', pres), 1):
        tgt = rid2tgt.get(rid)
        if tgt:
            out.append((i, os.path.basename(tgt)))
    return out


def blocks(xml):
    """切出所有含文本的形状块，带回坐标与字号。"""
    out = []
    for b in SP_RE.findall(xml):
        off = OFF_RE.search(b)
        if not off:
            continue
        runs = T_RE.findall(b)
        text = ''.join(runs).strip()
        if not text:
            continue
        sz = SZ_RE.search(b)
        ext = EXT_RE.search(b)
        out.append({
            'x': int(off.group(1)),
            'y': int(off.group(2)),
            'text': text,
            'runs': [r for r in runs if r],
            'sz': int(sz.group(1)) if sz else None,
            'cy': int(ext.group(2)) if ext else None,
        })
    return out


def scan_page(xml, top_n, kicker_re, scene_re):
    bs = blocks(xml)
    bs.sort(key=lambda b: (b['y'], b['x']))

    # kicker：全页找匹配块，取其中的唯一一个。
    # ⚠️ 同页出现 ≥2 个匹配块 → 这一页多半是**目录 / 清单页**（逐条列出各小节号），
    #    不能取最靠上的那个当 kicker。实测目录页会被误认成「1.1 节」，
    #    进而报出「1.1 → 1.4 跳号」这种假冲突。
    cand = [b for b in bs if kicker_re.match(b['text'])]
    kicker = cand[0]['text'] if len(cand) == 1 else None
    multi = len(cand) > 1

    # 实操角标：同样要求唯一
    sc_cand = [b for b in bs if SHICAO_RE.match(b['text'])]
    shicao = sc_cand[0]['text'] if len(sc_cand) == 1 else None

    scenes = []
    for b in bs:
        for m in scene_re.finditer(b['text']):
            scenes.append(int(m.group(1)))

    # 标题：取「最上方的若干块」里非编号类、字号最大者（同号则取最长）
    title, best = '', (-1, -1)
    for b in bs[:top_n]:
        t = b['text']
        if kicker_re.match(t) or SHICAO_RE.match(t):
            continue
        score = (b['sz'] or 0, len(t))
        if score > best:
            best, title = score, t

    return {
        'kicker': kicker,
        'shicao': shicao,
        'scenes': scenes,
        'title': title,
        'multi_num_page': multi,
    }


def vkey(s):
    """章节号 → 可比较的 tuple。禁用 float: float('2.10') < float('2.2') 为真。"""
    return tuple(int(p) for p in s.split('.'))


def runs_of(kickers):
    """折叠「连续同值段」→ [(值, 起始位, 结束位), ...]

    同一编号连续出现在多页是正常的（一节多页），必须先折叠再判断，
    否则会报出大量假冲突。
    """
    runs = []
    for pos, k in kickers:
        if runs and runs[-1][0] == k:
            runs[-1][2] = pos
        else:
            runs.append([k, pos, pos])
    return [tuple(r) for r in runs]


def analyze(rows):
    problems = []
    kickers = [(r['pos'], r['kicker']) for r in rows if r['kicker']]
    runs = runs_of(kickers)

    # ① 同一编号出现在不相邻的多处 —— 「两套编号打架」的直接证据
    seen = {}
    for k, a, b in runs:
        if k in seen:
            problems.append((
                '同号分段',
                '%s 出现在 位%d–%d 与 位%d–%d（同一编号被拆到不相邻的位置）'
                % (k, seen[k][0], seen[k][1], a, b)))
        else:
            seen[k] = (a, b)

    # ② 折叠后的值序列：主号不得回退；同一主号内次号必须逐级 +1
    for (k1, _a1, b1), (k2, a2, _b2) in zip(runs, runs[1:]):
        v1, v2 = vkey(k1), vkey(k2)
        if v2[0] < v1[0]:
            problems.append(('编号回退', '位%d %s → 位%d %s（编号用了两轮）' % (b1, k1, a2, k2)))
        elif v2[0] == v1[0]:
            if v2[-1] <= v1[-1]:
                problems.append(('编号回退', '位%d %s → 位%d %s' % (b1, k1, a2, k2)))
            elif v2[-1] != v1[-1] + 1:
                problems.append(('跳号', '位%d %s → 位%d %s' % (b1, k1, a2, k2)))

    # ③ 同一场景占多个号
    scene2k = {}
    for r in rows:
        for n in r['scenes']:
            scene2k.setdefault(n, set()).add(r['kicker'])
    for n, ks in sorted(scene2k.items()):
        ks = {k for k in ks if k}
        if len(ks) > 1:
            problems.append(('同场景多号', '场景 %d → %s' % (n, sorted(ks, key=vkey))))

    # ④ 场景号是否 1..N 连续
    uniq = sorted({n for r in rows for n in r['scenes']})
    if uniq and uniq != list(range(1, len(uniq) + 1)):
        problems.append(('场景号不连续', '实际 %s' % uniq))

    # ⑤ 实操角标是否连续
    nums = [int(SHICAO_RE.match(r['shicao']).group(1))
            for r in rows if r['shicao'] and SHICAO_RE.match(r['shicao'])]
    if nums and nums != list(range(1, len(nums) + 1)):
        problems.append(('实操角标不连续', '%s' % nums))

    return problems, runs, kickers


def check_slidenum(root):
    n = 0
    for sub in ('slideMasters', 'slideLayouts'):
        d = os.path.join(root, 'ppt', sub)
        if not os.path.isdir(d):
            continue
        for f in sorted(os.listdir(d)):
            if f.endswith('.xml') and 'slidenum' in read(os.path.join(d, f)):
                n += 1
    return n


def main():
    ap = argparse.ArgumentParser(description='PPTX 全篇编号普查（只读）')
    ap.add_argument('unpacked_dir', help='解压后的 pptx 目录（含 ppt/presentation.xml）')
    ap.add_argument('--top', type=int, default=4, help='识别标题时取最上方的几个块（默认 4）')
    ap.add_argument('--kicker-re', default=r'^\d+\.\d+$',
                    help='kicker 正则，匹配「整块拼接后」的文本（默认 ^\\d+\\.\\d+$）')
    ap.add_argument('--scene-re', default=r'场景\s*(\d+)',
                    help='场景号正则，需含 1 个捕获组（默认 场景\\s*(\\d+)）')
    ap.add_argument('--json', action='store_true', help='输出 JSON')
    args = ap.parse_args()

    root = args.unpacked_dir
    if not os.path.isfile(os.path.join(root, 'ppt', 'presentation.xml')):
        sys.exit('✗ %s 里找不到 ppt/presentation.xml —— 请先 unzip 源 pptx' % root)

    kicker_re = re.compile(args.kicker_re)
    scene_re = re.compile(args.scene_re)

    rows = []
    for pos, fname in page_order(root):
        p = os.path.join(root, 'ppt', 'slides', fname)
        if not os.path.isfile(p):
            continue
        info = scan_page(read(p), args.top, kicker_re, scene_re)
        info.update(pos=pos, file=fname)
        rows.append(info)

    problems, runs, kickers = analyze(rows)
    slidenum = check_slidenum(root)
    no_kicker = [r['pos'] for r in rows if not r['kicker']]
    multi_pages = [r['pos'] for r in rows if r.get('multi_num_page')]

    if args.json:
        print(json.dumps({
            'total': len(rows),
            'rows': rows,
            'runs': runs,
            'problems': [{'type': t, 'detail': d} for t, d in problems],
            'slidenum_parts': slidenum,
        }, ensure_ascii=False, indent=2))
        return

    print('=' * 78)
    print(' 全篇编号普查 — %s' % root)
    print(' 总页数: %d   识别到 kicker 的页数: %d' % (len(rows), len(kickers)))
    print('=' * 78)

    print('\n【页序表】位次 | 文件 | kicker | 场景 | 标题')
    for r in rows:
        print('  %3d | %-14s | %-6s | %-5s | %s' % (
            r['pos'], r['file'], r['kicker'] or '-',
            ','.join(str(n) for n in r['scenes']) or '-', r['title'][:46]))

    print('\n【编号运行段】同一编号连续出现在多页视为一段（正常，一节多页）')
    for k, a, b in runs:
        span = '位%d' % a if a == b else '位%d–%d' % (a, b)
        print('  %-6s %s' % (k, span))

    print('\n【冲突检查】')
    if not problems:
        print('  ✓ 未发现冲突 —— 编号可安全顺延（新增页取「最大号 + 1」）')
    else:
        for t, d in problems:
            print('  ✗ [%s] %s' % (t, d))
        print('\n  → 存在冲突，说明编号需要「全篇重排」而不是尾部顺延。'
              '\n    先列目标编号表交用户确认，再动手。')

    print('\n【其他编号体系】')
    print('  页码域（slideMasters/slideLayouts 里的 slidenum）：%d 个部件 —— 自动生成，不要手工改'
          % slidenum)
    if multi_pages:
        print('  目录/清单页（同页出现多个编号，已排除、不作为 kicker）：%s'
              % ', '.join('位%d' % p for p in multi_pages))
    if no_kicker:
        print('  未识别到 kicker 的页（%d 页）：%s' % (
            len(no_kicker),
            ', '.join('位%d' % p for p in no_kicker[:24]) + (' …' if len(no_kicker) > 24 else '')))
        print('    → 其中多为封面/分节页（本就没有编号）。若某节中段整片缺失，'
              '可能是 kicker 格式不在正则内，先核对再判定「跳号」。')

    print('\n【下一步】')
    if problems:
        print('  1. 按「场景组」定义目标编号 —— 同一场景的上下篇必须共用一个号')
        print('  2. 目标编号表交用户确认，再改 XML')
    else:
        print('  1. 新增页取「最大号 + 1」，用 sldIdLst 移到目标位置')
    print('  3. 改动前后用同一个 LibreOffice profile 各渲一次，逐页对比')


if __name__ == '__main__':
    main()
