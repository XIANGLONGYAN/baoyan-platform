"""
normalize_draft.py — final_draft.md 格式归一化脚本。

编译前运行，将 Agent 生成的各种 markdown 格式变体统一为 compile_docx.py
期望的严格格式，消除因格式不一致导致的编译错误。

用法:
    python normalize_draft.py input.md                 # 原地修改
    python normalize_draft.py input.md -o output.md    # 输出到新文件
    python normalize_draft.py input.md --check-only    # 仅报告不修改
"""
import os
import re
import sys
import argparse


# ──────────────────────────────────────────────
# 归一化规则
# ──────────────────────────────────────────────

def normalize_title(lines):
    """确保论文大标题用 # 单井号。"""
    changes = []
    for i, line in enumerate(lines):
        stripped = line.strip()
        # ## 或 ### 开头的第一个标题 → 降为 #
        if i < 5 and re.match(r'^#{2,6}\s+', stripped):
            # 只处理第一个标题（论文总标题）
            text = re.sub(r'^#{2,6}\s+', '', stripped)
            if not re.match(r'^[一二三四五六七八九十]', text):
                lines[i] = f'# {text}\n'
                changes.append(f'行{i+1}: 论文标题降为 # 单井号')
                break
        # **粗体标题** 独立行 → #
        if i < 5 and re.match(r'^\*\*[^*]+\*\*$', stripped) and len(stripped) > 10:
            text = stripped[2:-2]
            if not re.match(r'^(提要|关键词|参考文献|作者单位)', text):
                lines[i] = f'# {text}\n'
                changes.append(f'行{i+1}: 粗体标题转为 # 标题')
                break
    return changes


def normalize_abstract_keywords(lines):
    """统一提要/关键词格式：去除 markdown 标记，使用全角冒号。"""
    changes = []
    for i, line in enumerate(lines):
        stripped = line.strip()

        # 模式1: **提要：**内容 或 **提要:**内容
        m = re.match(r'^\*\*\s*提要\s*[：:]\s*\*\*\s*(.*)', stripped)
        if m:
            content = m.group(1).strip()
            lines[i] = f'提要：{content}\n'
            changes.append(f'行{i+1}: 提要格式归一化（去除**标记）')
            continue

        # 模式2: ## 提要 或 # 提要
        m = re.match(r'^#{1,6}\s*提要\s*[：:]?\s*(.*)', stripped)
        if m:
            content = m.group(1).strip()
            lines[i] = f'提要：{content}\n'
            changes.append(f'行{i+1}: 提要从标题格式转为行内格式')
            continue

        # 模式3: 提要:（半角冒号）
        m = re.match(r'^提要:\s*(.*)', stripped)
        if m:
            content = m.group(1).strip()
            lines[i] = f'提要：{content}\n'
            changes.append(f'行{i+1}: 提要半角冒号→全角')
            continue

        # 关键词同理
        m = re.match(r'^\*\*\s*关键词\s*[：:]\s*\*\*\s*(.*)', stripped)
        if m:
            content = m.group(1).strip()
            lines[i] = f'关键词：{content}\n'
            changes.append(f'行{i+1}: 关键词格式归一化（去除**标记）')
            continue

        m = re.match(r'^#{1,6}\s*关键词\s*[：:]?\s*(.*)', stripped)
        if m:
            content = m.group(1).strip()
            lines[i] = f'关键词：{content}\n'
            changes.append(f'行{i+1}: 关键词从标题格式转为行内格式')
            continue

        m = re.match(r'^关键词:\s*(.*)', stripped)
        if m:
            content = m.group(1).strip()
            lines[i] = f'关键词：{content}\n'
            changes.append(f'行{i+1}: 关键词半角冒号→全角')
            continue

    return changes


def normalize_reference_title(lines):
    """统一参考文献标题格式。"""
    changes = []
    for i, line in enumerate(lines):
        stripped = line.strip()
        # **参考文献** 或 **参考文献：** 或 ## 参考文献 → 参考文献
        if re.match(r'^\*\*\s*参考文献\s*[：:]?\s*\*\*\s*$', stripped):
            lines[i] = '参考文献\n'
            changes.append(f'行{i+1}: 参考文献标题去除**标记')
        elif re.match(r'^#{1,6}\s*参考文献\s*[：:]?\s*$', stripped):
            lines[i] = '参考文献\n'
            changes.append(f'行{i+1}: 参考文献标题去除 # 标记')
    return changes


def normalize_author_unit(lines):
    """统一作者单位格式。"""
    changes = []
    for i, line in enumerate(lines):
        stripped = line.strip()
        m = re.match(r'^\*\*\s*作者单位\s*[：:]\s*\*\*\s*(.*)', stripped)
        if m:
            content = m.group(1).strip()
            lines[i] = f'作者单位：{content}\n'
            changes.append(f'行{i+1}: 作者单位去除**标记')
            continue
        m = re.match(r'^作者单位:\s*(.*)', stripped)
        if m:
            content = m.group(1).strip()
            lines[i] = f'作者单位：{content}\n'
            changes.append(f'行{i+1}: 作者单位半角冒号→全角')
    return changes


def normalize_heading_levels(lines):
    """统一章节标题层级：
    论文总标题 → #
    一、二、三… → ##
    （一）（二）… → ###
    1. 2. … → ####
    """
    changes = []
    for i, line in enumerate(lines):
        stripped = line.strip()
        m = re.match(r'^(#{1,6})\s+(.*)', stripped)
        if not m:
            continue
        hashes = m.group(1)
        text = m.group(2).strip()

        # 跳过论文总标题（前5行的 #）
        if i < 5 and len(hashes) == 1:
            continue

        # 中文数字标题 一、二、三…
        if re.match(r'^[一二三四五六七八九十]+、', text):
            target = '##'
            if hashes != target:
                lines[i] = f'{target} {text}\n'
                changes.append(f'行{i+1}: {hashes}→{target}（一级标题）')
            continue

        # （一）（二）…
        if re.match(r'^（[一二三四五六七八九十]+）', text):
            target = '###'
            if hashes != target:
                lines[i] = f'{target} {text}\n'
                changes.append(f'行{i+1}: {hashes}→{target}（二级标题）')
            continue

        # 1. 2. …
        if re.match(r'^\d+\.\s', text):
            target = '####'
            if hashes != target:
                lines[i] = f'{target} {text}\n'
                changes.append(f'行{i+1}: {hashes}→{target}（三级标题）')
            continue

    return changes


def normalize_blank_lines(lines):
    """压缩连续空行为 1 行。"""
    changes = []
    result = []
    blank_count = 0
    compressed = 0
    for line in lines:
        if line.strip() == '':
            blank_count += 1
            if blank_count <= 1:
                result.append(line)
            else:
                compressed += 1
        else:
            blank_count = 0
            result.append(line)
    if compressed > 0:
        changes.append(f'压缩了 {compressed} 个多余空行')
    lines.clear()
    lines.extend(result)
    return changes


def strip_html_tags(lines):
    """清除参考文献区段中残留的 HTML 标签（<i>, <b>, <sub>, <sup> 等）。
    Zotero metadata 的 title 字段可能含 <i>text</i> 形式标签，
    自动补全参考文献时会带入 final_draft.md。"""
    changes = []
    in_refs = False
    html_tag_re = re.compile(r'</?(?:i|b|em|strong|sub|sup|span|a)[^>]*>')
    for i, line in enumerate(lines):
        stripped = line.strip()
        if re.match(r'^(?:#{0,6}\s*)?参考文献\s*[：:]?\s*$', stripped):
            in_refs = True
            continue
        if in_refs and html_tag_re.search(line):
            cleaned = html_tag_re.sub('', line)
            if cleaned != line:
                lines[i] = cleaned
                changes.append(f'行{i+1}: 清除参考文献 HTML 标签')
    return changes


def sort_parenthetical_citations(lines):
    """将括注中同一作者的逗号分隔年份按升序排列。
    示例：（Spence,2002,1973） → （Spence,1973,2002）"""
    changes = []
    # 匹配：作者名,年份1,年份2[,年份3...]  （同一作者多年引文）
    multi_year_re = re.compile(
        r'([（(])'                      # 左括号
        r'([^）)]+?,)'                  # 作者部分（到第一个逗号）
        r'(\d{4}(?:\s*,\s*\d{4})+)'    # 多个年份
        r'([）)])'                      # 右括号
    )
    for i, line in enumerate(lines):
        def _sort_years(m):
            left = m.group(1)
            author = m.group(2)
            years_str = m.group(3)
            right = m.group(4)
            years = [y.strip() for y in years_str.split(',')]
            sorted_years = sorted(years)
            if sorted_years != years:
                changes.append(f'行{i+1}: 括注年份重排 {years_str} → {",".join(sorted_years)}')
            return f'{left}{author}{",".join(sorted_years)}{right}'
        lines[i] = multi_year_re.sub(_sort_years, lines[i])
    return changes


def normalize_footnote_markers(lines):
    """将正文中直接内联的 ①②③ 带圈数字还原为 [^N] Markdown 脚注引用。
    仅在文件末尾存在对应 [^N]: 定义时才替换，避免误修正非脚注的带圈数字。"""
    changes = []
    # 1. 收集已有的脚注定义 key
    defined_keys = set()
    for line in lines:
        m = re.match(r'^\[\^([^\]]+)\]:\s*', line.strip())
        if m:
            defined_keys.add(m.group(1))
    if not defined_keys:
        return changes

    # 2. 构建带圈数字 → key 的映射（仅映射有定义的 key）
    circled_to_key = {}
    for i in range(20):
        key = str(i + 1)
        if key in defined_keys:
            circled_to_key[chr(0x2460 + i)] = key  # ①→'1', ②→'2'...
    if not circled_to_key:
        return changes

    # 3. 在非脚注定义行中替换
    pattern = re.compile('[' + ''.join(circled_to_key.keys()) + ']')
    for i, line in enumerate(lines):
        stripped = line.strip()
        # 跳过脚注定义行本身
        if re.match(r'^\[\^[^\]]+\]:', stripped):
            continue
        # 跳过参考文献区段中的带圈数字（可能是内容的一部分）
        # 只处理正文区段
        def _replace(m):
            char = m.group(0)
            key = circled_to_key.get(char)
            if key:
                changes.append(f'行{i+1}: {char} → [^{key}]（脚注标记还原）')
                return f'[^{key}]'
            return char
        new_line = pattern.sub(_replace, line)
        if new_line != line:
            lines[i] = new_line

    return changes


# ──────────────────────────────────────────────
# 参考文献排序
# ──────────────────────────────────────────────

def sort_references(lines):
    """按《社会学研究》规范排序参考文献：中文在前（拼音序）、英文在后（字母序）。
    同一作者多篇按年份升序。"""
    changes = []

    # 1. 定位参考文献区段
    ref_start = None
    for i, line in enumerate(lines):
        if re.match(r'^(?:#{0,6}\s*)?参考文献\s*[：:]?\s*$', line.strip()):
            ref_start = i + 1
            break
    if ref_start is None:
        return changes

    # 跳过参考文献标题后的空行
    while ref_start < len(lines) and lines[ref_start].strip() == '':
        ref_start += 1

    # 2. 收集参考文献条目（到文件末尾或下一个标题）
    ref_end = len(lines)
    entries = []
    current_entry_start = ref_start
    for i in range(ref_start, len(lines)):
        stripped = lines[i].strip()
        # 遇到新标题则终止
        if re.match(r'^#{1,6}\s+', stripped):
            ref_end = i
            break
        # 空行分隔条目
        if stripped == '':
            if current_entry_start < i:
                entry_text = ''.join(lines[current_entry_start:i])
                entries.append((current_entry_start, i, entry_text))
            current_entry_start = i + 1
        # 按行首判断是否为新条目（中文或英文作者开头）
        elif i > current_entry_start and (
            re.match(r'^[a-zA-Z\u4e00-\u9fff——]', stripped) and
            not stripped.startswith(' ') and
            not stripped.startswith('\t')
        ):
            # 上一条目结束
            if current_entry_start < i:
                entry_text = ''.join(lines[current_entry_start:i])
                entries.append((current_entry_start, i, entry_text))
            current_entry_start = i

    # 最后一条
    if current_entry_start < ref_end:
        remaining = ''.join(lines[current_entry_start:ref_end]).strip()
        if remaining:
            entries.append((current_entry_start, ref_end,
                            ''.join(lines[current_entry_start:ref_end])))

    if len(entries) < 2:
        return changes

    # 3. 分类：中文 vs 英文
    def _is_chinese(text):
        first_char = text.strip().lstrip('——')[0] if text.strip().lstrip('——') else ''
        return '\u4e00' <= first_char <= '\u9fff' if first_char else False

    def _sort_key_cn(entry_text):
        """中文条目按拼音首字母排序。"""
        text = entry_text.strip().lstrip('——')
        try:
            from pypinyin import pinyin, Style
            # 取第一个字的拼音
            first_chars = text[:10]  # 取前10个字符用于排序
            py = pinyin(first_chars, style=Style.NORMAL)
            key = ''.join([p[0] for p in py])
        except ImportError:
            # 如果没有 pypinyin，按 Unicode 排序
            key = text
        # 提取年份用于同作者排序
        year_match = re.search(r'[,，]\s*(\d{4})', entry_text)
        year = year_match.group(1) if year_match else '9999'
        return (key.lower(), year)

    def _sort_key_en(entry_text):
        """英文条目按首字母排序。"""
        text = entry_text.strip().lstrip('——')
        # 提取年份
        year_match = re.search(r'[,]\s*(\d{4})', entry_text)
        year = year_match.group(1) if year_match else '9999'
        return (text.lower(), year)

    cn_entries = [(e[2], e) for e in entries if _is_chinese(e[2])]
    en_entries = [(e[2], e) for e in entries if not _is_chinese(e[2])]

    cn_sorted = sorted(cn_entries, key=lambda x: _sort_key_cn(x[0]))
    en_sorted = sorted(en_entries, key=lambda x: _sort_key_en(x[0]))

    sorted_texts = [e[0] for e in cn_sorted] + [e[0] for e in en_sorted]
    original_texts = [e[2] for e in entries]

    if sorted_texts == original_texts:
        return changes

    # 4. 重写参考文献区段
    # 清除旧内容
    new_ref_lines = []
    for text in sorted_texts:
        new_ref_lines.append(text if text.endswith('\n') else text + '\n')

    # 替换 lines 中的参考文献区段
    del lines[ref_start:ref_end]
    for j, new_line in enumerate(new_ref_lines):
        lines.insert(ref_start + j, new_line)

    changes.append(f'参考文献已排序：{len(cn_sorted)} 条中文（拼音序）+ {len(en_sorted)} 条英文（字母序）')
    return changes


# ──────────────────────────────────────────────
# 结构完整性检测
# ──────────────────────────────────────────────

def check_structure(lines):
    """检测必要结构要素是否存在。"""
    warnings = []
    full_text = '\n'.join(lines)

    if not re.search(r'^#\s+.+', full_text, re.MULTILINE):
        warnings.append('⚠️ 未检测到论文标题（# 开头的行）')

    if not re.search(r'^提要[：:]', full_text, re.MULTILINE):
        warnings.append('⚠️ 未检测到提要行')

    if not re.search(r'^关键词[：:]', full_text, re.MULTILINE):
        warnings.append('⚠️ 未检测到关键词行')

    if '参考文献' not in full_text:
        warnings.append('⚠️ 未检测到参考文献部分')

    if not re.search(r'^作者单位[：:]', full_text, re.MULTILINE):
        warnings.append('⚠️ 未检测到作者单位')

    # 脚注是可选的，只提示
    if not re.search(r'\[\^\d+\]', full_text):
        warnings.append('ℹ️ 未检测到脚注定义（可选，不影响编译）')

    return warnings


# ──────────────────────────────────────────────
# 主函数
# ──────────────────────────────────────────────

def normalize(input_path, output_path=None, check_only=False):
    with open(input_path, 'r', encoding='utf-8') as f:
        lines = f.readlines()

    all_changes = []

    # 按顺序执行归一化规则
    all_changes.extend(normalize_title(lines))
    all_changes.extend(normalize_abstract_keywords(lines))
    all_changes.extend(normalize_reference_title(lines))
    all_changes.extend(normalize_author_unit(lines))
    all_changes.extend(normalize_heading_levels(lines))
    all_changes.extend(normalize_blank_lines(lines))
    all_changes.extend(strip_html_tags(lines))
    all_changes.extend(sort_parenthetical_citations(lines))
    all_changes.extend(normalize_footnote_markers(lines))
    all_changes.extend(sort_references(lines))

    # 结构完整性检测
    warnings = check_structure(lines)

    # 输出报告
    if all_changes:
        print(f'🔧 归一化修正 {len(all_changes)} 处：')
        for c in all_changes:
            print(f'   {c}')
    else:
        print('✅ 格式已符合规范，无需修正')

    if warnings:
        print()
        for w in warnings:
            print(f'   {w}')

    # 写入
    if not check_only:
        out = output_path or input_path
        with open(out, 'w', encoding='utf-8') as f:
            f.writelines(lines)
        if all_changes:
            print(f'\n📄 已写入: {out}')

        # ── 硬阻断标记：写入 .normalized 标记文件 ──
        # compile_docx.py 编译前会检查此文件是否存在且时间戳 ≥ draft 文件
        import json as _json
        from datetime import datetime as _dt
        marker_path = os.path.join(os.path.dirname(os.path.abspath(out)), '.normalized')
        marker_data = {
            'normalized_at': _dt.now().isoformat(),
            'input_file': os.path.basename(input_path),
            'output_file': os.path.basename(out),
            'changes_count': len(all_changes),
            'structure_ok': len([w for w in warnings if w.startswith('⚠️')]) == 0,
        }
        with open(marker_path, 'w', encoding='utf-8') as f:
            _json.dump(marker_data, f, ensure_ascii=False, indent=2)
        print(f'📌 归一化标记已写入: {marker_path}')

    # 返回是否有结构性缺失（非归一化问题）
    critical = [w for w in warnings if w.startswith('⚠️')]
    return len(critical) == 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(
        description='final_draft.md 格式归一化（编译前预处理）'
    )
    parser.add_argument('input', help='输入 Markdown 文件路径')
    parser.add_argument('-o', '--output', help='输出文件路径（默认原地修改）', default=None)
    parser.add_argument('--check-only', action='store_true', help='仅报告不修改')
    args = parser.parse_args()

    ok = normalize(args.input, args.output, args.check_only)
    if not ok:
        print('\n⚠️ 存在结构性缺失，建议检查后再编译')
        sys.exit(1)
