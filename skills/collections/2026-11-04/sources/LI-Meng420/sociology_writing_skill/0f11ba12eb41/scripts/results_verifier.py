#!/usr/bin/env python3
"""
results_verifier.py — 数据→文本一致性核验脚本

功能：自动比对 final_draft.md 中嵌入的数值与 stata/parsed_results.json 中的数值，
     标记不一致项，生成核验报告。

用法：
    python results_verifier.py --draft final_draft.md --parsed stata/parsed_results.json --output reports/results_verification.md

退出码：
    0 — 全部通过（0个不一致）
    1 — 存在不一致
    2 — 输入文件错误
"""

import argparse
import json
import re
import sys
from pathlib import Path


def extract_numbers_from_draft(draft_path: Path) -> list[dict]:
    """
    从 Markdown 草稿中提取所有统计数值及其上下文。
    聚焦于：
    - 表格中的数值（回归系数、标准误、显著性等）
    - 正文中的统计报告（如 "系数为0.234"、"P<0.01"、"N=12345"）
    """
    text = draft_path.read_text(encoding='utf-8')
    results = []

    # 1. 提取正文中的统计报告
    # 匹配模式：系数为/等于 X.XXX、β=X.XXX、N=XXXXX 等
    stat_patterns = [
        # "系数为0.234" / "系数为-0.234" / "系数为0.234***"
        (r'系数[为是]?\s*(-?\d+\.?\d*)\s*(\*{1,3})?', 'coefficient_text'),
        # "β = 0.234" / "β=0.234"
        (r'[βb]\s*[=＝]\s*(-?\d+\.?\d*)', 'beta'),
        # "标准误为0.034" / "标准误 0.034" / "(0.034)"
        (r'标准误[为是]?\s*(-?\d+\.?\d*)', 'se_text'),
        # "N = 12345" / "N=12345" / "样本量为12345"
        (r'[Nn]\s*[=＝]\s*(\d[\d,]+)', 'sample_size'),
        (r'样本[量数][为是]\s*(\d[\d,]+)', 'sample_size'),
        # "R² = 0.234" / "R2=0.234"
        (r'[Rr][²2]\s*[=＝]\s*(-?\d+\.?\d*)', 'r_squared'),
        # "P < 0.01" / "P<0.05" / "p=0.003"
        (r'[Pp]\s*[<>＜＞=＝]\s*(\d+\.?\d*)', 'p_value'),
        # "显著性水平为0.01"
        (r'显著[性]?[水平]*[为在]\s*(\d+\.?\d*)', 'significance'),
        # "增加了X.X个百分点" / "提高了X.X%"
        (r'[增减提降][加少高低]了?\s*(-?\d+\.?\d*)\s*[个%％]?百?分?点?', 'effect_text'),
        # 表格行中括号里的数值 (标准误)
        (r'\((-?\d+\.\d{2,})\)', 'se_in_parens'),
    ]

    for pattern, num_type in stat_patterns:
        for m in re.finditer(pattern, text):
            # 获取上下文（前后50字符）
            start = max(0, m.start() - 50)
            end = min(len(text), m.end() + 50)
            context = text[start:end].replace('\n', ' ').strip()

            value_str = m.group(1).replace(',', '')
            try:
                value = float(value_str) if '.' in value_str else int(value_str)
            except ValueError:
                continue

            results.append({
                'value': value,
                'value_str': value_str,
                'type': num_type,
                'context': context,
                'position': m.start(),
            })

    # 2. 提取 Markdown 表格中的数值
    table_pattern = re.compile(r'^\|(.+)\|$', re.MULTILINE)
    table_rows = table_pattern.findall(text)
    for row_text in table_rows:
        cells = [c.strip() for c in row_text.split('|')]
        for cell in cells:
            # 跳过表头分隔行
            if re.match(r'^[-:]+$', cell):
                continue
            # 提取数值（含星号标记）
            for m in re.finditer(r'(-?\d+\.\d{2,})\s*(\*{1,3})?', cell):
                value = float(m.group(1))
                stars = m.group(2) or ''
                results.append({
                    'value': value,
                    'value_str': m.group(1),
                    'type': 'table_cell',
                    'stars': stars,
                    'context': f'表格单元格: {cell[:80]}',
                    'position': -1,
                })

    return results


def load_parsed_results(parsed_path: Path) -> dict:
    """加载 stata_parser.py 产出的结构化分析结果"""
    with open(parsed_path, 'r', encoding='utf-8') as f:
        return json.load(f)


def extract_reference_values(parsed: dict) -> list[dict]:
    """
    从 parsed_results.json 中提取所有参考数值。
    支持的结构：
    - descriptives[].variables[].{mean, sd, min, max, n}
    - regressions[].coefficients[].{coef, se, t, p, ci_lower, ci_upper}
    - regressions[].{n, r2, adj_r2}
    - vif_tests[].variables[].{vif, tolerance}
    """
    ref_values = []

    # 描述统计
    for desc in parsed.get('descriptives', []):
        for var in desc.get('variables', []):
            var_name = var.get('name', 'unknown')
            for field in ['mean', 'sd', 'min', 'max', 'n', 'count']:
                if field in var and var[field] is not None:
                    ref_values.append({
                        'value': var[field],
                        'source': f'descriptives.{var_name}.{field}',
                        'category': 'descriptive',
                    })

    # 回归结果
    for reg in parsed.get('regressions', []):
        model_name = reg.get('model', reg.get('command', 'unknown'))
        # 模型级指标
        for field in ['n', 'r2', 'adj_r2', 'pseudo_r2', 'f_stat', 'prob_f']:
            if field in reg and reg[field] is not None:
                ref_values.append({
                    'value': reg[field],
                    'source': f'regression.{model_name}.{field}',
                    'category': 'model_stat',
                })
        # 系数级指标
        for coef in reg.get('coefficients', []):
            coef_name = coef.get('name', 'unknown')
            for field in ['coef', 'se', 't', 'p', 'ci_lower', 'ci_upper', 'beta']:
                if field in coef and coef[field] is not None:
                    ref_values.append({
                        'value': coef[field],
                        'source': f'regression.{model_name}.{coef_name}.{field}',
                        'category': 'coefficient',
                    })

    # VIF 检验
    for vif_test in parsed.get('vif_tests', []):
        for var in vif_test.get('variables', []):
            var_name = var.get('name', 'unknown')
            for field in ['vif', 'tolerance', 'mean_vif']:
                if field in var and var[field] is not None:
                    ref_values.append({
                        'value': var[field],
                        'source': f'vif.{var_name}.{field}',
                        'category': 'diagnostic',
                    })

    return ref_values


def compare_values(draft_val: float, ref_val: float, tolerance: float = 0.0015) -> bool:
    """
    比较两个数值是否一致。
    容差策略：
    - 绝对误差 <= tolerance（覆盖四舍五入精度差异）
    - 或相对误差 <= 0.5%（覆盖大数值的精度差异）
    """
    abs_diff = abs(draft_val - ref_val)
    if abs_diff <= tolerance:
        return True
    if ref_val != 0 and abs_diff / abs(ref_val) <= 0.005:
        return True
    return False


def verify(draft_numbers: list[dict], ref_values: list[dict]) -> list[dict]:
    """
    对草稿中的每个数值，在参考值中寻找最佳匹配。
    返回匹配结果列表。
    """
    results = []

    for dn in draft_numbers:
        best_match = None
        best_diff = float('inf')

        for rv in ref_values:
            if compare_values(dn['value'], rv['value']):
                diff = abs(dn['value'] - rv['value'])
                if diff < best_diff:
                    best_diff = diff
                    best_match = rv

        results.append({
            'draft_value': dn['value'],
            'draft_str': dn['value_str'],
            'draft_type': dn['type'],
            'draft_context': dn['context'],
            'matched': best_match is not None,
            'ref_source': best_match['source'] if best_match else None,
            'ref_value': best_match['value'] if best_match else None,
            'diff': best_diff if best_match else None,
        })

    return results


def generate_report(results: list[dict], output_path: Path):
    """生成核验报告"""
    matched = [r for r in results if r['matched']]
    unmatched = [r for r in results if not r['matched']]

    lines = []
    lines.append('# 数据→文本一致性核验报告\n')
    lines.append(f'**核验时间**：自动生成\n')
    lines.append(f'**总数值数**：{len(results)}\n')
    lines.append(f'**匹配成功**：{len(matched)} ✅\n')
    lines.append(f'**未匹配**：{len(unmatched)} {"🔴" if unmatched else "✅"}\n')
    lines.append('')

    if not unmatched:
        lines.append('## 🎉 核验通过：0 个不一致\n')
        lines.append('所有正文数值均在 `parsed_results.json` 中找到匹配。\n')
    else:
        lines.append('## 🔴 发现不一致\n')
        lines.append('以下数值在 `parsed_results.json` 中**未找到匹配**，请逐一核查：\n')
        lines.append('| # | 正文数值 | 类型 | 上下文 |')
        lines.append('|---|---------|------|--------|')
        for i, r in enumerate(unmatched, 1):
            ctx = r['draft_context'][:60].replace('|', '\\|')
            lines.append(f'| {i} | `{r["draft_str"]}` | {r["draft_type"]} | {ctx} |')
        lines.append('')
        lines.append('> [!CAUTION]')
        lines.append('> 以上数值可能是：(1) 正文中计算或表述偏差 (2) parsed_results.json 未覆盖的来源')
        lines.append('> (3) 引用了其他原始数据。请逐项确认并修正。')
        lines.append('')

    if matched:
        lines.append('## ✅ 匹配成功的数值（抽查参考）\n')
        # 只展示前20条
        show_n = min(20, len(matched))
        lines.append(f'展示前 {show_n} 条（共 {len(matched)} 条匹配）：\n')
        lines.append('| 正文值 | 参考源 | 参考值 | 差值 |')
        lines.append('|--------|--------|--------|------|')
        for r in matched[:show_n]:
            diff_str = f'{r["diff"]:.6f}' if r['diff'] and r['diff'] > 0 else '完全一致'
            lines.append(f'| `{r["draft_str"]}` | {r["ref_source"]} | {r["ref_value"]} | {diff_str} |')

    report_text = '\n'.join(lines)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(report_text, encoding='utf-8')
    return len(unmatched)


def main():
    parser = argparse.ArgumentParser(
        description='数据→文本一致性核验：比对正文数值与 Stata 解析结果'
    )
    parser.add_argument('--draft', required=True, help='Markdown 草稿路径')
    parser.add_argument('--parsed', required=True, help='parsed_results.json 路径')
    parser.add_argument('--output', default='reports/results_verification.md',
                        help='核验报告输出路径')
    parser.add_argument('--tolerance', type=float, default=0.0015,
                        help='数值比对容差（默认0.0015，覆盖四舍五入差异）')
    args = parser.parse_args()

    draft_path = Path(args.draft)
    parsed_path = Path(args.parsed)
    output_path = Path(args.output)

    if not draft_path.exists():
        print(f'❌ 错误：草稿文件不存在：{draft_path}')
        sys.exit(2)
    if not parsed_path.exists():
        print(f'❌ 错误：解析结果文件不存在：{parsed_path}')
        sys.exit(2)

    # 1. 从草稿提取数值
    draft_numbers = extract_numbers_from_draft(draft_path)
    print(f'📄 从草稿中提取到 {len(draft_numbers)} 个统计数值')

    # 2. 从 parsed_results.json 加载参考值
    parsed = load_parsed_results(parsed_path)
    ref_values = extract_reference_values(parsed)
    print(f'📊 从解析结果中加载到 {len(ref_values)} 个参考数值')

    if not draft_numbers:
        print('⚠️ 草稿中未检测到统计数值，跳过核验')
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text('# 数据→文本一致性核验报告\n\n⚠️ 草稿中未检测到统计数值。\n',
                               encoding='utf-8')
        sys.exit(0)

    if not ref_values:
        print('⚠️ parsed_results.json 中未提取到参考数值')
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text('# 数据→文本一致性核验报告\n\n⚠️ parsed_results.json 中未包含可比对的数值。\n',
                               encoding='utf-8')
        sys.exit(0)

    # 3. 比对
    results = verify(draft_numbers, ref_values)

    # 4. 生成报告
    n_issues = generate_report(results, output_path)
    print(f'\n📝 核验报告已保存：{output_path}')

    matched = sum(1 for r in results if r['matched'])
    unmatched = sum(1 for r in results if not r['matched'])
    print(f'   ✅ 匹配成功：{matched}')
    print(f'   {"🔴" if unmatched else "✅"} 未匹配：{unmatched}')

    if n_issues > 0:
        print(f'\n⚠️ 检测到 {n_issues} 个不一致，请查看报告修正。')
        sys.exit(1)
    else:
        print(f'\n🎉 核验通过：所有正文数值与解析结果一致！')
        sys.exit(0)


if __name__ == '__main__':
    main()
