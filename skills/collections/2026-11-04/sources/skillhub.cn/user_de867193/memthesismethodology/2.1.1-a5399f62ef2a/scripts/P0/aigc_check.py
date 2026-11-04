#!/usr/bin/env python3
"""
aigc_check.py - AIGC 痕迹自动检测脚本（v1.0）

实现 paper-deweight-fd 的 AIGC 6 步法自动化版本：
1. 排查"了"字密度
2. 排查"A 的 B 与 C"句式
3. 排查形容词+的
4. 排查"在 XXX 中"
5. 排查长难句
6. 套路句识别

输出：AI 味评分 0-100 + 标记段落

用法：
    python aigc_check.py --input paper.md
    python aigc_check.py --input paper.md --json report.json
    python aigc_check.py --demo
"""
import re
import sys
import json
import os
import argparse
from collections import defaultdict

# ============ 6 步法检测器 ============

# 套路句模板（带权重）
AI_TEMPLATES = {
    '通过以上分析': (10, '方法套路'),
    '通过分析可以': (10, '方法套路'),
    '通过以上研究': (8, '方法套路'),
    '具有重要意义': (8, '空洞描述'),
    '具有重要价值': (8, '空洞描述'),
    '具有重要作用': (8, '空洞描述'),
    '一定程度上': (6, '模糊表达'),
    '一定程度下': (6, '模糊表达'),
    '值得注意的是': (5, '填充词'),
    '众所周知': (5, '填充词'),
    '不难发现': (5, '填充词'),
    '总而言之': (8, '套路句'),
    '综上所述': (8, '套路句'),
    '因此我们认为': (8, '套路句'),
    '因此我们得出': (8, '套路句'),
    '因此本研究认为': (8, '套路句'),
    '基于以上': (6, '套路句'),
    '基于上述': (6, '套路句'),
    '不仅如此': (5, '递进词'),
    '不仅.*?而且': (4, '递进句式'),
    '产生了深远的影响': (10, '空洞描述'),
    '产生了重要的影响': (8, '空洞描述'),
    '为了进一步': (4, '模板化'),
    '为了更好地': (4, '模板化'),
    '首先.*?其次.*?最后': (8, 'AI 排比'),
    '深入分析': (6, '过度修辞'),
    '深入探讨': (6, '过度修辞'),
    '深入研究': (5, '过度修辞'),
    '全面分析': (6, '过度修辞'),
    '全面综述': (8, '过度修辞'),
    '全面探讨': (6, '过度修辞'),
}


def count_le_density(text):
    """步法 1：'了'字密度"""
    # 统计"了"出现次数
    le_count = len(re.findall(r'了', text))
    # 统计有效中文字数（排除空白和标点）
    chars = re.findall(r'[\u4e00-\u9fa5]', text)
    density = le_count / len(chars) * 100 if chars else 0
    # 30+ 论文标准：< 0.3% 为健康
    flag = density > 0.5  # 0.5% 以上偏高
    return {
        'count': le_count,
        'total_chars': len(chars),
        'density_pct': round(density, 3),
        'flag': flag,
        'suggestion': '"了"字偏多（>0.5%），建议改为"着/的/完成动作"等' if flag else '✓ 健康',
    }


def count_a_b_c_pattern(text):
    """步法 2：'A 的 B 与 C' 句式"""
    # 模式：的 X 与 Y / 的 X 和 Y
    patterns = re.findall(r'的[\u4e00-\u9fa5]{2,6}\s*(?:与|和|及|或)\s*[\u4e00-\u9fa5]{2,6}', text)
    # 过滤掉正常表述（如"范围与进度"、"研究与实践"）
    return {
        'count': len(patterns),
        'examples': patterns[:3] if patterns else [],
        'flag': len(patterns) > 20,
        'suggestion': '"A 的 B 与 C"句式过多' if len(patterns) > 20 else '✓ 健康',
    }


def count_adj_de(text):
    """步法 3：形容词+的"""
    # 模式：2-4 字形容词 + 的 + 名词
    patterns = re.findall(r'[\u4e00-\u9fa5]{2,4}的[\u4e00-\u9fa5]{2,6}', text)
    # 启发式排除：常见"的名词"不算（如"的目的"、"的方法"）
    noise = {'他的', '她的', '它的', '我的', '你的', '我们的', '他们的', '本研究的',
             '本项目', '本论文', '本文', '该公司', '该方法', '该项目', '本方法'}
    real = [p for p in patterns if not any(p.startswith(n) for n in noise)]
    return {
        'count': len(real),
        'examples': real[:5] if real else [],
        'flag': len(real) > 30,
        'suggestion': '形容词+"的"密度过高' if len(real) > 30 else '✓ 健康',
    }


def count_zai_zhong_pattern(text):
    """步法 4：'在 XXX 中'"""
    patterns = re.findall(r'在[\u4e00-\u9fa5]{2,8}中', text)
    return {
        'count': len(patterns),
        'examples': patterns[:3] if patterns else [],
        'flag': len(patterns) > 15,
        'suggestion': '"在 XXX 中"过多' if len(patterns) > 15 else '✓ 健康',
    }


def detect_long_sentences(text, threshold=50):
    """步法 5：长难句（>50 字）"""
    # 按中英文句号切分
    sentences = re.split(r'[。！？!?]', text)
    long_sents = [s.strip() for s in sentences if len(s.strip()) > threshold]
    return {
        'count': len(long_sents),
        'total_sentences': len([s for s in sentences if s.strip()]),
        'ratio_pct': round(len(long_sents) / max(len(sentences), 1) * 100, 1),
        'examples': [s[:60] + '...' for s in long_sents[:3]],
        'flag': len(long_sents) > 20,
        'suggestion': '长难句过多（>50字），建议拆分' if len(long_sents) > 20 else '✓ 健康',
    }

import re as _re  # 复用文件顶部 import re 的别名，避免重复导入

# 正则元字符集合：模板含元字符时按正则处理（如 '不仅.*?而且'），否则按字面量
_REGEX_META = set('.?*+[](){}|^$\\')

def _is_regex(template):
    """判断模板串是否含正则元字符（含则按正则匹配）"""
    return any(ch in _REGEX_META for ch in template)


def detect_templates(text):
    """步法 6：AI 套路句"""
    findings = []
    for template, (weight, label) in AI_TEMPLATES.items():
        if _is_regex(template):
            # 正则模板（如 '首先.*?其次.*?最后'）：直接编译匹配，不转义
            count = len(_re.findall(template, text))
        else:
            # 纯字面词：转义后字面匹配，避免把括号等当正则
            count = len(_re.findall(_re.escape(template), text))
        if count > 0:
            findings.append({
                'template': template,
                'label': label,
                'count': count,
                'weight': weight,
            })
    return {
        'findings': findings,
        'total_matches': sum(f['count'] for f in findings),
        'flag': any(f['count'] > 3 for f in findings),
    }


# ============ 主分析函数 ============

def analyze_text(text):
    """对文本做 6 步法全量分析"""
    if not text or not text.strip():
        return None

    results = {
        'le_density': count_le_density(text),
        'a_b_c_pattern': count_a_b_c_pattern(text),
        'adj_de': count_adj_de(text),
        'zai_zhong': count_zai_zhong_pattern(text),
        'long_sentences': detect_long_sentences(text),
        'templates': detect_templates(text),
    }

    # 计算总分（0-100，分数越高 AI 味越重）
    score = 0
    if results['le_density']['flag']:
        score += 15
    if results['a_b_c_pattern']['flag']:
        score += 10
    if results['adj_de']['flag']:
        score += 15
    if results['zai_zhong']['flag']:
        score += 10
    if results['long_sentences']['flag']:
        score += 15
    # 套路句：按匹配数累加
    template_score = sum(min(f['count'], 5) * f['weight'] * 0.5 for f in results['templates']['findings'])
    score += min(template_score, 35)
    results['total_score'] = min(int(score), 100)
    return results


def get_level(score):
    """根据评分给等级"""
    if score < 20:
        return 'A', '✓✓ 优秀：人类味道浓重'
    elif score < 40:
        return 'B', '✓ 良好：AI 味轻微，可直接用'
    elif score < 60:
        return 'C', '⚠️ 中等：需局部改写'
    elif score < 80:
        return 'D', '⚠️ 较重：建议大幅改写'
    else:
        return 'E', '❌ 严重：必须重写'


# ============ 报告输出 ============

def print_report(input_path, results):
    score = results['total_score']
    level, comment = get_level(score)
    print("=" * 70)
    print(f" AIGC 痕迹检测报告")
    print("=" * 70)
    print(f" 文件: {input_path}")
    print(f" 评分: {score}/100 (等级: {level})")
    print(f" 评估: {comment}")
    print()

    for step_name, step_data in results.items():
        if step_name == 'total_score':
            continue
        if isinstance(step_data, dict) and 'flag' in step_data:
            step_idx = ['le_density', 'a_b_c_pattern', 'adj_de', 'zai_zhong', 'long_sentences', 'templates'].index(step_name) + 1
            print(f" 步法 {step_idx}: {step_data.get('suggestion', '')}")
            if step_name == 'templates':
                if step_data.get('findings'):
                    for f in step_data['findings'][:5]:
                        print(f"   - {f['template']} ({f['label']}): {f['count']} 次")
                else:
                    print(f"   步法 6 未检测到套路句（论文不含常见 AI 套路句，属正常现象）")
            elif step_name == 'long_sentences' and step_data.get('examples'):
                for ex in step_data['examples'][:2]:
                    print(f"   例: {ex}")
            elif step_data.get('flag') and 'examples' in step_data and step_data['examples']:
                # 只在有问题时打印
                for ex in step_data['examples'][:3]:
                    print(f"   例: {ex}")

    # 总体建议
    print()
    print("=" * 70)
    print(" 改写建议（按优先级）")
    print("=" * 70)
    if results['le_density']['flag']:
        print(f" 1. 减少 '了' 字：{results['le_density']['count']} 处 → 改用'完成/进行/已'等")
    if results['a_b_c_pattern']['flag']:
        print(f" 2. 拆分 'A 的 B 与 C' 句式：{results['a_b_c_pattern']['count']} 处 → 拆成两句")
    if results['adj_de']['flag']:
        print(f" 3. 减少形容词+'的'：{results['adj_de']['count']} 处 → 直接说名词")
    if results['zai_zhong']['flag']:
        print(f" 4. 减少 '在 XXX 中'：{results['zai_zhong']['count']} 处 → 改为'当 XXX 时'")
    if results['long_sentences']['flag']:
        print(f" 5. 拆分长难句：{results['long_sentences']['count']} 处 → 按'主谓宾'拆 2-3 句")
    if results['templates']['flag']:
        print(f" 6. 改写套路句：{results['templates']['total_matches']} 处 → 用具体动作/数据替代")


# ============ Demo ============

DEMO = """
本研究通过以上分析我们可以得出，SaaS 项目的交付质量具有重要意义。在一定程度上，这一现象在小型 SaaS 交付项目中尤为突出。值得注意的是，不仅如此，业务调整和调研不足产生了深远的影响。因此本研究认为，深入研究范围管理对项目成功具有重要价值。

基于以上研究，本文构建了一套适用于小型 SaaS 项目的需求变更控制方案。本研究通过访谈 30 个项目后发现，客户业务调整、前期需求调研不充分、范围蔓延是主要根因。不仅如此，行业差异也显著影响了延期天数。综上所述，该方案在 3 个试点项目中验证了有效性。

为了进一步验证方案的可复制性，本研究在 Y 公司进行了 1 个月的试点。不难发现，Y 公司的需求变更率也下降了 40%+。这表明，本研究构建的方案在小公司间具备迁移潜力。
"""


def run_demo():
    print("🎯 运行 DEMO 模式（使用内置示例）\n")
    import tempfile
    with tempfile.NamedTemporaryFile(mode='w', suffix='.md', delete=False, encoding='utf-8') as f:
        f.write(DEMO)
        tmp_path = f.name
    try:
        results = analyze_text(DEMO)
        print_report(tmp_path, results)
    finally:
        os.unlink(tmp_path)


def main(argv=None):
    parser = argparse.ArgumentParser(description='AIGC 痕迹自动检测 v1.0')
    parser.add_argument('--input', '-i', help='输入 .md 文件')
    parser.add_argument('--json', '-j', help='输出 JSON 报告路径')
    parser.add_argument('--demo', action='store_true', help='跑 demo')
    args = parser.parse_args(argv)

    if args.demo or not args.input:
        run_demo()
        return

    if not os.path.exists(args.input):
        print(f"❌ 文件不存在: {args.input}")
        return 1

    with open(args.input, 'r', encoding='utf-8') as f:
        text = f.read()

    results = analyze_text(text)
    print_report(args.input, results)

    if args.json:
        with open(args.json, 'w', encoding='utf-8') as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        print(f"\n✓ JSON 报告已保存：{args.json}")


if __name__ == '__main__':
    sys.exit(main())
