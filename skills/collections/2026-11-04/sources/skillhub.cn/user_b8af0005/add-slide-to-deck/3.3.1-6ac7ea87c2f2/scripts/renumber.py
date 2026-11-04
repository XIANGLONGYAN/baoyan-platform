#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 法律科技实务工具 · 维护者陆凌燕律师（北京德恒·无锡）
# © 2024-2026 陆凌燕（北京德恒（无锡）律师事务所）. Licensed under MIT.
"""renumber.py — 全篇编号重排（安全写回 kicker / 场景号）

目的:
    在中间插一页，后面所有页的章节号、场景号都要顺移。发号的正确方法是
    **先定义「场景组」，再按最终页序发号** —— 不要按文件号循环 +1，因为同一场景的
    （上）（中）（下）**必须共用一个号**。

为什么必须脚本化:
    ① 写编号是最容易「写重」的一步：同一段视觉文字常被拆成多个 run，
       把新值整块塞进去会渲染成 `2.172.17`（原本是 ['2.', '20']）。本脚本一律
       「只写第一个 run，其余 <a:t> 置空」，从机制上杜绝
    ② 定位 kicker 不能用硬编码坐标（换一份 deck 即失效），要用「最靠上的匹配块 + 正则」；
       同页出现多个匹配块说明这页是目录/清单页，不能拿最靠上的当 kicker
    ③ 改完必须复扫旧编号残留 —— 记忆会漏，扫描不会

用法:
    # 推荐：场景组表，同一场景的上下篇共号
    python3 renumber.py <解压目录> --group "3,4=1.1" --group "5=1.2" --scene-title

    # 位次直给
    python3 renumber.py <解压目录> --set "3=1.1" --set "4=1.1"

    # deck 本身自洽、新页加在末尾 → 顺延全 deck 最大小节号
    python3 renumber.py <解压目录> --append-from 38

    # 复扫旧编号残留（改完必做；用内部扫描，绕开 BSD grep 的静默假阴性）
    python3 renumber.py <解压目录> --group ... --old "2.18,2.20,场景 15"

    加 --dry-run 只出目标编号表；加 --pack 源.pptx 出.pptx 顺带打包
    --scene-title 会把标题里的「场景 N」按 kicker 组顺序重发 1..M

退出码: 0 成功；3 表示发现旧编号残留（未清干净）；1 参数/结构错误
"""

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xmltext  # noqa: E402
from scan_numbering import (SP_RE, T_RE, analyze, page_order, read,  # noqa: E402
                            scan_page, vkey)
from safe_repack import safe_repack  # noqa: E402

SCENE_NUM_RE = re.compile(r'场景\s*\d+')


def fail(msg):
    raise SystemExit('✗ ' + msg)


def scan_all(root, kicker_re, scene_re):
    rows = []
    for pos, fname in page_order(root):
        xml = read(os.path.join(root, 'ppt', 'slides', fname))
        info = scan_page(xml, 4, kicker_re, scene_re)
        info.update(pos=pos, file=fname, xml=xml)
        rows.append(info)
    return rows


def kicker_blocks(xml, kicker_re):
    """返回与该页 kicker 匹配的块。≥2 个 → 清单/目录页，不能当 kicker。"""
    return [b for b in xmltext.blocks(xml) if kicker_re.match(b['text'].strip())]


def residual(root, tokens):
    hits = []
    for pos, fname in page_order(root):
        text = ''.join(T_RE.findall(read(os.path.join(root, 'ppt', 'slides', fname))))
        for t in tokens:
            if t in text:
                hits.append((pos, fname, t))
    return hits


def main():
    ap = argparse.ArgumentParser(description='PPTX 全篇编号重排')
    ap.add_argument('unpacked_dir')
    ap.add_argument('--group', action='append', default=[],
                    help='场景组：位次列表=编号（如 "3,4=1.1"），可多次')
    ap.add_argument('--set', action='append', default=[],
                    help='单页：位次=编号，可多次')
    ap.add_argument('--append-from', type=int,
                    help='从此位次起顺延全 deck 最大小节号（每页 +1）')
    ap.add_argument('--scene-title', action='store_true',
                    help='同步标题里的「场景 N」：按 kicker 组顺序重发 1..M')
    ap.add_argument('--old', help='旧编号残留清单（逗号分隔），改后复扫')
    ap.add_argument('--kicker-re', default=r'^\d+\.\d+$')
    ap.add_argument('--scene-re', default=r'场景\s*(\d+)')
    ap.add_argument('--strict', action='store_true', help='复扫仍有冲突时以非 0 退出')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--pack', nargs=2, metavar=('源备份.pptx', '输出.pptx'))
    args = ap.parse_args()

    root = args.unpacked_dir
    if not os.path.isfile(os.path.join(root, 'ppt', 'presentation.xml')):
        fail('%s 里找不到 ppt/presentation.xml —— 请先 unzip 源 pptx' % root)

    kicker_re = re.compile(args.kicker_re)
    scene_re = re.compile(args.scene_re)
    rows = scan_all(root, kicker_re, scene_re)
    N = len(rows)

    # ---- 组装目标映射 ----
    target = {}
    for spec in args.group:
        if '=' not in spec:
            fail('--group 需要「位次,位次=编号」格式，收到：%s' % spec)
        ps, num = spec.split('=', 1)
        ps = [int(x) for x in re.split(r'[,\s]+', ps.strip()) if x]
        for p in ps:
            if p in target:
                fail('位次 %d 被指定了两次' % p)
            target[p] = num.strip()
    for spec in args.set:
        if '=' not in spec:
            fail('--set 需要「位次=编号」格式，收到：%s' % spec)
        p, num = spec.split('=', 1)
        p = int(p)
        if p in target:
            fail('位次 %d 被指定了两次' % p)
        target[p] = num.strip()

    if args.append_from:
        allk = [r['kicker'] for r in rows if r['kicker']]
        if not allk:
            fail('全篇没识别到任何 kicker，无法顺延 —— 先用 scan_numbering.py 看现状')
        major, minor = max(vkey(k) for k in allk)
        for i, p in enumerate(range(args.append_from, N + 1)):
            if p not in target:
                target[p] = '%d.%d' % (major, minor + i)

    if not target:
        fail('没有指定任何编号：用 --group / --set / --append-from（--dry-run 同）')

    bad = [p for p in target if not 1 <= p <= N]
    if bad:
        fail('位次超出范围 1–%d：%s' % (N, sorted(bad)))

    # ---- 目标表预演 + 序列校验 ----
    seq = sorted(target.items())
    print('目标编号表（位次 | 旧号 → 新号 | 标题）')
    prev = None
    for p, num in seq:
        r = rows[p - 1]
        print('  %3d | %-6s → %-6s | %s' % (p, r['kicker'] or '-', num, r['title'][:40]))
        cur = vkey(num)
        if prev is not None:
            if cur < prev:
                fail('目标编号回退：位次 %d → %s' % (p, num))
            if cur[0] == prev[0] and cur[-1] > prev[-1] + 1:
                fail('目标编号跳号：位次 %d → %s' % (p, num))
        prev = cur

    if args.dry_run:
        print('\n（--dry-run，未写盘）')
        return

    # ---- 写回 kicker ----
    print('\n写回：')
    for p, num in seq:
        r = rows[p - 1]
        path = os.path.join(root, 'ppt', 'slides', r['file'])
        blks = kicker_blocks(r['xml'], kicker_re)
        if len(blks) == 0:
            fail('位次 %d（%s）没找到 kicker 块（旧号 %s）—— 正则或页面结构不符，手工看一下'
                 % (p, r['file'], r['kicker']))
        if len(blks) > 1:
            fail('位次 %d 有 %d 个编号块 —— 这是目录/清单页，不能当 kicker 改：%s'
                 % (p, len(blks), [b['text'] for b in blks]))
        runs = blks[0]['runs']
        new_xml = xmltext.merge_to_first(r['xml'], blks[0], num)
        with open(path, 'w', encoding='utf-8') as f:
            f.write(new_xml)
        print('  位次 %3d %-14s %s → %s  （原 %d 个 run：%s）'
              % (p, r['file'], r['kicker'] or '-', num, len(runs), runs))

    # ---- 场景号联动 ----
    if args.scene_title:
        group_of = {}
        for p, num in seq:
            group_of.setdefault(num, []).append(p)
        order_of_kicker = sorted(group_of, key=vkey)
        print('\n场景号：')
        for idx, num in enumerate(order_of_kicker, 1):
            for p in group_of[num]:
                r = rows[p - 1]
                path = os.path.join(root, 'ppt', 'slides', r['file'])
                xml = read(path)
                cand = [b for b in xmltext.blocks(xml)
                        if SCENE_NUM_RE.search(b['text'])
                        and not kicker_re.match(b['text'].strip())]
                if not cand:
                    print('  位次 %3d 标题里没有「场景 N」，跳过' % p)
                    continue
                if len(cand) > 1:
                    print('  位次 %3d 有 %d 个含「场景 N」的块 —— 跳过，手工确认'
                          % (p, len(cand)))
                    continue
                new_xml, note = xmltext.replace_regex_in_block(
                    xml, cand[0], SCENE_NUM_RE, '场景 %d' % idx)
                with open(path, 'w', encoding='utf-8') as f:
                    f.write(new_xml)
                print('  位次 %3d 「%s」→ 场景 %d（%s）' % (p, cand[0]['text'][:24], idx, note))

    # ---- 复扫 ----
    print('\n复扫：')
    rows2 = scan_all(root, kicker_re, scene_re)
    problems, _runs, _k = analyze(rows2)
    if problems:
        print('  ⚠ 仍有 %d 项编号冲突（未指定编号的页可能才是病灶）：' % len(problems))
        for t, d in problems:
            print('    [%s] %s' % (t, d))
    else:
        print('  ✓ 未发现冲突')

    rc = 0
    if args.old:
        tokens = [t.strip() for t in args.old.split(',') if t.strip()]
        hits = residual(root, tokens)
        if hits:
            print('\n  ✗ 旧编号残留 %d 处（未清干净）：' % len(hits))
            for pos, fname, t in hits:
                print('    位次 %d %s ← %r' % (pos, fname, t))
            rc = 3
        else:
            print('\n  ✓ 旧编号残留：0 处（清单 %s 已逐一扫过全篇）' % tokens)
    if problems and args.strict:
        rc = max(rc, 1)

    print('\n下一步：verify.py 全量校验 → safe_repack.py 打包 → render_preview.sh 目检')
    if args.pack:
        safe_repack(args.pack[0], root, args.pack[1])
    sys.exit(rc)


if __name__ == '__main__':
    main()
