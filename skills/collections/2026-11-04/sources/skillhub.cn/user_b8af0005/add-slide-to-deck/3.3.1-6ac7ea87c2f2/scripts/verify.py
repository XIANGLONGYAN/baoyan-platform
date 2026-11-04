#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 法律科技实务工具 · 维护者陆凌燕律师（北京德恒·无锡）
# © 2024-2026 陆凌燕（北京德恒（无锡）律师事务所）. Licensed under MIT.
"""verify.py — 交付前全量校验（七项，缺一不可）

目的:
    把「交付前自检四要素」（数量校验 / 质量扫描 / 逻辑一致性 / 补集校验）与
    实测踩过的所有校验坑，一次性跑完。脚本只读，不改任何文件。

为什么必须脚本化:
    人工校验会漏，而且**校验方法本身也会骗人** —— 这些都是实测踩过的：
      * BSD grep 的 `\\|` 交替与 `-c` 会静默假阴性 → 本脚本用 Python 内部扫描，不调 grep
      * 浮点比章节号会报假乱序（float('2.10') < float('2.2') 为真）→ 一律用 tuple
      * 「0 命中」可能只是正则失效 → 用 --old 时必须喂一个已知会命中的旧编号自证
      * 新包能打开 ≠ 打包正确（权限位 0 的文件连 rm 都删不掉）→ 单独查权限位
      * rels 的 Target 相对基准是「部件所在目录」，不是「.rels 所在目录」→ 单独解析

用法:
    python3 verify.py <解压目录>
    python3 verify.py <解压目录> --src 源备份.pptx --out 改后.pptx
    python3 verify.py <解压目录> --old "2.18,2.20,场景 15" --scene-count 16

检查项:
    ① XML 合法性      所有 .xml / .rels 可解析
    ② 编号层          重复段 / 跳号 / 同场景多号 / 场景号与角标连续性
    ③ 打包层          CRC、目录条目数只增不减、权限位不为 0（需 --src/--out）
    ④ 残留扫描        旧编号 / 指定字串（内部扫描，含结构性页面）
    ⑤ 数字一致性      「N 个场景」与实际场景数是否相符（补集校验）
    ⑥ 图片引用        media 文件数 + 每页图片引用是否都能落到实际文件
    ⑦ 关系完整性      sldIdLst ↔ rels 一一对应、每页 rels 的 Target 都存在

退出码: 0 全通过；1 有 ✗ 项；2 有 ⚠ 项（未--strict 时返回 0）
"""

import argparse
import glob
import os
import re
import sys
import zipfile
from xml.dom import minidom          # 不要 import xml.dom.minidom：main() 里有局部变量 xml 会遮蔽模块名

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xmltext  # noqa: E402
from scan_numbering import T_RE, analyze, page_order, read, scan_page  # noqa: E402

# 数字一致性的命中必须限制成「1–2 位、无前导零」——
# 否则块内多段文字拼在一起（如分节页的「02」+「12 个高频场景」）会匹配出 0212 这种噪声
NUM_SCENE_RE = re.compile(r'(?<![0-9])([1-9]\d?)\s*个(?:高频)?场景')
REL_TAG_RE = re.compile(r'<Relationship\b[^>]*/>')
TGT_RE = re.compile(r'Target="([^"]+)"')
SLDID_ITEM_RE = re.compile(r'<p:sldId id="(\d+)" r:id="(rId\d+)"/>')
RID_RE = re.compile(r'Id="(rId\d+)"')
# 必须精确到 /slide"：slideLayout / slideMaster 的 Type 里含 "relationships/slide" 子串，
# 用 `SLIDE_TYPE in t` 判断会把它们一并算成 slide 关系，报出假的「悬空 rId」
SLIDE_TYPE_RE = re.compile(r'Type="[^"]*/relationships/slide"')


class Report:
    def __init__(self):
        self.rows = []
        self.fail = 0
        self.warn = 0

    def add(self, name, ok, msg, warn=False):
        mark = '✓' if ok else ('⚠' if warn else '✗')
        self.rows.append('  %s %-14s %s' % (mark, name, msg))
        if not ok:
            self.warn += 1 if warn else 0
            self.fail += 0 if warn else 1

    def dump(self):
        print('\n'.join(self.rows))


def resolve_target(root, rels_rel, target):
    """rels 的 Target 相对基准 = 部件所在目录（不是 .rels 所在目录）。

    实测踩过：写成 os.path.join(dirname(rels), tgt) 会得到 ppt/slides/media/x.png
    （不存在），一口气报出几十条假缺失。
    """
    if target.startswith('/'):
        return os.path.normpath(target.lstrip('/'))
    part_dir = os.path.dirname(os.path.dirname(rels_rel))   # 去掉 _rels 一层
    return os.path.normpath(os.path.join(part_dir, target.split('#')[0]))


def main():
    ap = argparse.ArgumentParser(description='PPTX 交付前全量校验（只读）')
    ap.add_argument('unpacked_dir')
    ap.add_argument('--src', help='原始备份 pptx（用于打包层比对）')
    ap.add_argument('--out', help='改后 pptx（用于打包层比对）')
    ap.add_argument('--old', help='必须已清干净的旧编号/字串（逗号分隔）')
    ap.add_argument('--scene-count', type=int, help='期望场景数（不给则自动从扫描结果取）')
    ap.add_argument('--kicker-re', default=r'^\d+\.\d+$')
    ap.add_argument('--scene-re', default=r'场景\s*(\d+)')
    ap.add_argument('--strict', action='store_true', help='有 ⚠ 也以非 0 退出')
    args = ap.parse_args()

    root = args.unpacked_dir
    if not os.path.isfile(os.path.join(root, 'ppt', 'presentation.xml')):
        raise SystemExit('✗ %s 里找不到 ppt/presentation.xml —— 请先 unzip 源 pptx' % root)

    rep = Report()
    print('=' * 78)
    print(' 交付前校验 — %s' % root)
    print('=' * 78)

    # ① XML 合法性
    parts = sorted(set(glob.glob(os.path.join(root, '**', '*.xml'), recursive=True)
                       + glob.glob(os.path.join(root, '**', '*.rels'), recursive=True)))
    bad = []
    for p in parts:
        try:
            minidom.parse(p)
        except Exception as e:
            bad.append('%s (%s)' % (os.path.relpath(p, root), e))
    rep.add('XML 合法性', not bad,
            '%d 个部件全部可解析' % len(parts) if not bad else '解析失败：%s' % bad[:3])

    # ② 编号层
    kicker_re, scene_re = re.compile(args.kicker_re), re.compile(args.scene_re)
    rows = []
    for pos, fname in page_order(root):
        info = scan_page(read(os.path.join(root, 'ppt', 'slides', fname)), 4,
                         kicker_re, scene_re)
        info.update(pos=pos, file=fname)
        rows.append(info)
    problems, _runs, _k = analyze(rows)
    rep.add('编号层', not problems,
            '未发现冲突（共 %d 页）' % len(rows) if not problems else
            '%d 项冲突：%s' % (len(problems), '；'.join('%s %s' % (t, d) for t, d in problems[:4])))

    # ③ 打包层
    if args.src and args.out:
        if not (os.path.isfile(args.src) and os.path.isfile(args.out)):
            rep.add('打包层', False, '源包或输出包不存在，跳过')
        else:
            with zipfile.ZipFile(args.src) as a, zipfile.ZipFile(args.out) as b:
                ia, ib = a.infolist(), b.infolist()
                da = [i.filename for i in ia if i.filename.endswith('/')]
                db = [i.filename for i in ib if i.filename.endswith('/')]
                crc_bad = b.testzip()
                perm_bad = [i.filename for i in ib
                            if i.create_system == 3 and (i.external_attr >> 16) == 0]
                msgs = []
                if len(db) < len(da):
                    msgs.append('目录条目 %d → %d（只增不减被破坏）' % (len(da), len(db)))
                if crc_bad:
                    msgs.append('CRC 失败：%s' % crc_bad)
                if perm_bad:
                    msgs.append('%d 个条目权限位为 0（解压会得 0000）：%s'
                                % (len(perm_bad), perm_bad[:3]))
                rep.add('打包层', not msgs,
                        '目录条目 %d→%d、CRC 通过、权限位正常' % (len(da), len(db))
                        if not msgs else '；'.join(msgs))
    else:
        rep.add('打包层', False, '未给 --src/--out，无法校验（打包后请补跑）', warn=True)

    # ④ 残留扫描
    if args.old:
        tokens = [t.strip() for t in args.old.split(',') if t.strip()]
        hits = [(r['pos'], r['file'], t) for r in rows
                for t in tokens if t in ''.join(T_RE.findall(read(
                    os.path.join(root, 'ppt', 'slides', r['file']))))]
        rep.add('残留扫描', not hits,
                '清单 %s 全篇 0 命中' % tokens if not hits else
                '%d 处命中：%s' % (len(hits), hits[:6]))
    else:
        rep.add('残留扫描', False, '未给 --old 清单 —— 记忆会漏，扫描不会', warn=True)

    # ⑤ 数字一致性（补集校验：全篇都要扫，不只改过的页）
    actual = args.scene_count if args.scene_count is not None else \
        len({n for r in rows for n in r['scenes']})
    marks = []
    for r in rows:
        sxml = read(os.path.join(root, 'ppt', 'slides', r['file']))
        for blk in xmltext.blocks(sxml):          # 按块匹配，避免跨块拼接出噪声
            if len(blk['text']) > 30:
                continue                          # 长句是正文里的提及，不是硬编码声明
            for m in NUM_SCENE_RE.finditer(blk['text']):
                marks.append({'pos': r['pos'], 'hit': m.group(0),
                              'n': int(m.group(1)), 'ctx': blk['text'][:26]})
    mism = [m for m in marks if m['n'] != actual]
    if marks:
        d = '；'.join('位%d「%s」在「%s」' % (m['pos'], m['hit'], m['ctx'])
                      for m in (mism or marks)[:4])
        # 不给 --scene-count 时脚本无法判断「N 个场景」是硬编码声明还是行文提及 →
        # 一律作为待确认项列出，由使用者拍板，不直接判失败
        rep.add('数字一致性', not mism,
                '全篇 %d 处声明，与实测场景数 %d 相符' % (len(marks), actual) if not mism else
                '实测场景数 %d，%d 处待确认（硬编码声明要同步改数字与清单项数）：%s'
                % (actual, len(mism), d),
                warn=args.scene_count is None)
    else:
        rep.add('数字一致性', True, '全篇未出现「N 个场景」类硬编码（跳过）')

    # ⑥ 图片引用
    media = glob.glob(os.path.join(root, 'ppt', 'media', '*'))
    media += glob.glob(os.path.join(root, 'ppt', 'slides', 'media', '*'))
    missing = []
    for p in sorted(glob.glob(os.path.join(root, 'ppt', 'slides', '_rels', '*.rels'))):
        rels_rel = os.path.relpath(p, root)
        for tgt in TGT_RE.findall(read(p)):
            if not tgt.endswith(('.png', '.jpg', '.jpeg', '.gif', '.bmp', '.emf', '.wmf')):
                continue
            if not os.path.isfile(os.path.join(root, resolve_target(root, rels_rel, tgt))):
                missing.append('%s → %s' % (rels_rel, tgt))
    rep.add('图片引用', not missing,
            'media %d 个，图片引用 0 缺失' % len(media) if not missing else
            '%d 条引用指向不存在的图片：%s' % (len(missing), missing[:4]))

    # ⑦ 关系完整性
    pres = read(os.path.join(root, 'ppt', 'presentation.xml'))
    prels = read(os.path.join(root, 'ppt', '_rels', 'presentation.xml.rels'))
    sld_ids = SLDID_ITEM_RE.findall(pres)
    rid2tgt = {}
    for t in REL_TAG_RE.findall(prels):
        rid, tgt = RID_RE.search(t), TGT_RE.search(t)
        if rid:
            rid2tgt[rid.group(1)] = tgt.group(1) if tgt else None
    dangling = [r for _i, r in sld_ids if r not in rid2tgt]
    slide_rel_ids = {RID_RE.search(t).group(1) for t in REL_TAG_RE.findall(prels)
                     if SLIDE_TYPE_RE.search(t) and RID_RE.search(t)}
    orphan = slide_rel_ids - {r for _i, r in sld_ids}
    files_missing = [t for r, t in rid2tgt.items()
                     if t and t.startswith('slides/')
                     and not os.path.isfile(os.path.join(root, 'ppt', t))]
    msgs = []
    if len(sld_ids) != len(page_order(root)):
        msgs.append('sldIdLst %d 条 ≠ 可解析页序 %d 条' % (len(sld_ids), len(page_order(root))))
    if dangling:
        msgs.append('sldIdLst 引用了不存在的 rId：%s' % dangling[:4])
    if orphan:
        msgs.append('rels 里有 %d 条 slide 关系未挂进 sldIdLst（悬空）：%s'
                    % (len(orphan), sorted(orphan)[:4]))
    if files_missing:
        msgs.append('关系指向不存在的文件：%s' % files_missing[:4])
    rep.add('关系完整性', not msgs,
            '%d 页，sldIdLst ↔ rels 一一对应' % len(sld_ids) if not msgs else '；'.join(msgs))

    rep.dump()
    print('-' * 78)
    if rep.fail:
        print(' 结论：✗ 不通过（%d 项失败，%d 项待确认）—— 不要交付' % (rep.fail, rep.warn))
        return 1
    if rep.warn:
        print(' 结论：⚠ %d 项待确认（给全参数可消掉）' % rep.warn)
        return 1 if args.strict else 0
    print(' 结论：✓ 全部通过')
    return 0


if __name__ == '__main__':
    sys.exit(main())
