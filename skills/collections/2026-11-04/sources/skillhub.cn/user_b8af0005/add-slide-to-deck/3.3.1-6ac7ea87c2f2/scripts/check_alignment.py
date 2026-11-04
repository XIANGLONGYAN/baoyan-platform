#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 法律科技实务工具 · 维护者陆凌燕律师（北京德恒·无锡）
# © 2024-2026 陆凌燕（北京德恒（无锡）律师事务所）. Licensed under MIT.
"""
check_alignment.py — 模块对齐体检（只读，不改文件）

为什么要它
    一页里重复出现的卡片、条目组，肉眼觉得"没对齐"，却说不清差多少。
    坐标其实都写在 XML 里（1 英寸 = 914400 EMU），可以把差值量化出来，
    再决定动不动 —— 而不是凭感觉去拖。

两类检查
    A. 同类元素间距 / 尺寸一致性
       同行等高（或同列等宽）的元素之间出现 0.010"–0.150" 的微差，
       几乎都是手工拖拽留下的。过大的差值视为有意错落，不报。
    B. 同规格模块组内部结构一致性  ← 对付卡片最关键的一招
       先找出「尺寸相同 + 等距排列」的容器（如三张并排卡片），
       再逐个比对各容器内元素的「相对容器左上角的偏移」。
       卡片之间整体平移、某个子元素漏调、少一条/多一条，都会在这里现形。
       报告里同时印出每个元素的文字，方便一眼判断
       "这条说明换行了，所以下面整体下移"属于内容驱动，不是版式错位。

实现要点（踩过的坑）
    1. 组合形状 <p:grpSp> 内的子形状用的是**局部坐标系**，必须按 grpSpPr 的
       (off, ext, chOff, chExt) 线性换算成绝对坐标。否则会把子形状当成独立模块，
       算出"宽 0.014 英寸的文本框"这种荒谬值。
    2. 极端缩放是常见的：chExt 只有几微英寸、ext 却是几英寸，缩放比可达 476 倍。
       因此把绝对坐标反算回局部坐标时，1 个局部单位 ≈ 0.0005" 的量化误差属正常，
       不必为对齐不到 0.001" 而反复调。
    3. 比较时要把「包住容器的形状」和「组包装节点」排除，否则容器会把自己算成子元素。
    4. 判据要滤掉「标题→子项」这类结构性间距（间距最大值/最小值 > 1.3 视为有意设计）。
    5. 同一行上若元素中心在另一轴上并不对齐（如三列各自的圆点），不算"等距模块组"，
       否则会把条目圆点误判成模块。

用法
    python3 check_alignment.py <解压目录>
    python3 check_alignment.py <解压目录> --page 5
    python3 check_alignment.py <解压目录> --text            # 报告里附带元素文字
    python3 check_alignment.py <解压目录> --tol 0.006       # 更严的阈值

退出码：0 未发现可疑微差；1 发现（只读，不修改任何文件）。
"""
import argparse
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


def inch(v):
    return v / EMU


def _collect(text, conv):
    """把一个 XML 片段里的 sp/pic 收成形状字典；conv 非空时做坐标换算。"""
    out = []
    for m in SP_RE.finditer(text):
        b = m.group(0)
        xm = XFRM_RE.search(b)
        if not xm:
            continue
        x, y, cx, cy = (int(v) for v in xm.groups())
        if conv:
            x, y, cx, cy = conv(x, y, cx, cy)
        nm = re.search(r'<p:cNvPr id="(\d+)"[^>]*name="([^"]*)"', b)
        t = ''.join(re.findall(r'<a:t[^>]*>(.*?)</a:t>', b, re.S)).strip()
        kind = 'pic' if m.group(1) == 'pic' else ('txt' if t else 'shp')
        out.append(dict(kind=kind, id=nm.group(1) if nm else '-',
                        name=nm.group(2) if nm else '-', text=t,
                        x=x, y=y, cx=cx, cy=cy))
    return out


def parse_page(raw):
    """拉平一页里的全部形状，统一换成绝对坐标。"""
    shapes, spans = [], []
    for m in GRP_RE.finditer(raw):
        gm = GRPXFRM_RE.search(m.group(0))
        if not gm:
            continue
        gx, gy, gcx, gcy, chx, chy, chcx, chcy = (int(v) for v in gm.groups())
        spans.append((m.start(), m.end()))
        shapes.append(dict(kind='grp', id='-', name='[组合]', text='',
                           x=gx, y=gy, cx=gcx, cy=gcy))

        def conv(x, y, cx, cy, _g=(gx, gy, gcx, gcy, chx, chy, chcx, chcy)):
            gx, gy, gcx, gcy, chx, chy, chcx, chcy = _g
            return (round(gx + (x - chx) * gcx / chcx), round(gy + (y - chy) * gcy / chcy),
                    round(cx * gcx / chcx), round(cy * gcy / chcy))

        inner = re.sub(r'<p:grpSpPr>.*?</p:grpSpPr>', '', m.group(0), flags=re.S)
        shapes += _collect(inner, conv)
    masked = raw
    for s, e in reversed(spans):            # 删掉组合整块，避免子形状被重复计入
        masked = masked[:s] + masked[e:]
    shapes += _collect(masked, None)
    return shapes


# ---------------------------------------------------------------- 检查 A

def _cluster(items, key, tol):
    order = sorted(range(len(items)), key=lambda i: items[i][key])
    out = []
    for i in order:
        if out and items[i][key] - items[out[-1][-1]][key] <= tol:
            out[-1].append(i)
        else:
            out.append([i])
    return out


def check_peers(shapes, tol, maxdev):
    peers = [s for s in shapes if s['kind'] != 'grp']
    found = []

    def same_row(g):
        if len(g) < 3:
            return
        if not all(abs(s['cy'] - g[0]['cy']) <= int(0.02 * EMU) for s in g):
            return
        # 宽度是否该一致：只有当这些元素的**左边缘（或右边缘）等距排列**时才比。
        # 反例：三张卡片中部的图标是"按容器居中"排的，左右边缘都不等距，
        # 它们宽度不同往往只是素材长宽比不同，不算版式失误。
        # 正例：三列各自的说明框左边缘等距 → 宽度不同就是真不齐。
        cx = [s['cx'] for s in g]
        left = sorted(s['x'] for s in g)
        right = sorted(s['x'] + s['cx'] for s in g)

        def _even(vals, rel=0.005):
            gaps = [vals[i + 1] - vals[i] for i in range(len(vals) - 1)]
            return min(gaps) > 0 and max(gaps) / min(gaps) <= 1 + rel

        if len(set(cx)) > 1 and (_even(left) or _even(right)):
            d = max(cx) - min(cx)
            if tol < d <= maxdev:
                found.append(('同行同类「宽度」不齐', d, sorted(g, key=lambda s: s['x']), '宽'))
        if len({round(v / 1000) for v in cx}) == 1:
            xs = sorted(s['x'] for s in g)
            gaps = [xs[i + 1] - xs[i] for i in range(len(xs) - 1)]
            if len(gaps) >= 2 and min(gaps) > 0:
                d = max(gaps) - min(gaps)
                if max(gaps) / min(gaps) <= 1.3 and tol < d <= maxdev:
                    found.append(('同行同规格「间距」不齐', d, sorted(g, key=lambda s: s['x']), 'x'))

    def same_col(g):
        if len(g) < 3:
            return
        if not all(abs(s['cx'] - g[0]['cx']) <= int(0.02 * EMU) for s in g):
            return
        ys = sorted(s['y'] for s in g)
        gaps = [ys[i + 1] - ys[i] for i in range(len(ys) - 1)]
        if len(gaps) >= 2 and min(gaps) > 0:
            d = max(gaps) - min(gaps)
            if max(gaps) / min(gaps) <= 1.3 and tol < d <= maxdev:
                found.append(('同列同类「行距」不齐', d, sorted(g, key=lambda s: s['y']), 'y'))

    for c in _cluster(peers, 'y', int(0.06 * EMU)):
        same_row([peers[i] for i in c])
    for c in _cluster(peers, 'x', int(0.06 * EMU)):
        same_col([peers[i] for i in c])
    return found


# ---------------------------------------------------------------- 检查 B

def _encloses(s, c):
    return (s['x'] <= c['x'] and s['y'] <= c['y']
            and s['x'] + s['cx'] >= c['x'] + c['cx']
            and s['y'] + s['cy'] >= c['y'] + c['cy'])


def children_of(shapes, c):
    out = []
    for s in shapes:
        if s is c or s['kind'] == 'grp' or _encloses(s, c):
            continue
        mx, my = s['x'] + s['cx'] / 2, s['y'] + s['cy'] / 2
        if c['x'] <= mx <= c['x'] + c['cx'] and c['y'] <= my <= c['y'] + c['cy']:
            out.append(s)
    return out


def find_modules(shapes, size_tol=0.02, pitch_tol=0.03, cross_tol=0.03):
    """找「尺寸相同 + 等距排列」的容器组。"""
    used = [False] * len(shapes)
    groups = []
    for i, s in enumerate(shapes):
        if used[i]:
            continue
        cl, used[i] = [i], True
        for j in range(i + 1, len(shapes)):
            if used[j]:
                continue
            t = shapes[j]
            if (abs(t['cx'] - s['cx']) <= size_tol * max(s['cx'], t['cx'])
                    and abs(t['cy'] - s['cy']) <= size_tol * max(s['cy'], t['cy'])):
                cl.append(j)
                used[j] = True
        if len(cl) >= 3:
            groups.append([shapes[k] for k in cl])

    out = []
    for g in groups:
        for axis, key in (('横', 'x'), ('纵', 'y')):
            size = 'cy' if key == 'y' else 'cx'
            gs = sorted(g, key=lambda s, k=key, z=size: s[k] + s[z] / 2)
            centers = [s[key] + s[size] / 2 for s in gs]
            # 另一轴必须对齐，否则只是"尺寸凑巧相同的散件"
            # （例如三列各自堆叠的条目圆点，尺寸相同但不在一条线上）
            other = 'cy' if key == 'y' else 'cx'
            if not all(abs(s[other] - gs[0][other]) <= cross_tol * max(s[other], gs[0][other])
                       for s in gs):
                continue
            gaps = [centers[i + 1] - centers[i] for i in range(len(centers) - 1)]
            if min(gaps) > 0 and max(gaps) / min(gaps) <= 1 + pitch_tol:
                out.append((axis, gs))
                break
    return out


def _mark_suffix(pairs, tol):
    """标注「条目折行」造成的整体下移。

    物理特征：某条说明折成两行，会把它**下面所有**元素一起推下去，而上面的纹丝不动。
    判据是「从某个下标起、到末尾为止，Δy 全为正且彼此差距不超过一行行高，
    而这个下标之前的元素都基本不动」。

    注意折行可能不止一处，末尾的 Δy 会是**阶梯状**（如 0.28"/0.28"/0.56"/0.56"），
    不是同一个值 —— 所以不能只比「是否相等」，要比「是否同处一行行高的范围内」。

    两个防误判：① 起点下标 < 2 时不标（"从第一个元素起就整体偏移"那是卡框或整体
    错位，不是折行）；② 尾部必须有正位移，且起点之前不能已有超标元素。
    """
    if len(pairs) < 3:
        return
    line = int(0.30 * EMU)                      # 一行行高上限
    j = next((i for i, p in enumerate(pairs) if abs(p['dy']) > tol), None)
    if j is None or j < 2:
        return
    tail = pairs[j:]
    if not all(p['dy'] > 0 for p in tail):
        return
    if max(p['dy'] for p in tail) - min(p['dy'] for p in tail) > line:
        return
    same = int(0.005 * EMU)
    for idx in range(j, len(pairs)):
        p = pairs[idx]
        nb = ([pairs[idx - 1]] if idx > 0 else []) + \
             ([pairs[idx + 1]] if idx + 1 < len(pairs) else [])
        # 只有「与相邻元素同步位移」才算折行。若是孤零零一个元素自己偏了
        # （典型：圆点没跟着它那条说明走），那是真错位，照样报出来。
        if any(abs(p['dy'] - q['dy']) <= same for q in nb):
            p['note'] = '↔ 末尾整体下移（本组上方条目折行所致）'


def compare_module(gs, shapes, tol):
    """以组内第一个容器为基准，逐元素比对相对偏移。"""
    base = gs[0]
    bch = sorted(children_of(shapes, base),
                 key=lambda s: (s['y'] - base['y'], s['x'] - base['x']))
    if len(bch) < 2:                      # 只挂一个子元素，比对意义不大且误报多
        return None, None
    rows = []
    for k, c in enumerate(gs[1:], start=2):
        ch = sorted(children_of(shapes, c),
                    key=lambda s: (s['y'] - c['y'], s['x'] - c['x']))
        note = ''
        if len(ch) != len(bch):
            note = '元素个数不一致：基准 %d 个，本容器 %d 个' % (len(bch), len(ch))
        pairs = []
        for i in range(min(len(bch), len(ch))):
            a, b = bch[i], ch[i]
            pairs.append(dict(
                i=i + 1, a=a, b=b,
                dx=(b['x'] - c['x']) - (a['x'] - base['x']),
                dy=(b['y'] - c['y']) - (a['y'] - base['y']),
                dw=b['cx'] - a['cx'], dh=b['cy'] - a['cy'], note=''))
        # 居中放置的元素（如卡片正中的图标）：左右边缘本就跟着素材长宽比走，
        # 只要它仍是居中的、高度也对得上，宽度差不算版式失误。
        for p in pairs:
            ca = p['a']['x'] + p['a']['cx'] / 2 - (base['x'] + base['cx'] / 2)
            cb = p['b']['x'] + p['b']['cx'] / 2 - (c['x'] + c['cx'] / 2)
            if (abs(ca) <= int(0.01 * EMU) and abs(cb) <= int(0.01 * EMU)
                    and abs(p['dy']) <= tol and abs(p['dh']) <= tol):
                p['note'] = '↔ 居中放置，宽度差源于素材长宽比'
        _mark_suffix(pairs, tol)
        shown = [p for p in pairs if abs(p['dx']) > tol or abs(p['dy']) > tol]
        frame = dict(dy=c['y'] - base['y'], dw=c['cx'] - base['cx'], dh=c['cy'] - base['cy'])
        rows.append((k, c, len(ch), note, shown, frame))
    return bch, rows


# ---------------------------------------------------------------- 主流程

def main():
    ap = argparse.ArgumentParser(description='PPTX 模块对齐体检（只读）')
    ap.add_argument('dir', help='解压后的 pptx 目录')
    ap.add_argument('--page', type=int, default=None, help='只查某一页（1 起）')
    ap.add_argument('--tol', type=float, default=0.010, help='微差下限，英寸（默认 0.010）')
    ap.add_argument('--max', type=float, default=0.150, help='微差上限，超过视为有意设计（默认 0.150）')
    ap.add_argument('--text', action='store_true', help='报告中附带元素文字')
    args = ap.parse_args()

    sl = os.path.join(args.dir, 'ppt', 'slides')
    if not os.path.isdir(sl):
        raise SystemExit('✗ 找不到 %s' % sl)
    files = sorted((f for f in os.listdir(sl) if re.fullmatch(r'slide\d+\.xml', f)),
                   key=lambda f: int(re.findall(r'\d+', f)[0]))
    tol, maxdev = int(args.tol * EMU), int(args.max * EMU)

    print('=' * 78)
    print(' 对齐体检（只读） — 判据：同类元素微差 %.3f"~%.3f"' % (args.tol, args.max))
    print('=' * 78)
    n_page, n_find = 0, 0

    for f in files:
        pos = int(re.findall(r'\d+', f)[0])
        if args.page and pos != args.page:
            continue
        shapes = parse_page(open(os.path.join(sl, f), encoding='utf-8').read())
        head = []
        for label, items in (
                ('检查A 间距/尺寸', check_peers(shapes, tol, maxdev)),
                ('检查B 模块组', None)):
            if label.startswith('检查A'):
                for name, d, members, dim in items:
                    head.append(('A', name, d, members, dim))
        mods = find_modules(shapes)
        for axis, gs in mods:
            bch, rows = compare_module(gs, shapes, tol)
            if not rows:
                continue
            for k, c, n, note, shown, frame in rows:
                if note or [d for d in shown if not d['note']]:
                    head.append(('B', axis, k, len(bch), n, note, shown, frame))
        if not head:
            continue
        n_page += 1
        print('\n位次 %d' % pos)
        for h in head:
            if h[0] == 'A':
                _, name, d, members, dim = h
                n_find += 1
                print('  ▸ [检查A] %s，最大偏差 %.4f"' % (name, inch(d)))
                for s in members[:7]:
                    lab = s['text'][:20] if args.text else s['name'][:14]
                    print('        %s = %6.3f"   %s' % (
                        dim, inch(s['x'] if dim == 'x' else (s['cx'] if dim == '宽' else s['y'])), lab))
            else:
                _, axis, k, nb, nc, note, shown, frame = h
                scored = [d for d in shown if not d['note']]
                if not note and not scored:
                    continue          # 全是内容驱动，不占用问题数
                n_find += 1
                print('  ▸ [检查B] %s向等距模块组的第 %d 个容器（基准为第 1 个，内含 %d 个元素）'
                      % (axis, k, nb))
                if note:
                    print('        ⚠ %s' % note)
                if (abs(frame['dy']) > tol or abs(frame['dw']) > tol or abs(frame['dh']) > tol):
                    print('        ⚠ 容器自身：Δy=%+.4f"  Δ宽=%+.4f"  Δ高=%+.4f"'
                          % (inch(frame['dy']), inch(frame['dw']), inch(frame['dh'])))
                for d in shown:
                    lab = (d['a']['text'][:20] if args.text and d['a']['text']
                           else '%s/%s' % (d['a']['kind'], d['a']['name'][:12]))
                    flag = ('   ← %s' % d['note']) if d['note'] else ''
                    print('        #%-2d %-22s Δx=%+.4f"  Δy=%+.4f"  Δ宽=%+.4f"  Δ高=%+.4f"%s'
                          % (d['i'], lab, inch(d['dx']), inch(d['dy']),
                             inch(d['dw']), inch(d['dh']), flag))

    print('\n' + '-' * 78)
    if n_find:
        print(' 小结：%d 页存在可疑微差，共 %d 处 —— 请逐条确认是版式失误还是有意设计' % (n_page, n_find))
    else:
        print(' 小结：未发现可疑微差')
    return 1 if n_find else 0


if __name__ == '__main__':
    sys.exit(main())
