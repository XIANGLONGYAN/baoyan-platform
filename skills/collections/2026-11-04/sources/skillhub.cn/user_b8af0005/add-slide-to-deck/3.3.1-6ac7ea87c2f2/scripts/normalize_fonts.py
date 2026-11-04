#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 法律科技实务工具 · 维护者陆凌燕律师（北京德恒·无锡）
# © 2024-2026 陆凌燕（北京德恒（无锡）律师事务所）. Licensed under MIT.
"""normalize_fonts.py — 全篇字体声明规范化（写回）

目的:
    把"名义上都写微软雅黑、实际上中文掉到等线"的状态修干净：
    ① 主题 fontScheme 里简体/繁中的脚本映射改成目标 CJK 字体
       —— 这是所有"无显式字体声明"的文本的最终落点，不改它，继承链末端永远是等线
    ② 所有显式 <a:latin>/<a:ea>/<a:cs> 统一为固定口径：
           latin → pitchFamily="34" charset="0"
           ea    → pitchFamily="34" charset="-122"
           cs    → pitchFamily="34" charset="-120"
    ③ 补齐缺失的 <a:cs>（含被 <a:sym> 挡在中间、正则容易漏掉的那种）
    ④ 可选：给 run 级"完全没有字体声明"的节点补三件套（--fill-missing）

不改什么:
    * 主题引用（typeface="+mj-lt" / "+mn-ea"）原样保留——它们本就该没有
      pitchFamily / charset，硬补反而写坏
    * 字体名（微软雅黑 / Arial 各管各的槽位，不互相覆盖）

为什么必须脚本化:
    同一段视觉文字可能横跨多个 run；"只写 latin" 的裸写法在实测课件里
    动辄上百处，且分布在 7 页以上。手工改必然漏，且漏了看不出来。

用法:
    python3 normalize_fonts.py <解压目录>                      # 默认目标「微软雅黑」
    python3 normalize_fonts.py <解压目录> --cjk 思源黑体
    python3 normalize_fonts.py <解压目录> --no-theme            # 不动主题映射
    python3 normalize_fonts.py <解压目录> --fill-missing        # 顺手补 run 级空声明
    python3 normalize_fonts.py <解压目录> --dry-run             # 只报数不写盘

退出码: 0 完成；3 复扫仍有残留；1 参数/结构错误
"""

import argparse
import os
import re
import sys

# 槽位对应的标准 charset（Office 生成值，别自创）
STD_CHARSET = {'latin': '0', 'ea': '-122', 'cs': '-120'}
FONT_RE = re.compile(r'<a:(latin|ea|cs)\b([^>]*?)/?>')
NODE_SELF_RE = re.compile(r'<a:(rPr|endParaRPr|defRPr)\b([^>]*?)/>')
SUBS = ('slides', 'slideLayouts', 'slideMasters', 'notesSlides')
THEMES = ('theme1.xml', 'theme2.xml', 'theme3.xml')
CJK_SCRIPTS = ('Hans', 'Hant')


def fail(msg):
    raise SystemExit('✗ ' + msg)


def norm_element(tag, attrs):
    """规范化单个字体元素；主题引用返回 None（表示不动）。"""
    tf = re.search(r'typeface="([^"]*)"', attrs)
    if not tf or tf.group(1).startswith('+'):
        return None
    a = re.sub(r'\s*pitchFamily="[^"]*"', '', attrs)
    a = re.sub(r'\s*charset="[^"]*"', '', a).rstrip()
    return '<a:%s%s pitchFamily="34" charset="%s"/>' % (tag, a, STD_CHARSET[tag])


def three_piece(name):
    return ('<a:latin typeface="%s" pitchFamily="34" charset="0"/>'
            '<a:ea typeface="%s" pitchFamily="34" charset="-122"/>'
            '<a:cs typeface="%s" pitchFamily="34" charset="-120"/>'
            % (name, name, name))


def main():
    ap = argparse.ArgumentParser(description='PPTX 全篇字体声明规范化')
    ap.add_argument('unpacked_dir')
    ap.add_argument('--cjk', default='微软雅黑', help='目标中日韩字体（默认微软雅黑）')
    ap.add_argument('--no-theme', action='store_true', help='不改主题脚本映射')
    ap.add_argument('--fill-missing', action='store_true',
                    help='给 run 级完全无字体声明的节点补目标字体三件套')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()

    root = os.path.join(args.unpacked_dir, 'ppt')
    if not os.path.isdir(root):
        fail('%s 里找不到 ppt/ —— 请先 unzip 源 pptx' % args.unpacked_dir)

    entries = []          # (相对路径, 新内容)
    stat = {'theme': 0, 'norm': 0, 'cs': 0, 'fill': 0}

    # ---------- ① 主题脚本映射 ----------
    if not args.no_theme:
        tdir = os.path.join(root, 'theme')
        if os.path.isdir(tdir):
            for f in THEMES:
                p = os.path.join(tdir, f)
                if not os.path.isfile(p):
                    continue
                s = open(p, encoding='utf-8').read()
                n = 0
                # 把 Hans/Hant 的映射统一指向目标字体（原值可能是等线 / 新細明體 等）
                def rep_script(m):
                    nonlocal n
                    if args.cjk in m.group(2):
                        return m.group(0)
                    n += 1
                    return '<a:font script="%s" typeface="%s"/>' % (m.group(1), args.cjk)
                s = re.sub(r'<a:font script="(Hans|Hant)" typeface="([^"]*)"/>',
                           rep_script, s)
                if n:
                    entries.append(('theme/' + f, s))
                    stat['theme'] += n

    # ---------- ②③④ 逐部件 ----------
    for sub in SUBS:
        d = os.path.join(root, sub)
        if not os.path.isdir(d):
            continue
        for f in sorted(os.listdir(d),
                        key=lambda x: int(re.findall(r'\d+', x)[0]) if re.findall(r'\d+', x) else 0):
            if not f.endswith('.xml'):
                continue
            p = os.path.join(d, f)
            s = orig = open(p, encoding='utf-8').read()

            # ② 规范化属性
            def rep(m):
                new = norm_element(m.group(1), m.group(2))
                return new if new else m.group(0)
            s2 = FONT_RE.sub(rep, s)
            if s2 != s:
                stat['norm'] += 1
                s = s2

            # ③ 补齐缺失的 cs。ea 后面可能直接是 </a:rPr>，也可能被 <a:sym> 挡着
            def add_cs(m):
                tf = re.search(r'typeface="([^"]*)"', m.group(1))
                if not tf:
                    return m.group(0)
                t = tf.group(1)
                cs = ('<a:cs typeface="%s"/>' % t if t.startswith('+')
                      else '<a:cs typeface="%s" pitchFamily="34" charset="-120"/>' % t)
                return m.group(1) + cs + m.group(2)
            s, n_cs = re.subn(
                r'(<a:ea\b[^>]*/>)(</a:(?:rPr|endParaRPr|defRPr)>|<a:sym\b)',
                add_cs, s)
            stat['cs'] += n_cs

            # ④ 补 run 级完全无字体声明的节点。
            #    只对 slides 做：备注页 / 母版 / 版式的文字要么是空节点、要么本就走
            #    主题映射，而主题已在 ① 里统一，再逐处补声明只会平白改动几十个部件。
            if args.fill_missing and sub == 'slides':
                piece = three_piece(args.cjk)

                def fill(m):
                    body = m.group(0)
                    if re.search(r'<a:(latin|ea|cs)\b', body):
                        return body
                    # 插在最近的 fill（solidFill/noFill…）之后；没有就不动
                    for anchor in (r'</a:solidFill>', r'</a:noFill>', r'</a:gradFill>',
                                   r'</a:pattFill>', r'</a:blipFill>'):
                        idx = body.find(anchor)
                        if idx >= 0:
                            cut = idx + len(anchor)
                            return body[:cut] + piece + body[cut:]
                    return body

                def count_fill(m):
                    before = m.group(0)
                    after = fill(m)
                    if after != before:
                        stat['fill'] += 1
                    return after
                s = re.sub(r'<a:rPr\b[^>]*(?:/>|>.*?</a:rPr>)', count_fill, s, flags=re.S)

            if s != orig:
                entries.append(('%s/%s' % (sub, f), s))

    print('待写入 %d 个部件：' % len(entries))
    for rel, _ in entries:
        print('   ' + rel)
    print('\n  主题脚本映射改 %d 处' % stat['theme'])
    print('  属性规范化部件 %d 个' % stat['norm'])
    print('  补插 <a:cs> %d 处' % stat['cs'])
    print('  run 级补字体 %d 处' % stat['fill'])

    if args.dry_run:
        print('\n（--dry-run，未写盘）')
        return

    for rel, content in entries:
        with open(os.path.join(root, rel), 'w', encoding='utf-8') as fh:
            fh.write(content)

    # ---- 复扫：run 级不应再有裸写法 ----
    bad = []
    for sub in SUBS:
        d = os.path.join(root, sub)
        if not os.path.isdir(d):
            continue
        for f in sorted(os.listdir(d)):
            if not f.endswith('.xml'):
                continue
            raw = open(os.path.join(d, f), encoding='utf-8').read()
            for m in re.finditer(r'<a:rPr\b[^>]*(?:/>|>.*?</a:rPr>)', raw, re.S):
                node = m.group(0)
                fonts = {mm.group(1): mm.group(2) for mm in FONT_RE.finditer(node)}
                concrete = {k: v for k, v in fonts.items()
                            if not re.search(r'typeface="\+', v)}
                if not concrete:
                    continue                      # 无声明 → 交给主题映射
                if 'latin' in concrete and 'ea' not in concrete:
                    bad.append(('%s/%s' % (sub, f), 'NO_EA'))
                elif 'latin' in concrete and 'ea' in concrete and 'cs' not in concrete:
                    bad.append(('%s/%s' % (sub, f), 'NO_CS'))
    if bad:
        print('\n✗ 复扫仍有 %d 处 run 级不齐：' % len(bad))
        for where, kind in bad[:20]:
            print('    %-28s %s' % (where, kind))
        sys.exit(3)

    print('\n✓ 复扫通过：run 级字体声明已全部齐整')
    print('  下一步：safe_repack.py 打包 → verify.py → render_preview.sh 目检')
    print('  ⚠ macOS 上字体差异看不出来，验证请用 audit_fonts.py 或像素比对')


if __name__ == '__main__':
    main()
