"""
aggregation_checker.py — 论证质量指标自动检测（程序化，不依赖 LLM）

用法:
  python aggregation_checker.py --draft final_draft.md
  python aggregation_checker.py --draft final_draft.md --stage 3   # 阶段3自检
  python aggregation_checker.py --draft final_draft.md --stage 5   # 阶段5终检+AI痕迹检测
  python aggregation_checker.py --draft final_draft.md --stage 3 --expected-chars 2500

检测指标:
  1. 论点聚合式引文占比 — 分级制（硬性下限 + 软性达标）
  2. 叙述型引文密度（"作者（年份）认为/发现/指出"模式 / 千字数）
  3. P1-P5 违规扫描（连续叙述型开头、逐篇介绍等）
  4. AI痕迹检测（仅 --stage 5）：破折号密度、引号密度、"不仅…而且"、禁用英文词
  5. 字数检查（--expected-chars 时启用，<85% 硬性不通过）
  6. 段落深度检查（短段占比警告）

无外部依赖，仅使用 Python 标准库。"""

import re
import sys
import json
import argparse
from pathlib import Path


# ═══════════════════════════════════════════════
# 文本预处理
# ═══════════════════════════════════════════════

def _split_body(md_text):
    """提取正文（去掉参考文献区和标题行）。"""
    patterns = [
        r'^#{1,3}\s*参考文献\s*[:：]?\s*$',
        r'^参考文献\s*[:：]?\s*$',
        r'^\*\*参考文献[:：]?\*\*',
    ]
    for pattern in patterns:
        match = re.search(pattern, md_text, re.MULTILINE)
        if match:
            return md_text[:match.start()].strip()
    return md_text.strip()


def _extract_paragraphs(body):
    """按空行分段，跳过标题和过短段落。"""
    paragraphs = []
    for block in re.split(r'\n\s*\n', body):
        block = block.strip()
        if not block or re.match(r'^#{1,6}\s', block):
            continue
        clean = re.sub(r'\s+', '', block)
        if len(clean) < 30:
            continue
        paragraphs.append(block)
    return paragraphs


def _char_count(text):
    """统计中文字符 + 英文单词数（近似千字数计算基础）。"""
    cn = len(re.findall(r'[\u4e00-\u9fff]', text))
    en_words = len(re.findall(r'[a-zA-Z]+', text))
    return cn + en_words


# ═══════════════════════════════════════════════
# 指标5：字数检查
# ═══════════════════════════════════════════════

def check_word_count(body, expected_chars):
    """检查正文字数是否达到预期。
    返回: {actual, expected, ratio, hard_ok (<85% fail), soft_ok (<95% warn)}
    """
    actual = _char_count(body)
    ratio = actual / expected_chars if expected_chars > 0 else 1.0
    return {
        'actual': actual,
        'expected': expected_chars,
        'ratio': ratio,
        'hard_ok': ratio >= 0.85,
        'soft_ok': ratio >= 0.95,
    }


# ═══════════════════════════════════════════════
# 指标6：段落深度检查
# ═══════════════════════════════════════════════

def check_paragraph_depth(paragraphs):
    """检查段落是否充分展开。短段(<300字)占比>30%警告。"""
    if not paragraphs:
        return {'total': 0, 'short_count': 0, 'short_ratio': 0.0, 'ok': True}
    short_count = 0
    details = []
    for i, para in enumerate(paragraphs, 1):
        cc = _char_count(para)
        if cc < 300:
            short_count += 1
            details.append((i, cc))
    short_ratio = short_count / len(paragraphs)
    return {
        'total': len(paragraphs),
        'short_count': short_count,
        'short_ratio': short_ratio,
        'ok': short_ratio <= 0.30,
        'details': details,
    }


# ═══════════════════════════════════════════════
# 指标7：论证深度检测（罗列型 vs 论证型段落）
# ═══════════════════════════════════════════════

def check_argument_depth(paragraphs):
    """
    检测段落是否为"罗列型"而非"论证型"。
    判定规则：
    - 引文括注占段落字数比例 > 40%（引文堆砌）
    - 且段落总字数 < 400 字（未充分展开）
    → 标记为"罗列型段落"

    同时检查段落中是否包含"理论评价"标记（即对文献的主动评价/辨析/对话），
    通过以下关键词检测：然而、但是、不同于、值得注意的是、局限在于、
    与此相对、进一步、需要指出、这一视角、区别于等。

    返回:
      {
        'total': int,
        'listing_count': int,  # 罗列型段落数
        'no_eval_count': int,  # 无理论评价的段落数
        'listing_ratio': float,
        'ok': bool,  # 罗列型占比 <= 25%
        'details': [...]
      }
    """
    if not paragraphs:
        return {'total': 0, 'listing_count': 0, 'no_eval_count': 0,
                'listing_ratio': 0.0, 'ok': True, 'details': []}

    # 引文括注正则
    cite_block_pat = re.compile(r'[（(][^）)]*?\d{4}[a-z]?[^）)]*?[）)]')

    # 理论评价标记词
    eval_markers = [
        '然而', '但是', '不同于', '值得注意', '局限在于', '与此相对',
        '进一步', '需要指出', '这一视角', '区别于', '不足之处',
        '遗憾的是', '尽管如此', '相较而言', '批评', '忽视了',
        '未能解释', '有待商榷', '本文认为', '笔者认为',
        '既不同于', '也不等同于', '核心区别', '概念张力',
    ]

    listing_count = 0
    no_eval_count = 0
    details = []

    for i, para in enumerate(paragraphs, 1):
        para_chars = _char_count(para)
        if para_chars < 50:
            continue

        # 计算引文括注占比
        cite_blocks = cite_block_pat.findall(para)
        cite_chars = sum(_char_count(cb) for cb in cite_blocks)
        cite_ratio = cite_chars / para_chars if para_chars > 0 else 0

        # 检查是否含理论评价
        has_eval = any(marker in para for marker in eval_markers)

        is_listing = cite_ratio > 0.40 and para_chars < 400
        if is_listing:
            listing_count += 1
            details.append({
                'para': i,
                'type': 'listing',
                'chars': para_chars,
                'cite_ratio': cite_ratio,
                'has_eval': has_eval,
                'preview': para[:60].replace('\n', ' ') + '…',
            })

        if not has_eval and para_chars >= 100 and cite_blocks:
            no_eval_count += 1

    listing_ratio = listing_count / len(paragraphs) if paragraphs else 0
    return {
        'total': len(paragraphs),
        'listing_count': listing_count,
        'no_eval_count': no_eval_count,
        'listing_ratio': listing_ratio,
        'ok': listing_ratio <= 0.25,
        'details': details,
    }


# ═══════════════════════════════════════════════
# 指标1：论点聚合式引文占比
# ═══════════════════════════════════════════════

def check_aggregation_rate(body):
    """
    统计句末括注中含≥2篇引文的括注数 / 全文引文括注总数。
    括注定义：（…年份…）或 (…年份…)，内含分号分隔多篇。
    """
    # 匹配所有包含年份的括注块
    block_pat = re.compile(r'[（(]([^）)]*?\d{4}[a-z]?[^）)]*?)[）)]')

    total_blocks = 0
    aggregated_blocks = 0
    details = []

    for match in block_pat.finditer(body):
        block = match.group(1)
        # 按分号计数引文条数
        parts = [p.strip() for p in re.split(r'[;；]', block) if re.search(r'\d{4}', p)]
        if not parts:
            continue

        total_blocks += 1
        count = len(parts)
        if count >= 2:
            aggregated_blocks += 1
            details.append(('聚合', count, match.group(0)[:60]))
        else:
            details.append(('单篇', count, match.group(0)[:60]))

    rate = aggregated_blocks / total_blocks if total_blocks > 0 else 0.0
    return {
        'total_blocks': total_blocks,
        'aggregated_blocks': aggregated_blocks,
        'rate': rate,
        'details': details,
    }


# ═══════════════════════════════════════════════
# 指标2：叙述型引文密度
# ═══════════════════════════════════════════════

def check_narrative_density(body):
    """
    统计"作者（年份）认为/发现/指出…"模式出现次数 / 千字数。
    """
    # 中文叙述型模式
    cn_pat = re.compile(
        r'[\u4e00-\u9fff]{2,6}[（(]\d{4}[a-z]?[）)]\s*'
        r'(?:认为|发现|指出|提出|强调|论证|揭示|主张|阐释|表明|证实|证明|观察到|注意到|的研究)'
    )
    # 英文叙述型模式
    en_pat = re.compile(
        r'[A-Z][a-z]+(?:\s+(?:and|&)\s+[A-Z][a-z]+)?'
        r'\s*[（(]\d{4}[a-z]?[）)]\s*'
        r'(?:argue|found|suggest|propose|show|demonstrate|note|observe|contend|claim)',
        re.IGNORECASE
    )

    cn_matches = list(cn_pat.finditer(body))
    en_matches = list(en_pat.finditer(body))
    total = len(cn_matches) + len(en_matches)

    char_total = _char_count(body)
    per_1k = total / (char_total / 1000) if char_total > 0 else 0.0

    return {
        'count': total,
        'cn_count': len(cn_matches),
        'en_count': len(en_matches),
        'char_total': char_total,
        'per_1k': per_1k,
        'examples': [m.group(0)[:50] for m in (cn_matches + en_matches)[:5]],
    }


# ═══════════════════════════════════════════════
# 指标3：P1-P5 违规扫描
# ═══════════════════════════════════════════════

def check_p_violations(paragraphs):
    """
    扫描 P1-P5 违规：
    - P1: 连续2句以上以"作者（年份）"开头
    - P2: 连续3句逐篇介绍不同文献发现
    - P4: 段首不是论点，而是"某某（年份）认为…"
    """
    violations = []

    # P4 段首检测模式
    p4_pat = re.compile(
        r'^[\u4e00-\u9fff]{2,6}[（(]\d{4}[a-z]?[）)]'
        r'|^[A-Z][a-z]+(?:\s+(?:and|&)\s+[A-Z][a-z]+)?\s*[（(]\d{4}'
    )

    # P1/P2 句首叙述型模式
    sent_narrative_pat = re.compile(
        r'^[\u4e00-\u9fff]{2,6}[（(]\d{4}[a-z]?[）)]'
        r'|^[A-Z][a-z]+(?:\s+(?:and|&)\s+[A-Z][a-z]+)?\s*[（(]\d{4}'
    )

    for idx, para in enumerate(paragraphs, 1):
        # P4：段首检测
        first_line = para.strip().split('\n')[0].strip()
        if p4_pat.match(first_line):
            violations.append({
                'type': 'P4',
                'paragraph': idx,
                'detail': f'段首以叙述型引文开头：{first_line[:50]}…',
            })

        # P1/P2：拆句逐句检测
        sentences = re.split(r'[。！？\n]', para)
        sentences = [s.strip() for s in sentences if s.strip()]

        streak = 0
        for sent in sentences:
            if sent_narrative_pat.match(sent):
                streak += 1
            else:
                if streak >= 2:
                    violations.append({
                        'type': 'P1' if streak == 2 else 'P2',
                        'paragraph': idx,
                        'detail': f'连续{streak}句以叙述型引文开头',
                    })
                streak = 0
        if streak >= 2:
            violations.append({
                'type': 'P1' if streak == 2 else 'P2',
                'paragraph': idx,
                'detail': f'连续{streak}句以叙述型引文开头',
            })

    return violations


# ═══════════════════════════════════════════════
# 指标4：AI痕迹检测（仅 --stage 5）
# ═══════════════════════════════════════════════

# 禁用英文词列表（来源：writing_style.md 第八节 + humanizer skill）
_BANNED_ENGLISH_WORDS = [
    'crucial', 'pivotal', 'profound', 'landscape', 'delve',
    'foster', 'underscore', 'highlighting', 'underscoring',
    'multifaceted', 'intricate', 'comprehensive', 'robust',
    'nuanced', 'paramount', 'transformative', 'leveraging',
]


def check_humanizer(body):
    """
    检测 AI 写作痕迹，返回各维度的数值和是否达标：
    - 破折号（——）密度：≤2个/千字
    - 引号密度：≤4对/千字
    - "不仅……而且/还"模式：≤1次/千字
    - 禁用英文词：0次
    - [新] 解释性冒号密度：≤3个/千字
    - [新] 冗余过渡词密度：≤2个/千字
    - [新] 破折号插入语密度：≤1.5个/千字
    """
    char_total = _char_count(body)
    per_1k = char_total / 1000 if char_total > 0 else 1  # 避免除零

    # ── 破折号（——）──
    em_dashes = len(re.findall(r'——', body))
    em_density = em_dashes / per_1k

    # ── 引号对（全角 \u201c\u201d 和 \u2018\u2019）──
    # 统计左引号出现次数作为"对"数
    quote_pairs = len(re.findall(r'[\u201c\u2018]', body))
    quote_density = quote_pairs / per_1k

    # ── "不仅……而且/还" 模式 ──
    bujin_pat = re.compile(r'不仅[^。！？]{0,40}(?:而且|还|也)')
    bujin_count = len(bujin_pat.findall(body))
    bujin_density = bujin_count / per_1k

    # ── 禁用英文词 ──
    banned_found = []
    body_lower = body.lower()
    for word in _BANNED_ENGLISH_WORDS:
        occurrences = len(re.findall(r'\b' + re.escape(word) + r'\b', body_lower))
        if occurrences > 0:
            banned_found.append((word, occurrences))
    banned_total = sum(c for _, c in banned_found)

    # ── [新] 解释性冒号密度 ──
    # 检测句中冒号（用于解释说明的"："),排除"注：""来源："等合理用法
    colon_all = len(re.findall(r'[：:]', body))
    # 减去合理用法：标题行（注：/来源：/关键词：等）
    colon_ok_uses = len(re.findall(
        r'(?:注|来源|数据来源|资料来源|关键词|提要|作者单位)[：:]', body
    ))
    colon_explain = max(0, colon_all - colon_ok_uses)
    colon_density = colon_explain / per_1k

    # ── [新] 冗余过渡词密度 ──
    # AI 常用的冗余连接词/过渡短语
    redundant_phrases = [
        '换言之', '在此意义上', '值得注意的是', '需要指出的是',
        '不难发现', '由此可见', '综上所述', '总而言之',
        '具体而言', '实际上', '事实上', '从某种意义上说',
        '毋庸置疑', '不言而喻', '显而易见',
    ]
    redundant_count = 0
    redundant_details = []
    for phrase in redundant_phrases:
        cnt = body.count(phrase)
        if cnt > 0:
            redundant_count += cnt
            redundant_details.append((phrase, cnt))
    redundant_density = redundant_count / per_1k

    # ── [新] 破折号插入语密度 ──
    # 检测"——解释内容——"或"——解释内容，"的插入语模式
    # 这种模式比单纯的破折号更具 AI 特征
    dash_insert_pat = re.compile(r'——[^——。！？]{4,60}(?:——|[，,])')
    dash_inserts = len(dash_insert_pat.findall(body))
    dash_insert_density = dash_inserts / per_1k

    return {
        'em_dashes': em_dashes,
        'em_density': em_density,
        'em_ok': em_density <= 2.0,
        'quote_pairs': quote_pairs,
        'quote_density': quote_density,
        'quote_ok': quote_density <= 4.0,
        'bujin_count': bujin_count,
        'bujin_density': bujin_density,
        'bujin_ok': bujin_density <= 1.0,
        'banned_total': banned_total,
        'banned_found': banned_found,
        'banned_ok': banned_total == 0,
        'colon_explain': colon_explain,
        'colon_density': colon_density,
        'colon_ok': colon_density <= 3.0,
        'redundant_count': redundant_count,
        'redundant_density': redundant_density,
        'redundant_details': redundant_details,
        'redundant_ok': redundant_density <= 2.0,
        'dash_inserts': dash_inserts,
        'dash_insert_density': dash_insert_density,
        'dash_insert_ok': dash_insert_density <= 1.5,
        'char_total': char_total,
    }


# ═══════════════════════════════════════════════
# 主流程
# ═══════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(description="论证质量指标自动检测")
    parser.add_argument("--draft", required=True, help="草稿/终稿 Markdown 文件路径")
    parser.add_argument("--stage", type=int, choices=[3, 5], default=5,
                        help="检测阶段：3=自检 5=终检+AI痕迹检测")
    parser.add_argument("--expected-chars", type=int, default=0,
                        help="预期字数（中文字+英文词），启用字数检查")
    parser.add_argument("--output", default=None, help="报告输出路径（默认 stdout）")
    parser.add_argument("--json", action="store_true", dest="json_mode",
                        help="输出结构化 JSON（供 LLM 程序化解析）")
    args = parser.parse_args()

    draft_path = Path(args.draft)
    if not draft_path.exists():
        print(f"错误: 文件不存在: {draft_path}")
        sys.exit(1)

    md_text = draft_path.read_text(encoding="utf-8")
    body = _split_body(md_text)
    paragraphs = _extract_paragraphs(body)

    # 聚合率分级阈值
    hard_threshold = 0.50 if args.stage == 3 else 0.55
    soft_threshold = 0.60 if args.stage == 3 else 0.70
    narrative_limit = 2.0  # ≤2次/千字

    # ── 运行检测 ──
    agg = check_aggregation_rate(body)
    nar = check_narrative_density(body)
    pviol = check_p_violations(paragraphs)
    depth = check_paragraph_depth(paragraphs)
    arg_depth = check_argument_depth(paragraphs)

    # 字数检查（仅当指定时）
    wc = None
    if args.expected_chars > 0:
        wc = check_word_count(body, args.expected_chars)

    # ── 硬性/软性判断 ──
    hard_fails = []
    soft_warns = []

    # 聚合率 — 分级制
    agg_hard_ok = agg['rate'] >= hard_threshold
    agg_soft_ok = agg['rate'] >= soft_threshold
    if not agg_hard_ok:
        hard_fails.append(f"聚合率 {agg['rate']:.0%}<{hard_threshold:.0%}")
    elif not agg_soft_ok:
        soft_warns.append(f"聚合率 {agg['rate']:.0%}（达硬性下限{hard_threshold:.0%}，未达理想{soft_threshold:.0%}）")

    # 叙述型密度 — 硬性
    nar_ok = nar['per_1k'] <= narrative_limit
    if not nar_ok:
        hard_fails.append(f"叙述密度 {nar['per_1k']:.1f}>{narrative_limit:.0f}")

    # P违规 — 硬性
    if pviol:
        hard_fails.append(f"{len(pviol)} 处 P 违规")

    # 段落深度 — 软性
    if not depth['ok']:
        soft_warns.append(f"短段占比 {depth['short_ratio']:.0%}（{depth['short_count']}/{depth['total']}段<300字）")

    # 论证深度 — 软性（罗列型段落占比 > 25% 警告）
    if not arg_depth['ok']:
        soft_warns.append(f"罗列型段落占比 {arg_depth['listing_ratio']:.0%}（{arg_depth['listing_count']}/{arg_depth['total']}段为引文堆砌）")
    if arg_depth['no_eval_count'] > len(paragraphs) * 0.4:
        soft_warns.append(f"无理论评价段落 {arg_depth['no_eval_count']}/{arg_depth['total']}段，建议增加辨析评价")

    # 字数 — 硬性85%/软性95%
    if wc:
        if not wc['hard_ok']:
            hard_fails.append(f"字数 {wc['actual']}<预期{wc['expected']}的85%（{wc['ratio']:.0%}）")
        elif not wc['soft_ok']:
            soft_warns.append(f"字数 {wc['actual']}（{wc['ratio']:.0%}，未达95%）")

    # ── 输出报告 ──
    rpt = []
    stage_label = f"阶段{args.stage}{'自检' if args.stage == 3 else '终检'}"
    rpt.append("=" * 60)
    rpt.append(f"论证质量检测报告（{stage_label}）")
    rpt.append("=" * 60)
    char_total = _char_count(body)
    rpt.append(f"\n正文段落: {len(paragraphs)} | 字数: ~{char_total} 字")
    if wc:
        rpt.append(f"   预期: {wc['expected']} 字 | 达成率: {wc['ratio']:.0%}")
    rpt.append("")

    # 聚合率
    if agg_hard_ok and agg_soft_ok:
        agg_icon = "V"
    elif agg_hard_ok:
        agg_icon = "!"
    else:
        agg_icon = "X"
    rpt.append(f"[{agg_icon}] 聚合引文占比: {agg['rate']:.0%} "
               f"(硬性>={hard_threshold:.0%}, 理想>={soft_threshold:.0%})")
    rpt.append(f"    聚合括注: {agg['aggregated_blocks']}/{agg['total_blocks']}")

    # 叙述型密度
    nar_icon = 'V' if nar_ok else 'X'
    rpt.append(f"\n[{nar_icon}] 叙述型引文密度: {nar['per_1k']:.1f}次/千字 "
               f"({'达标' if nar_ok else '超标'}，上限 {narrative_limit:.0f}次/千字)")
    rpt.append(f"    共 {nar['count']} 次（中文 {nar['cn_count']}，英文 {nar['en_count']}）")

    # P 违规
    if pviol:
        rpt.append(f"\n[X] P 规则违规: {len(pviol)} 处")
        for v in pviol[:10]:
            rpt.append(f"    {v['type']} - 段{v['paragraph']}: {v['detail']}")
    else:
        rpt.append(f"\n[V] P1-P5 无违规")

    # 段落深度
    depth_icon = 'V' if depth['ok'] else '!'
    rpt.append(f"\n[{depth_icon}] 段落深度: {depth['short_count']}/{depth['total']} 段<300字 "
               f"({depth['short_ratio']:.0%}，上限30%)")

    # 论证深度
    ad_icon = 'V' if arg_depth['ok'] else '!'
    rpt.append(f"\n[{ad_icon}] 论证深度: {arg_depth['listing_count']}/{arg_depth['total']} 段为罗列型 "
               f"({arg_depth['listing_ratio']:.0%}，上限25%)")
    rpt.append(f"    无理论评价段落: {arg_depth['no_eval_count']}/{arg_depth['total']}")
    if arg_depth['details']:
        for d in arg_depth['details'][:5]:
            rpt.append(f"    ⚠ 段{d['para']}: {d['chars']}字, 引文占比{d['cite_ratio']:.0%} — {d['preview']}")

    # 字数
    if wc:
        if wc['hard_ok'] and wc['soft_ok']:
            wc_icon = 'V'
        elif wc['hard_ok']:
            wc_icon = '!'
        else:
            wc_icon = 'X'
        rpt.append(f"\n[{wc_icon}] 字数检查: {wc['actual']}/{wc['expected']} ({wc['ratio']:.0%})")

    # AI痕迹检测（仅 --stage 5）
    if args.stage == 5:
        hum = check_humanizer(body)

        rpt.append(f"\n{'─' * 40}")
        rpt.append(f"AI痕迹检测（阶段5专项）")
        rpt.append(f"{'─' * 40}")

        # 破折号 — 硬性
        em_icon = 'V' if hum['em_ok'] else 'X'
        rpt.append(f"[{em_icon}] 破折号密度: {hum['em_density']:.1f}/千字 "
                   f"(上限 2) [{hum['em_dashes']}个]")
        if not hum['em_ok']:
            hard_fails.append(f"破折号密度 {hum['em_density']:.1f}>2")

        # 引号 — 硬性
        qt_icon = 'V' if hum['quote_ok'] else 'X'
        rpt.append(f"[{qt_icon}] 引号密度: {hum['quote_density']:.1f}/千字 "
                   f"(上限 4) [{hum['quote_pairs']}对]")
        if not hum['quote_ok']:
            hard_fails.append(f"引号密度 {hum['quote_density']:.1f}>4")

        # 不仅…而且 — 软性
        bj_icon = 'V' if hum['bujin_ok'] else '!'
        rpt.append(f"[{bj_icon}] \"不仅…而且\": {hum['bujin_density']:.1f}/千字 "
                   f"(上限 1) [{hum['bujin_count']}次]")
        if not hum['bujin_ok']:
            soft_warns.append(f"\"不仅…而且\"密度 {hum['bujin_density']:.1f}>1")

        # 禁用英文词 — 硬性
        bw_icon = 'V' if hum['banned_ok'] else 'X'
        if hum['banned_found']:
            words_str = ', '.join(f"{w}x{c}" for w, c in hum['banned_found'])
            rpt.append(f"[{bw_icon}] 禁用英文词: {hum['banned_total']}个 ({words_str})")
            hard_fails.append(f"禁用英文词 {hum['banned_total']}个")
        else:
            rpt.append(f"[{bw_icon}] 禁用英文词: 0个")

        # 冒号密度 — 软性
        cl_icon = 'V' if hum['colon_ok'] else '!'
        rpt.append(f"[{cl_icon}] 解释性冒号密度: {hum['colon_density']:.1f}/千字 "
                   f"(上限 3) [{hum['colon_explain']}个]")
        if not hum['colon_ok']:
            soft_warns.append(f"冒号密度 {hum['colon_density']:.1f}>3")

        # 冗余过渡词 — 软性
        rd_icon = 'V' if hum['redundant_ok'] else '!'
        rpt.append(f"[{rd_icon}] 冗余过渡词密度: {hum['redundant_density']:.1f}/千字 "
                   f"(上限 2) [{hum['redundant_count']}个]")
        if hum['redundant_details']:
            words_str = ', '.join(f"{w}x{c}" for w, c in hum['redundant_details'])
            rpt.append(f"    涉及: {words_str}")
        if not hum['redundant_ok']:
            soft_warns.append(f"冗余过渡词 {hum['redundant_density']:.1f}>2")

        # 破折号插入语 — 软性
        di_icon = 'V' if hum['dash_insert_ok'] else '!'
        rpt.append(f"[{di_icon}] 破折号插入语: {hum['dash_insert_density']:.1f}/千字 "
                   f"(上限 1.5) [{hum['dash_inserts']}个]")
        if not hum['dash_insert_ok']:
            soft_warns.append(f"破折号插入语 {hum['dash_insert_density']:.1f}>1.5")

    # ── JSON 输出模式 ──
    if args.json_mode:
        result = {
            'passed': not hard_fails,
            'hard_fails': hard_fails,
            'soft_warns': soft_warns,
            'stage': args.stage,
            'char_total': _char_count(body),
            'paragraphs': len(paragraphs),
            'aggregation': {
                'rate': round(agg['rate'], 3),
                'aggregated': agg['aggregated_blocks'],
                'total': agg['total_blocks'],
                'hard_threshold': hard_threshold,
                'soft_threshold': soft_threshold,
            },
            'narrative': {
                'per_1k': round(nar['per_1k'], 2),
                'count': nar['count'],
            },
            'p_violations': [{'type': v['type'], 'para': v['paragraph'], 'detail': v['detail']} for v in pviol],
            'depth': {
                'short_count': depth['short_count'],
                'total': depth['total'],
                'short_ratio': round(depth['short_ratio'], 3),
            },
        }
        if wc:
            result['word_count'] = {
                'actual': wc['actual'],
                'expected': wc['expected'],
                'ratio': round(wc['ratio'], 3),
            }
        if args.stage == 5:
            result['humanizer'] = {
                'em_dashes': hum['em_dashes'],
                'em_density': round(hum['em_density'], 2),
                'em_ok': hum['em_ok'],
                'quote_pairs': hum['quote_pairs'],
                'quote_density': round(hum['quote_density'], 2),
                'quote_ok': hum['quote_ok'],
                'bujin_count': hum['bujin_count'],
                'bujin_ok': hum['bujin_ok'],
                'banned_total': hum['banned_total'],
                'banned_ok': hum['banned_ok'],
                'colon_explain': hum['colon_explain'],
                'colon_density': round(hum['colon_density'], 2),
                'colon_ok': hum['colon_ok'],
                'redundant_count': hum['redundant_count'],
                'redundant_density': round(hum['redundant_density'], 2),
                'redundant_ok': hum['redundant_ok'],
                'dash_inserts': hum['dash_inserts'],
                'dash_insert_density': round(hum['dash_insert_density'], 2),
                'dash_insert_ok': hum['dash_insert_ok'],
            }
        json_text = json.dumps(result, ensure_ascii=False, indent=2)
        if args.output:
            with open(args.output, 'w', encoding='utf-8') as f:
                f.write(json_text)
        else:
            print(json_text)
        sys.exit(1 if hard_fails else 0)

    # ── 总结 ──
    rpt.append("\n" + "=" * 60)
    if hard_fails:
        rpt.append(f"FAIL {stage_label}未通过（硬性）: {'; '.join(hard_fails)}")
    if soft_warns:
        rpt.append(f"WARN 软性警告: {'; '.join(soft_warns)}")
    if not hard_fails and not soft_warns:
        rpt.append(f"PASS {stage_label}通过: 所有指标达标")
    elif not hard_fails:
        rpt.append(f"PASS {stage_label}通过（有警告）")
    rpt.append("=" * 60)

    report_text = "\n".join(rpt)

    if args.output:
        with open(args.output, 'w', encoding='utf-8') as f:
            f.write(report_text)
        print(f"报告已写入: {args.output}")
    else:
        print(report_text)

    sys.exit(1 if hard_fails else 0)


if __name__ == "__main__":
    main()
