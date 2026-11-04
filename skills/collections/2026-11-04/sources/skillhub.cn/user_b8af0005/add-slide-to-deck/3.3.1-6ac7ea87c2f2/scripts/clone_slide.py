#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 法律科技实务工具 · 维护者陆凌燕律师（北京德恒·无锡）
# © 2024-2026 陆凌燕（北京德恒（无锡）律师事务所）. Licensed under MIT.
"""clone_slide.py — 克隆现成页为新页，并按 a:t 顺序改字（唯一安全的克隆方式）

目的:
    新页与某现成页同构、只需要换文字时，克隆比重新画页强得多 —— 版式 100% 同款，
    不用去量参照页的每个坐标。但克隆页必须同时完成**三处注册**，漏一处文件就打不开：

        ① [Content_Types].xml   加 <Override PartName="/ppt/slides/slideN.xml" .../>
        ② ppt/_rels/presentation.xml.rels  加 <Relationship ... Target="slides/slideN.xml"/>
        ③ ppt/presentation.xml  的 <p:sldIdLst> 加 <p:sldId id=".." r:id=".."/>
        另：新 rId 取 rels 里的最大号 +1；新 sldId 取 sldIdLst 里的最大号 +1

    这三件事是纯粹的机械动作，靠临场写脚本极易漏（尤其 ①②，漏了不报错、只是打不开），
    因此固化成脚本。

用法:
    python3 clone_slide.py <解压目录> --from 12 [--after 12] \
        [--replace '旧文本=新文本']... [--expect 2] [--dry-run] \
        [--pack 源备份.pptx 输出.pptx]

    --from N     以位次 N 的页为模板（位次 = sldIdLst 顺序，不是文件名里的数字）
    --after M    新页插到位次 M 之后（默认追加到末尾）
    --replace    按「整块拼接文本」精确替换；可多次；顺序无关
    --expect K   断言命中 K 个块，不符即报错退出 —— 防误伤（关键词必须选独有串）
    --pack       克隆完成后直接调 safe_repack.py 打包（推荐，别手工 zip）

文字替换规则（务必理解）:
    * 先尝试「单 run 内精确替换」—— 命中即只改那个 run，样式零副作用
    * 若旧文本跨多个 run，退化为**合并式**：整块新文本写进第一个 run，其余 run 的
      <a:t> 置空、rPr 保留。这样不会出现「2.172.17」这类写重
    * 合并式会让块内原本不同的字号/颜色统一成第一个 run 的样式 —— 出现提示时
      说明该块有混合样式，改完要渲染目检

退出码: 0 成功；非 0 表示自检不通过，解压目录可能已被改坏（先看报错再回退）
"""

import argparse
import os
import re
import sys
from xml.sax.saxutils import escape

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xmltext  # noqa: E402
from scan_numbering import EXT_RE, SZ_RE, page_order, read  # noqa: E402
from safe_repack import safe_repack  # noqa: E402

EMU = 914400.0
SLIDE_FILE_RE = re.compile(r'^slide(\d+)\.xml$')
REL_TAG_RE = re.compile(r'<Relationship\b[^>]*/>')
RID_RE = re.compile(r'Id="rId(\d+)"')
TGT_RE = re.compile(r'Target="([^"]+)"')
SLDID_RE = re.compile(r'<p:sldId id="(\d+)" r:id="(rId\d+)"/>')


def fail(msg):
    raise SystemExit('✗ ' + msg)


def guess_overflow(block_xml, new_text):
    """粗估新文本是否会折行：全角字宽 ≈ 字号，半角 ≈ 半字号。"""
    ext = EXT_RE.search(block_xml)
    sz = SZ_RE.search(block_xml)
    if not ext or not sz:
        return None
    avail = int(ext.group(1)) / EMU - 0.2
    pt = int(sz.group(1)) / 100
    full = len(re.findall(r'[\u2e80-\u9fff\uff00-\uffef\u3000-\u303f]', new_text))
    half = len(new_text) - full
    need = (full * pt + half * pt * 0.5) / 72
    if need > avail:
        return '⚠ 文本约需 %.2f" > 可用 %.2f"（%spt）→ 可能折行，考虑缩短文案' % (need, avail, pt)
    return None


def main():
    ap = argparse.ArgumentParser(description='克隆 PPTX 现成页为新页（含三处注册）')
    ap.add_argument('unpacked_dir')
    ap.add_argument('--from', dest='src', type=int, required=True, help='模板页位次')
    ap.add_argument('--after', type=int, default=None, help='新页插到此位次之后（默认末尾）')
    ap.add_argument('--replace', action='append', default=[], help='旧文本=新文本（可多次）')
    ap.add_argument('--expect', type=int, default=None,
                    help='断言替换命中的**块**数（多组替换落在同一块只算 1 块）')
    ap.add_argument('--dry-run', action='store_true', help='只报将改哪些块，不写盘')
    ap.add_argument('--pack', nargs=2, metavar=('源备份.pptx', '输出.pptx'),
                    help='克隆后直接原地替换打包')
    args = ap.parse_args()

    root = args.unpacked_dir
    if not os.path.isfile(os.path.join(root, 'ppt', 'presentation.xml')):
        fail('%s 里找不到 ppt/presentation.xml —— 请先 unzip 源 pptx' % root)

    order = page_order(root)
    if not 1 <= args.src <= len(order):
        fail('--from %d 超出范围（1–%d）' % (args.src, len(order)))
    src_name = order[args.src - 1][1]

    slides_dir = os.path.join(root, 'ppt', 'slides')
    used = [int(m.group(1)) for f in os.listdir(slides_dir)
            if (m := SLIDE_FILE_RE.match(f))]
    new_num = max(used) + 1
    new_name = 'slide%d.xml' % new_num

    xml = read(os.path.join(slides_dir, src_name))
    hits, warns = 0, []
    if args.replace:
        pairs = []
        for pair in args.replace:
            if '=' not in pair:
                fail("--replace 需要「旧文本=新文本」格式，收到：%s" % pair)
            o, n = pair.split('=', 1)
            pairs.append((escape(o), escape(n)))

        # 先只收集（此时偏移全部有效），再从后往前应用 —— 见 xmltext 铁律③
        groups = {}
        for o, n in pairs:
            found = False
            for blk in xmltext.blocks(xml):
                if o in blk['text']:
                    found = True
                    groups.setdefault(blk['start'], {
                        'blk': blk, 'pairs': [],
                        'xml': xml[blk['start']:blk['end']],
                    })['pairs'].append((o, n))
            if not found:
                fail('--replace %r 在模板页里 0 命中 —— 关键词写错了，不要硬来' % o)

        for start in sorted(groups, reverse=True):
            g = groups[start]
            xml, note = xmltext.apply_pairs(xml, g['blk'], g['pairs'])
            hits += 1
            print('  命中块 → %s ｜ 旧: %s'
                  % (note, ' ｜ '.join(o for o, _ in g['pairs'])))
            final = g['blk']['text']
            for o, n in g['pairs']:
                final = final.replace(o, n)
            if w := guess_overflow(g['xml'], final):
                warns.append(w)
                print('    ' + w)

    if args.replace:
        print('  —— 命中 %d 块（应用 %d 组替换；多组落在同一块只算 1 块）'
              % (hits, len(args.replace)))
        if hits > len(args.replace):
            print('  ⚠ 命中块数多于替换组数 → 有 old 在多个块里出现，确认没有误伤')

    if args.replace and args.expect is not None and hits != args.expect:
        fail('替换命中 %d 块，--expect %d（--expect 数的是**块**数，不是替换组数）—— '
             '关键词不独有，检查后重来' % (hits, args.expect))

    print('模板页：位次 %d → %s' % (args.src, src_name))
    print('新页  ：%s （替换命中 %d 块）' % (new_name, hits))
    if args.dry_run:
        print('（--dry-run，未写盘）')
        return

    # ① 写新 slide XML
    with open(os.path.join(slides_dir, new_name), 'w', encoding='utf-8') as f:
        f.write(xml)

    # ② rels：只剔除 notesSlide 引用，图片等其余关系必须保留
    src_rels = os.path.join(slides_dir, '_rels', src_name + '.rels')
    new_rels = os.path.join(slides_dir, '_rels', new_name + '.rels')
    if os.path.isfile(src_rels):
        rels = read(src_rels)
        drop = [t for t in REL_TAG_RE.findall(rels)
                if 'notesSlide' in t or 'notesMaster' in t]
        kept = [t for t in REL_TAG_RE.findall(rels) if t not in drop]
        if not any('slideLayout' in t for t in kept):
            fail('模板页 rels 里没有 slideLayout 引用 —— 新页会没有版式，先修模板页')
        # 只删该删的标签，其余字节原样保留。
        # 不要用 rels[:rels.index('<Relationship')] 切 head —— 原 rels 常是单行，
        # 而 `<Relationships` 的前 13 个字符恰好就是 `<Relationship`，
        # 这样切会把根标签一起啃掉，产出缺开标签的 XML（解析直接报错）
        out = rels
        for t in drop:
            out = out.replace(t, '')
        with open(new_rels, 'w', encoding='utf-8') as f:
            f.write(out)
        print('  rels：保留 %d 条（已剔除 %d 条 notesSlide/notesMaster 引用）'
              % (len(kept), len(drop)))
    else:
        fail('模板页没有 rels 文件，无法确定 layout 引用 —— 请手工检查')

    # ③ [Content_Types].xml 注册
    ct_path = os.path.join(root, '[Content_Types].xml')
    ct = read(ct_path)
    override = ('<Override PartName="/ppt/slides/%s" ContentType="application/'
                'vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
                % new_name)
    if new_name not in ct:
        ct = ct.replace('</Types>', '  ' + override + '\n</Types>')
        with open(ct_path, 'w', encoding='utf-8') as f:
            f.write(ct)

    # ④ presentation.xml.rels 注册（rId 取最大号 +1）
    prels_path = os.path.join(root, 'ppt', '_rels', 'presentation.xml.rels')
    prels = read(prels_path)
    rids = [int(m.group(1)) for m in RID_RE.finditer(prels)]
    new_rid = 'rId%d' % (max(rids) + 1)
    rel = ('<Relationship Id="%s" Type="http://schemas.openxmlformats.org/'
           'officeDocument/2006/relationships/slide" Target="slides/%s"/>'
           % (new_rid, new_name))
    if 'slides/%s' % new_name not in prels:
        prels = prels.replace('</Relationships>', '  ' + rel + '\n</Relationships>')
        with open(prels_path, 'w', encoding='utf-8') as f:
            f.write(prels)

    # ⑤ sldIdLst 注册 + 移动到位次
    pres_path = os.path.join(root, 'ppt', 'presentation.xml')
    pres = read(pres_path)
    m = re.search(r'<p:sldIdLst>(.*?)</p:sldIdLst>', pres, re.S)
    if not m:
        fail('presentation.xml 里找不到 <p:sldIdLst>')
    ids = [int(x) for x in re.findall(r'<p:sldId id="(\d+)"', m.group(1))]
    new_sldid = '<p:sldId id="%d" r:id="%s"/>' % (max(ids) + 1, new_rid)
    items = SLDID_RE.findall(m.group(1))
    tags = ['<p:sldId id="%s" r:id="%s"/>' % (i, r) for i, r in items]
    tags.append(new_sldid)
    tags.pop()
    target = (args.after if args.after else len(tags))   # 0 基插入点：after 之后 = 索引 after
    tags.insert(min(max(target, 0), len(tags)), new_sldid)
    pres = pres[:m.start()] + '<p:sldIdLst>' + ''.join(tags) + '</p:sldIdLst>' + pres[m.end():]
    with open(pres_path, 'w', encoding='utf-8') as f:
        f.write(pres)

    # ---- 自检 ----
    order2 = page_order(root)
    if len(order2) != len(order) + 1:
        fail('注册后页数不对：%d → %d' % (len(order), len(order2)))
    if new_name not in [f for _p, f in order2]:
        fail('新页未出现在 sldIdLst 里（第 ③④⑤ 步有一步没生效）')
    if 'PartName="/ppt/slides/%s"' % new_name not in read(ct_path):
        fail('[Content_Types].xml 注册失败')
    if 'slides/%s' % new_name not in read(prels_path):
        fail('presentation.xml.rels 注册失败')
    pos = [p for p, f in order2 if f == new_name][0]
    for w in warns:
        print(w)
    print('✓ 克隆完成：新页 %s 位于位次 %d' % (new_name, pos))
    print('  下一步：改完内容跑 verify.py；打包用 safe_repack.py（不要手工 zip）')

    if args.pack:
        safe_repack(args.pack[0], root, args.pack[1])


if __name__ == '__main__':
    main()
