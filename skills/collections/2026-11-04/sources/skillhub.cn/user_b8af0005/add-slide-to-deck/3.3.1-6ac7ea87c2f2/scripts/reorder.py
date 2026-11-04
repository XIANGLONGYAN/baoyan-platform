#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 法律科技实务工具 · 维护者陆凌燕律师（北京德恒·无锡）
# © 2024-2026 陆凌燕（北京德恒（无锡）律师事务所）. Licensed under MIT.
"""reorder.py — 调页序 / 删页（一次重建 sldIdLst，不来回搬单页）

目的:
    页序的唯一真相是 ppt/presentation.xml 里的 <p:sldIdLst> —— 文件名顺序不等于页序。
    要动页序就**一次性重建 sldIdLst**，不要来回搬单页（搬单页极易把 rId 与实际页错位）。

为什么必须脚本化:
    python-pptx 的搬页写法（remove + insert）与「先摘全部再挂回」两种范式混用时，
    拿旧 sid 引用去 remove() 会报 `Element is not a child of this node`；
    删页还牵连 rels / [Content_Types].xml / 磁盘文件三处。这些是机械动作，靠临场写必翻车。

用法:
    python3 reorder.py <解压目录> --order 1,2,4,3,5        # 全序重建（1 基位次）
    python3 reorder.py <解压目录> --move 5 --after 12      # 把位次 5 搬到 12 之后
    python3 reorder.py <解压目录> --drop 7,8               # 只删页，其余保序
    python3 reorder.py <解压目录> --order 1,2,3 --drop 9   # 组合
    加 --dry-run 只打印；加 --pack 源.pptx 输出.pptx 顺带打包

规则:
    * --order 里写的是**原始位次**（改动前的页序），不是目标位置
    * 保留集 = ORDER（不给 --order 时为「全序减去 DROP」）；--order 与 --drop 不得有交集
    * 删页会同时清掉 rels 关系、Content_Types 覆盖项、slide XML 及其 rels，
      但**不删 media**（图片可能被其他页共享，留孤儿的代价远小于误删）
    * 删完必须复扫悬空引用（用 verify.py），重点查转场页/目录/SUMMARY
"""

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scan_numbering import page_order, read  # noqa: E402
from safe_repack import safe_repack  # noqa: E402

SLDID_RE = re.compile(r'<p:sldId id="(\d+)" r:id="(rId\d+)"/>')
REL_TAG_RE = re.compile(r'<Relationship\b[^>]*/>')
RID_OF_RE = re.compile(r'Id="(rId\d+)"')
OVERRIDE_RE = re.compile(r'<Override PartName="/ppt/slides/([^"]+)"[^>]*/>')
# 精确到 /slide"：slideLayout / slideMaster 的 Type 含 "relationships/slide" 子串，
# 用 `SLIDE_TYPE in t` 判断会把它们也算进来（删页时可能误删版式关系）
SLIDE_TYPE_RE = re.compile(r'Type="[^"]*/relationships/slide"')


def fail(msg):
    raise SystemExit('✗ ' + msg)


def parse_csv(s):
    return [int(x) for x in re.split(r'[,\s]+', s.strip()) if x]


def rebuild(pres, ORDER, pos2rid):
    m = re.search(r'<p:sldIdLst>(.*?)</p:sldIdLst>', pres, re.S)
    if not m:
        fail('presentation.xml 里找不到 <p:sldIdLst>')
    items = SLDID_RE.findall(m.group(1))
    if len(items) != len(pos2rid):
        fail('sldIdLst 条目数 %d ≠ 页序表 %d' % (len(items), len(pos2rid)))
    tags = ['<p:sldId id="%s" r:id="%s"/>' % (i, r) for i, r in items]
    new = [tags[i - 1] for i in ORDER]
    return pres[:m.start()] + '<p:sldIdLst>' + ''.join(new) + '</p:sldIdLst>' + pres[m.end():]


def main():
    ap = argparse.ArgumentParser(description='PPTX 调页序 / 删页（重建 sldIdLst）')
    ap.add_argument('unpacked_dir')
    ap.add_argument('--order', help='保留页的原始位次，按此顺序（如 1,2,4,3,5）')
    ap.add_argument('--move', type=int, help='要搬动的原始位次')
    ap.add_argument('--after', type=int, help='搬到该原始位次之后')
    ap.add_argument('--drop', help='要删除的原始位次（逗号分隔）')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--pack', nargs=2, metavar=('源备份.pptx', '输出.pptx'))
    args = ap.parse_args()

    root = args.unpacked_dir
    pres_path = os.path.join(root, 'ppt', 'presentation.xml')
    if not os.path.isfile(pres_path):
        fail('%s 里找不到 ppt/presentation.xml —— 请先 unzip 源 pptx' % root)

    order = page_order(root)
    N = len(order)
    pos2file = dict(order)
    drop = set(parse_csv(args.drop)) if args.drop else set()
    if any(not 1 <= p <= N for p in drop):
        fail('--drop 里有超出 1–%d 的位次' % N)

    if args.order:
        ORDER = parse_csv(args.order)
        if len(ORDER) != len(set(ORDER)):
            fail('--order 里有重复位次')
        if any(not 1 <= p <= N for p in ORDER):
            fail('--order 里有超出 1–%d 的位次' % N)
        if drop & set(ORDER):
            fail('--order 与 --drop 有交集：%s' % sorted(drop & set(ORDER)))
    elif args.move:
        if not args.after:
            fail('--move 需要配合 --after')
        base = [p for p in range(1, N + 1) if p != args.move]
        if args.after not in base:
            fail('--after %d 不在保留页里' % args.after)
        ORDER = base[:base.index(args.after) + 1] + [args.move] + base[base.index(args.after) + 1:]
    else:
        ORDER = [p for p in range(1, N + 1) if p not in drop]

    print('页序变化（原始位次）')
    print('  改前：1 … %d（共 %d 页）' % (N, N))
    print('  改后：%s' % ','.join(str(p) for p in ORDER))
    if drop:
        print('  删除：%s' % ','.join(str(p) for p in sorted(drop)))
    n_head = min(3, len(ORDER))
    print('\n  前 %d 页对照：' % n_head)
    for i in range(n_head):
        print('    新位次 %d ← %s' % (i + 1, pos2file.get(ORDER[i], '?')))
    if args.dry_run:
        print('\n（--dry-run，未写盘）')
        return

    pres = read(pres_path)
    pres2 = rebuild(pres, ORDER, pos2file)
    with open(pres_path, 'w', encoding='utf-8') as f:
        f.write(pres2)

    # 删页：断关系 + 删覆盖项 + 删文件
    if drop:
        rid_by_pos = {}
        m = re.search(r'<p:sldIdLst>(.*?)</p:sldIdLst>', pres, re.S)
        for i, (_sid, rid) in enumerate(SLDID_RE.findall(m.group(1)), 1):
            rid_by_pos[i] = rid
        dead = {pos2file[p] for p in drop}
        dead_rid = {rid_by_pos[p] for p in drop}

        prels_path = os.path.join(root, 'ppt', '_rels', 'presentation.xml.rels')
        prels = read(prels_path)
        # 只删该删的标签、其余原样保留 —— 原 rels 常是单行，
        # 用 rels[:index('<Relationship')] 切 head 会把 `<Relationships>` 一起啃掉
        out = prels
        for t in REL_TAG_RE.findall(prels):
            rid = RID_OF_RE.search(t)
            if rid and rid.group(1) in dead_rid and SLIDE_TYPE_RE.search(t):
                out = out.replace(t, '')
        with open(prels_path, 'w', encoding='utf-8') as f:
            f.write(out)

        ct_path = os.path.join(root, '[Content_Types].xml')
        ct = read(ct_path)
        ct = OVERRIDE_RE.sub(
            lambda m: '' if m.group(1) in dead else m.group(0), ct)
        with open(ct_path, 'w', encoding='utf-8') as f:
            f.write(ct)

        for f in dead:
            for p in (os.path.join(root, 'ppt', 'slides', f),
                      os.path.join(root, 'ppt', 'slides', '_rels', f + '.rels')):
                if os.path.isfile(p):
                    os.remove(p)
        print('\n  已删页：%s（media 未动，可能有孤儿图片，无害）' % ', '.join(sorted(dead)))

    # ---- 自检 ----
    order2 = page_order(root)
    if len(order2) != len(ORDER):
        fail('重建后页数不对：期望 %d，实得 %d' % (len(ORDER), len(order2)))
    if [f for _p, f in order2] != [pos2file[p] for p in ORDER]:
        fail('重建后页序与 ORDER 不一致（检查 sldIdLst 是否被别处改写）')
    for _p, f in order2:
        if not os.path.isfile(os.path.join(root, 'ppt', 'slides', f)):
            fail('页序表引用了不存在的文件：%s' % f)
    print('✓ 页序重建完成：%d 页' % len(order2))
    print('  下一步：verify.py 扫悬空引用；打包用 safe_repack.py（不要手工 zip）')

    if args.pack:
        safe_repack(args.pack[0], root, args.pack[1])


if __name__ == '__main__':
    main()
