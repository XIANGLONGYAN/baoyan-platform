#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 法律科技实务工具 · 维护者陆凌燕律师（北京德恒·无锡）
# © 2024-2026 陆凌燕（北京德恒（无锡）律师事务所）. Licensed under MIT.
"""audit_fonts.py — 全篇字体声明审计（只读）

目的:
    回答"这份 PPT 的字体到底统不统一"。OOXML 里一段文字要用三个字体槽：
        西文 <a:latin> / 中日韩 <a:ea> / 复杂文种 <a:cs>
    只写 latin 不写 ea 时，中文没有字体可依，会顺着主题 fontScheme 的
    <a:font script="Hans"> 映射落到 **等线 / 等线 Light**（Office 默认中文字体）。
    于是一份 PPT 里出现两种"微软雅黑"——肉眼看着不一样，但字体名都写着微软雅黑。
    本脚本把这个"名义一致、实际不一致"的状态量化出来。

为什么不能靠肉眼看渲染图:
    macOS 上多数字体要用回退字体顶替（微软雅黑、等线通常都没装），
    字形差异在截图里根本看不出来。必须回到 XML 层数声明。

用法:
    python3 audit_fonts.py <解压目录>
    python3 audit_fonts.py <解压目录> --runs-only     # 只列影响显示面子的 run 级

判读口径:
    OK        三件套齐全（latin + ea + cs，且都带 pitchFamily / charset）
    NO_EA     有 latin、无 ea            ← 中文会掉到等线，**必须修**
    NO_CS     有 latin+ea、无 cs         ← 中英文不受影响，但口径不齐，建议补
    BARE      有 typeface 但缺 pitchFamily / charset ← 属性不全
    NO_FONT   该节点完全没有字体声明      ← 分情况：run 级要修，空节点可不管

    主题引用（typeface="+mj-lt" / "+mn-ea"）**不算 BARE**，它们本就该没有
    pitchFamily / charset，脚本已排除。

节点类型的影响面（决定修不修）:
    <a:rPr>        run 级 —— 直接决定这段字显示成什么，优先修
    <a:endParaRPr> 段尾格式 —— 不影响显示，只影响"在段尾继续打字"时的新字
    <a:defRPr>     样式默认（lstStyle / 母版）—— 只影响新建文本

退出码: 0 通过；3 发现 run 级问题；1 参数/结构错误
"""

import argparse
import os
import re
import sys
from collections import Counter, defaultdict

# 槽位对应的标准 charset（Office 生成值，别自创）
STD_CHARSET = {'latin': '0', 'ea': '-122', 'cs': '-120'}
NODE_RE = re.compile(r'<a:(rPr|defRPr|endParaRPr)\b[^>]*?(?:/>|>.*?</a:\1>)', re.S)
FONT_RE = re.compile(r'<a:(latin|ea|cs)\b([^>]*?)/?>')
SUBS = ('slides', 'slideLayouts', 'slideMasters', 'notesSlides')


def fail(msg):
    raise SystemExit('✗ ' + msg)


def classify(node):
    fonts = {m.group(1): m.group(2) for m in FONT_RE.finditer(node)}
    if not fonts:
        return 'NO_FONT', fonts
    # 主题引用不参与完备性判定
    concrete = {k: v for k, v in fonts.items()
                if not re.search(r'typeface="\+', v)}
    if not concrete:
        return 'OK', fonts

    def full(k):
        v = concrete.get(k, '')
        return 'typeface=' in v and 'pitchFamily' in v and 'charset' in v

    if 'latin' in concrete and 'ea' not in concrete:
        return 'NO_EA', fonts
    if 'latin' in concrete and 'ea' in concrete and 'cs' not in concrete:
        return 'NO_CS', fonts
    if 'latin' in concrete and not full('latin'):
        return 'BARE', fonts
    if 'ea' in concrete and not full('ea'):
        return 'BARE_EA', fonts
    if 'cs' in concrete and not full('cs'):
        return 'BARE_CS', fonts
    return 'OK', fonts


def main():
    ap = argparse.ArgumentParser(description='PPTX 全篇字体声明审计（只读）')
    ap.add_argument('unpacked_dir')
    ap.add_argument('--runs-only', action='store_true',
                    help='只列 run 级问题（影响显示的那一层）')
    args = ap.parse_args()

    root = os.path.join(args.unpacked_dir, 'ppt')
    if not os.path.isdir(root):
        fail('%s 里找不到 ppt/ —— 请先 unzip 源 pptx' % args.unpacked_dir)

    grid = Counter()
    detail = defaultdict(list)
    fonts_seen = Counter()

    for sub in SUBS:
        d = os.path.join(root, sub)
        if not os.path.isdir(d):
            continue
        for f in sorted(os.listdir(d),
                        key=lambda x: int(re.findall(r'\d+', x)[0]) if re.findall(r'\d+', x) else 0):
            if not f.endswith('.xml'):
                continue
            raw = open(os.path.join(d, f), encoding='utf-8').read()
            for m in NODE_RE.finditer(raw):
                nt = m.group(1)
                kind, fonts = classify(m.group(0))
                grid[(nt, kind)] += 1
                for tag, attrs in fonts.items():
                    tf = re.search(r'typeface="([^"]*)"', attrs)
                    pf = re.search(r'pitchFamily="([^"]*)"', attrs)
                    cs = re.search(r'charset="([^"]*)"', attrs)
                    t = tf.group(1) if tf else None
                    if t and t.startswith('+'):
                        fonts_seen[(tag, t, '主题引用', '—')] += 1
                    else:
                        fonts_seen[(tag, t, pf.group(1) if pf else '缺失',
                                    cs.group(1) if cs else '缺失')] += 1
                if kind != 'OK' and (nt == 'rPr' or not args.runs_only):
                    after = raw[m.end():m.end() + 300]
                    t = re.search(r'<a:t[^>]*>(.*?)</a:t>', after, re.S)
                    detail[(nt, kind)].append(
                        ('%s/%s' % (sub, f), (t.group(1) if t else '')[:30],
                         ' '.join('%s:%s' % (a, b.strip()) for a, b in fonts.items()) or '无'))

    print('=' * 78)
    print(' 字体声明审计 — %s' % args.unpacked_dir)
    print('=' * 78)
    print('%-14s %-8s %-8s %-8s %-8s %-9s %s'
          % ('节点类型', 'OK', 'NO_EA', 'NO_CS', 'BARE', 'BARE_EA', 'NO_FONT'))
    kinds = ('OK', 'NO_EA', 'NO_CS', 'BARE', 'BARE_EA', 'BARE_CS', 'NO_FONT')
    for nt in ('rPr', 'endParaRPr', 'defRPr'):
        row = [grid[(nt, k)] for k in kinds]
        print('%-14s %-8d %-8d %-8d %-8d %-9d %d'
              % (nt, row[0], row[1], row[2], row[3],
                 row[4] + row[5], row[6]))

    print('\n【取值分布】（看同一个字体名下有几套写法）')
    for k, n in sorted(fonts_seen.items(), key=lambda x: -x[1]):
        print('  %-6s %-16s pitchFamily=%-10s charset=%-7s ×%d' % (k[0], k[1], k[2], k[3], n))

    if detail:
        print('\n【明细】')
        for (nt, kind), items in sorted(detail.items()):
            print('  ── %s / %s：%d 处' % (nt, kind, len(items)))
            seen = set()
            for where, text, desc in items:
                if where in seen:
                    continue
                seen.add(where)
                print('     %-24s %-30s %s' % (where, text, desc[:66]))

    fatal = sum(grid[('rPr', k)] for k in ('NO_EA', 'NO_CS', 'BARE', 'BARE_EA', 'BARE_CS'))
    if fatal:
        print('\n✗ run 级（影响显示）有问题 %d 处 —— 用 normalize_fonts.py 统一' % fatal)
        sys.exit(3)
    print('\n✓ run 级字体声明全部齐整')
    print('  下一步：需要统一时跑 normalize_fonts.py，再 verify.py + render_preview.sh')


if __name__ == '__main__':
    main()
