#!/usr/bin/env python3
"""
check_notes_voice.py — 去 AI 味硬禁忌核验（写后扫描，D 域）

用途：扫一个 reveal deck 的所有 <aside class="notes">，对两条 grep 级硬禁忌报警，
      并对破折号做卫生提示。把 D-16 v2 的"脚本正则核过"固化为可复用 skill 资产。
输入：deck 的 index.html 路径（位置参数）。
输出：违规清单（按页号/块号），违规则 exit code 1，干净则 0。可机器接入 render-QA 闭环。

为什么这么设计（关键，别改坏——这是踩着成片这块 ground truth 调出来的）：
  最终成片（用户自写、已去 AI、已验收）是 ground truth。把它喂进来时，**唯一的硬违规
  必须为 0**，否则脚本就是在判用户自己批准的话违规——成片是经验事实，盖过"冒号/破折号
  都不许有"的理论洁癖。成片实测告诉我们：
    · 它的 <li> 大量以"label："起头（发表信息：/样本招募：/实验一：）——这是用户的
      **内容性枚举标签**，不是 AI 那种"方法很硬：""边界讲清楚："的**评价性修辞脚手架**。
      两者**无法用正则可靠区分**（都是"短词+冒号"）。所以 label:colon 只能当**人工复审
      提示**，绝不当硬门——否则必然误杀成片的枚举散文。
    · 它含 16 个破折号、一处定义性的"并非指…而是"、三处用户签名的"不只是…而是"。

  据此分两档：
    [硬门 · exit 1] 只有一条：**"不是…而是"族否定式排比**（用户明令"千万不要用"）。
       且排除两类**非排比**用法：① 更软的"不只是/不仅…而是"（用户签名表达）；
       ② 定义性的"并非指 X，而是 Y"（解释某词不指 X 而指 Y，不是修辞排比）。
       成片实测：此硬门 0 命中。
    [软提示 · 不影响 exit] label:colon 高密度 + 破折号计数。给人看、辅助 path-A 审稿，
       **不作判罚**。path-A 的 AI 生成稿若想严管，用 --strict 把软提示升级为违规。

  一句话：**默认模式下，成片喂进来必须 exit 0、零硬违规**——这是本脚本的回归基线。

用法：
  python check_notes_voice.py path/to/index.html             # 默认：唯一硬门=否定式排比
  python check_notes_voice.py path/to/index.html --strict     # 审 path-A AI 稿：软提示升级为违规
  python check_notes_voice.py path/to/index.html --label-density 0.6   # 调 label:colon 提示阈值
"""
import argparse
import re
import sys

# —— 硬门：否定式排比"不是…而是"族（exit 1，配额 0）——
# 只锁排比式对比，窗口 ≤30 字防跨句误命中。两类非排比用法排除：
#   ① 更软构造"不只是/不仅…而是"（用户签名表达，成片 3 处）→ 负向先行断言挡掉；
#   ② 定义性"并非指 X，而是 Y"（解释某词不指 X 而指 Y，成片 1 处）→ "并非指"单独豁免。
NEG_PARALLEL = [
    (r'(?<!不只)(?<!不仅)不是[^。；！？\n]{0,30}而是', '不是…而是'),
    (r'(?<!指)(?<!指“)(?<!指")并非(?!指)[^。；！？\n]{0,30}而是', '并非…而是'),
    (r'不在[^。；！？\n]{0,30}而在',                   '不在…而在'),
    (r'不再是[^。；！？\n]{0,30}而是',                 '不再是…而是'),
    (r'与其说[^。；！？\n]{0,30}不如说',               '与其说…不如说'),
]

# —— 禁忌 2：label:colon 起头（短标签+冒号），按密度判定 ——
LABEL_COLON = re.compile(r'^[一-龥A-Za-z0-9]{1,8}[：:]')

DASH = re.compile(r'—|――|--')


def aside_blocks(html):
    """返回 [(块序号, 块原文)]，按文档顺序。块序号 ≈ 页序（一页一块时相等）。"""
    return list(enumerate(re.findall(r'<aside class="notes">.*?</aside>', html, re.S)))


def strip_tags(s):
    return re.sub(r'<[^>]+>', '', s).strip()


def direct_li_leads(block):
    """
    取本块每个 <li> 的"直接前导文本"（剥掉它内部嵌套的 ul 内容），并标记其冒号后是否紧跟嵌套 ul。
    返回 [(lead_text, introduces_nested_ul)]。
    用于 label:colon 密度判定——结构性引入（冒号后接 <ul>）不计入违规。
    """
    leads = []
    # 匹配每个 <li> 的开头到它的第一个 <ul> 或它的 </li>
    for m in re.finditer(r'<li>(.*?)(<ul>|</li>)', block, re.S):
        lead = strip_tags(m.group(1))
        introduces_nested = (m.group(2) == '<ul>')
        if lead:
            leads.append((lead, introduces_nested))
    return leads


def check_block(idx, block, label_density):
    """返回 (hard_violations, soft_hints)。hard 影响 exit code；soft 仅供人看。"""
    hard, soft = [], []
    text = strip_tags(block)

    # 硬门：否定式排比（唯一影响 exit code 的）
    for pat, name in NEG_PARALLEL:
        for hit in re.findall(pat, text):
            hard.append(f'[块{idx}] 否定式排比「{name}」：…{hit}…')

    # 软提示：label:colon 高密度（机器节奏的"嫌疑"，人工复审，不判罚）
    leads = direct_li_leads(block)
    countable = [t for (t, n) in leads if not n]  # 排除冒号后接嵌套 ul 的结构性引入
    if len(countable) >= 3:
        labeled = [t for t in countable if LABEL_COLON.match(t)]
        if labeled:
            density = len(labeled) / len(countable)
            if density >= label_density:
                soft.append(
                    f'[块{idx}] label:colon 高密度（{len(labeled)}/{len(countable)} 条，{density:.0%}）。'
                    f'人工判一下是 AI 评价性脚手架（"方法很硬：" 该改）还是用户内容性枚举'
                    f'（"样本招募：" 合法）。示例：{labeled[0][:18]}… | {labeled[1][:18]}…'
                )

    # 软提示：破折号计数（路径 B 用户原文合法；路径 A AI 稿宜清）
    dash_n = len(DASH.findall(text))
    if dash_n:
        soft.append(f'[块{idx}] 破折号 {dash_n} 处（路径 B 用户原文合法；路径 A 的 AI 稿建议清）')

    return hard, soft


def main():
    ap = argparse.ArgumentParser(description='扫 reveal deck 的 notes 跑去 AI 硬禁忌')
    ap.add_argument('html', help='deck 的 index.html')
    ap.add_argument('--label-density', type=float, default=0.6,
                    help='label:colon 软提示阈值（默认 0.6）；同级 bullet 中标签起头占比 ≥ 此值才提示')
    ap.add_argument('--strict', action='store_true',
                    help='审 path-A 的 AI 生成稿时用：把软提示（label:colon / 破折号）升级为违规、影响 exit。'
                         '路径 B（用户原文）不要开——会误杀用户合法口吻。')
    args = ap.parse_args()

    try:
        html = open(args.html, encoding='utf-8').read()
    except OSError as e:
        print(f'读不到文件：{e}', file=sys.stderr)
        sys.exit(2)

    blocks = aside_blocks(html)
    if not blocks:
        print('未找到任何 <aside class="notes"> 块。', file=sys.stderr)
        sys.exit(2)

    all_hard, all_soft = [], []
    for idx, block in blocks:
        h, s = check_block(idx, block, args.label_density)
        all_hard += h
        all_soft += s

    # --strict：软提示升级为硬违规（仅审 path-A AI 稿用）
    violations = all_hard + (all_soft if args.strict else [])
    hints = [] if args.strict else all_soft

    print(f'扫描 {len(blocks)} 个 notes 块。')
    if hints:
        print('\n— 软提示（不影响判定，人工参考）—')
        for n in hints:
            print('  ' + n)
    if violations:
        print(f'\n✗ {len(violations)} 处违规：')
        for v in violations:
            print('  ' + v)
        sys.exit(1)
    base = '硬门（否定式排比"不是…而是"）'
    extra = ' + 软提示（label:colon / 破折号）' if args.strict else ''
    print(f'\n✓ {base}{extra} 均 0 处违规。')
    sys.exit(0)


if __name__ == '__main__':
    main()
