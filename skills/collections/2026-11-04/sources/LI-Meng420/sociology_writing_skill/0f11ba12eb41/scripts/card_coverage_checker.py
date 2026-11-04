"""
card_coverage_checker.py — 论点卡片素材消化率检测（程序化，不依赖 LLM）

用法:
  python card_coverage_checker.py --draft final_draft.md --cards knowledge_cards/
  python card_coverage_checker.py --draft final_draft.md --cards knowledge_cards/ --strict

功能:
  1. 解析每张论点卡片（arg_*.md）中的支撑文献条目
  2. 从正文中提取所有引文（括注 + 叙述型）
  3. 计算每张卡片的文献覆盖率（被正文实际引用的比例）
  4. 报告全局覆盖率和逐卡片覆盖率
  5. --strict 模式下覆盖率 < 70% exit 1

退出码:
  0 = 通过 / 仅警告
  1 = --strict 模式下覆盖率不达标
"""

import re
import os
import sys
import argparse
import glob


# ═══════════════════════════════════════════════
# 论点卡片解析
# ═══════════════════════════════════════════════

# 匹配卡片中的文献引用，提取第一作者和年份
# 支持格式：
#   - 中文：陈云松、范晓光（2016）  或  陈云松,范晓光,2016
#   - 英文：Day & Fiske（2017）  或  Benabou & Ok（2001）
#   - 表格中：| 1 | Benabou & Ok（2001）| 说明 |
#   - 支撑文献列表：  - 查尔斯·泰勒（2014）：说明

_CN_AUTHOR_YEAR = re.compile(
    r'([\u4e00-\u9fff·]+(?:[、,，]\s*[\u4e00-\u9fff·]+)*)'  # 中文作者（顿号或逗号分隔）
    r'[（(]\s*(\d{4}(?:\s*[,，]\s*\d{4})*)\s*[）)]'           # （年份）
)

_EN_AUTHOR_YEAR = re.compile(
    r'([A-Z][a-zA-Za-z\'\-]+(?:\s*(?:&|,|and|et\s+al\.?)\s*[A-Z][a-zA-Za-z\'\-]+)*)'
    r'[（(]\s*(\d{4}(?:\s*[,，]\s*\d{4})*)\s*[）)]'
)

# 表格行中 引文列的提取
_TABLE_CITE = re.compile(
    r'\|\s*\d+\s*\|\s*'  # | # |
    r'(.+?)\s*\|'         # 引文内容
)


def _first_author(author_str):
    """提取第一作者。"""
    author_str = author_str.strip()
    # 中文作者：用顿号或逗号分隔
    for sep in ['、', ',', '，', '&', ' and ']:
        if sep in author_str:
            return author_str.split(sep)[0].strip()
    return author_str


def _normalize_key(first_author, year):
    """生成归一化的引文匹配键：(第一作者, 年份)。"""
    # 去掉空格和标点差异
    author = first_author.strip().rstrip('等')
    # 去掉"et al."
    author = re.sub(r'\s*et\s+al\.?\s*$', '', author, flags=re.IGNORECASE)
    return (author, str(year).strip())


def parse_card_citations(card_path):
    """
    从一张论点卡片文件中提取所有支撑文献。
    返回: [{'first_author': str, 'year': str, 'key': (author, year), 'raw': str}, ...]
    """
    with open(card_path, 'r', encoding='utf-8') as f:
        content = f.read()

    citations = []
    seen_keys = set()

    # 1. 提取中文作者（年份）
    for m in _CN_AUTHOR_YEAR.finditer(content):
        author_str, year_str = m.group(1), m.group(2)
        first_a = _first_author(author_str)
        for y in re.split(r'[,，]\s*', year_str):
            key = _normalize_key(first_a, y)
            if key not in seen_keys:
                seen_keys.add(key)
                citations.append({
                    'first_author': key[0],
                    'year': key[1],
                    'key': key,
                    'raw': m.group(0),
                })

    # 2. 提取英文 Author（Year）
    for m in _EN_AUTHOR_YEAR.finditer(content):
        author_str, year_str = m.group(1), m.group(2)
        first_a = _first_author(author_str)
        for y in re.split(r'[,，]\s*', year_str):
            key = _normalize_key(first_a, y)
            if key not in seen_keys:
                seen_keys.add(key)
                citations.append({
                    'first_author': key[0],
                    'year': key[1],
                    'key': key,
                    'raw': m.group(0),
                })

    return citations


# ═══════════════════════════════════════════════
# 正文引文提取
# ═══════════════════════════════════════════════

_PARENTHETICAL = re.compile(r'[（(]([^）)]*?\d{4}[a-z]?[^）)]*?)[）)]')
_NARRATIVE_CN = re.compile(
    r'([\u4e00-\u9fff·]+(?:[、,，][\u4e00-\u9fff·]+)*)'
    r'(?:等)?'
    r'[（(]\s*(\d{4})\s*[）)]'
)
_NARRATIVE_EN = re.compile(
    r'([A-Z][a-zA-Z\'\-]+(?:\s*(?:&|,|and|et\s+al\.?)\s*[A-Z][a-zA-Z\'\-]+)*)'
    r'(?:\s*et\s+al\.?)?'
    r'\s*[（(]\s*(\d{4})\s*[）)]'
)


def _split_body(md_text):
    """提取正文（去掉参考文献区和标题行）。"""
    body_lines = []
    ref_started = False
    for line in md_text.split('\n'):
        stripped = line.strip()
        if re.match(r'^#{0,3}\s*参考文献', stripped):
            ref_started = True
        if not ref_started:
            body_lines.append(line)
    return '\n'.join(body_lines)


def extract_draft_citations(draft_path):
    """
    从正文中提取所有引文。
    返回: set of (first_author, year) keys
    """
    with open(draft_path, 'r', encoding='utf-8') as f:
        content = f.read()

    body = _split_body(content)
    keys = set()

    # 括注引文
    for m in _PARENTHETICAL.finditer(body):
        block = m.group(1)
        # 分号分隔多条引文
        parts = re.split(r'[;；]', block)
        for part in parts:
            part = part.strip()
            # 提取中文引文
            cn_m = re.match(
                r'([\u4e00-\u9fff·]+(?:[、,，\s]*[\u4e00-\u9fff·]+)*)'
                r'(?:等)?\s*[,，]\s*(\d{4})',
                part
            )
            if cn_m:
                fa = _first_author(cn_m.group(1))
                for y in re.findall(r'\d{4}', part):
                    keys.add(_normalize_key(fa, y))
                continue
            # 提取英文引文
            en_m = re.match(
                r'([A-Z][a-zA-Z\'\-]+(?:\s*(?:&|,|and|et\s+al\.?)\s*[A-Z][a-zA-Z\'\-]+)*)'
                r'(?:\s*et\s+al\.?)?\s*[,，]\s*(\d{4})',
                part
            )
            if en_m:
                fa = _first_author(en_m.group(1))
                for y in re.findall(r'\d{4}', part):
                    keys.add(_normalize_key(fa, y))

    # 叙述型中文
    for m in _NARRATIVE_CN.finditer(body):
        fa = _first_author(m.group(1))
        keys.add(_normalize_key(fa, m.group(2)))

    # 叙述型英文
    for m in _NARRATIVE_EN.finditer(body):
        fa = _first_author(m.group(1))
        keys.add(_normalize_key(fa, m.group(2)))

    return keys


# ═══════════════════════════════════════════════
# 覆盖率计算
# ═══════════════════════════════════════════════

def compute_coverage(card_citations, draft_keys):
    """
    计算一张卡片的文献覆盖率。
    返回: {'total': int, 'covered': int, 'rate': float, 'missing': [...]}
    """
    total = len(card_citations)
    if total == 0:
        return {'total': 0, 'covered': 0, 'rate': 1.0, 'missing': []}

    covered = 0
    missing = []

    for cite in card_citations:
        if cite['key'] in draft_keys:
            covered += 1
        else:
            missing.append(f"{cite['first_author']}({cite['year']})")

    return {
        'total': total,
        'covered': covered,
        'rate': covered / total if total > 0 else 1.0,
        'missing': missing,
    }


# ═══════════════════════════════════════════════
# 主流程
# ═══════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(description='论点卡片素材消化率检测')
    parser.add_argument('--draft', required=True, help='final_draft.md 路径')
    parser.add_argument('--cards', required=True, help='knowledge_cards/ 目录路径')
    parser.add_argument('--strict', action='store_true',
                        help='严格模式：全局覆盖率 < 70%% 则 exit 1')
    args = parser.parse_args()

    # 检查文件存在
    if not os.path.isfile(args.draft):
        print(f"❌ 文稿不存在: {args.draft}")
        sys.exit(1)
    if not os.path.isdir(args.cards):
        print(f"❌ 卡片目录不存在: {args.cards}")
        sys.exit(1)

    # 查找所有卡片文件
    card_files = sorted(glob.glob(os.path.join(args.cards, 'arg_*.md')))
    if not card_files:
        print(f"⚠️  未找到 arg_*.md 卡片文件: {args.cards}")
        sys.exit(0)

    # 提取正文引文
    draft_keys = extract_draft_citations(args.draft)
    print(f"\n📄 正文引文提取: 共 {len(draft_keys)} 条唯一引文\n")

    # 逐卡片分析
    print("=" * 60)
    print("论点卡片素材消化率报告")
    print("=" * 60)

    global_total = 0
    global_covered = 0
    has_warning = False

    for card_path in card_files:
        card_name = os.path.basename(card_path)
        card_cites = parse_card_citations(card_path)
        result = compute_coverage(card_cites, draft_keys)

        global_total += result['total']
        global_covered += result['covered']

        # 状态图标
        if result['rate'] >= 0.85:
            icon = '✅'
        elif result['rate'] >= 0.70:
            icon = '🟡'
        else:
            icon = '🔴'
            has_warning = True

        print(f"\n{icon} {card_name}: {result['covered']}/{result['total']} "
              f"({result['rate']:.0%})")

        if result['missing']:
            print(f"   未覆盖文献:")
            for m in result['missing']:
                print(f"     - {m}")

    # 全局汇总
    global_rate = global_covered / global_total if global_total > 0 else 1.0
    print("\n" + "=" * 60)
    if global_rate >= 0.85:
        icon = '✅'
    elif global_rate >= 0.70:
        icon = '🟡'
    else:
        icon = '🔴'

    print(f"{icon} 全局覆盖率: {global_covered}/{global_total} ({global_rate:.0%})")
    print("=" * 60)

    # 严格模式退出
    if args.strict and global_rate < 0.70:
        print("\n🔴 严格模式：全局覆盖率 < 70%，未通过！")
        print("   请打开论点卡片，逐条展开「支撑文献及核心贡献」中的素材。")
        sys.exit(1)
    elif global_rate < 0.70:
        print("\n⚠️  全局覆盖率偏低（< 70%），建议检查论点卡片素材是否充分利用。")

    print()


if __name__ == "__main__":
    main()
