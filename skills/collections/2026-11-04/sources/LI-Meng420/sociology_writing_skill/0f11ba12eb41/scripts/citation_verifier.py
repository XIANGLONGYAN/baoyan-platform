"""
citation_verifier.py — 引文三向交叉核验（程序化，不依赖 LLM）

用法:
  python citation_verifier.py --draft final_draft.md --metadata metadata.json

功能:
  1. 从正文提取所有 （作者,年份） 括注
  2. 从参考文献区段逐行解析作者+年份
  3. 三向交叉比对并产出报告：
     - 正文引了但参考文献没列 → 🔴 自动从 metadata 补生成建议
     - 参考文献有但正文没引 → ⚠️ 标记为多余
     - 参考文献 ↔ metadata.json 元数据不一致 → ⚠️ 标记差异
  4. 幽灵引文（正文引了但 Zotero 也没有）→ 🔴🔴 需 agent 介入
"""

import re
import json
import argparse
import sys
from collections import OrderedDict


# ═══════════════════════════════════════════════
# 文档分割
# ═══════════════════════════════════════════════

def split_body_and_references(md_text):
    """将 Markdown 分割为正文和参考文献两部分。"""
    patterns = [
        r'^#{1,3}\s*参考文献\s*[:：]?\s*$',
        r'^参考文献\s*[:：]?\s*$',
        r'^\*\*参考文献[:：]?\*\*',
    ]
    for pattern in patterns:
        match = re.search(pattern, md_text, re.MULTILINE)
        if match:
            body = md_text[:match.start()]
            refs = md_text[match.end():]
            return body.strip(), refs.strip()
    return md_text.strip(), ""


# ═══════════════════════════════════════════════
# 正文引文提取
# ═══════════════════════════════════════════════

def extract_text_citations(body_text):
    """
    从正文中提取所有引文（括注 + 叙述型）。
    括注：（作者,年份）（作者,年份:页码）（A,Y1;B,Y2）
    叙述型：吴肃然、张春泥（2025）  成伯清（2015）
    括号支持全角（）和半角()。
    返回 [{author, year, full_match, line_no, line_text, cite_type}, ...]
    cite_type: 'parenthetical' | 'narrative'
    """
    results = []
    lines = body_text.split('\n')

    # ── 1. 括注引文 ──
    block_pat = re.compile(r'[（(]([^）)]*?\d{4}[a-z]?[^）)]*?)[）)]')

    for line_no, line in enumerate(lines, 1):
        if line.strip().startswith('#'):
            continue

        for match in block_pat.finditer(line):
            block = match.group(1)
            parts = re.split(r'[;；]', block)
            for part in parts:
                part = part.strip()
                m = re.match(
                    r'(.+?)\s*[,，]\s*(\d{4}[a-z]?)(?:\s*[,，]\s*\d{4}[a-z]?)*'
                    r'(?:\s*[:：]\s*\d+(?:\s*[-–—]\s*\d+)?)?\s*$',
                    part
                )
                if m:
                    author = m.group(1).strip()
                    # 提取所有年份（支持 作者,2019,2022 这种）
                    years = re.findall(r'\d{4}[a-z]?', part[len(author):])
                    for y in years:
                        results.append({
                            'author': author,
                            'year': y.strip(),
                            'full_match': match.group(0),
                            'line_no': line_no,
                            'line_text': line.strip(),
                            'cite_type': 'parenthetical',
                        })

    # ── 2. 叙述型引文：中文作者（年份） ──
    narrative_pat = re.compile(
        r'([\u4e00-\u9fff·]+(?:[、,][\u4e00-\u9fff·]+)*)'
        r'（(\d{4})）'
    )
    for line_no, line in enumerate(lines, 1):
        if line.strip().startswith('#'):
            continue
        for match in narrative_pat.finditer(line):
            author_raw = match.group(1).strip()
            # 去掉常见前缀
            author_raw = re.sub(r'^(?:正如|但正如|如)', '', author_raw)
            if not author_raw:
                continue
            results.append({
                'author': author_raw,
                'year': match.group(2).strip(),
                'full_match': match.group(0),
                'line_no': line_no,
                'line_text': line.strip(),
                'cite_type': 'narrative',
            })

    return results


# ═══════════════════════════════════════════════
# 参考文献列表解析
# ═══════════════════════════════════════════════

def parse_reference_entries(ref_text):
    """
    从参考文献区段逐行解析，提取每条的作者和年份。
    处理"——"替代上一条作者的情况，并为同一作者的连续条目分配组 ID。

    增强功能（P1-1）：
    - resolved_author: 始终为完整作者名（——条目会回溯到实际作者）
    - author_group_id: 同一作者的连续条目共享同一组 ID（用于报告和过滤）
    - is_emdash_entry: 标记该条目原文是否以"——"开头
    """
    results = []
    for line in ref_text.split('\n'):
        line = line.strip()
        if not line or re.match(r'^\*\*.*\*\*$', line) or line.startswith('#'):
            continue
        # 跳过 Markdown 列表符号前缀
        line = re.sub(r'^[-*•]\s+', '', line)

        # 中文格式：作者,年份,《标题》…
        m = re.search(r'^(.+?)\s*[,，]\s*(\d{4}[a-z]?)\s*[,，]', line)
        if m:
            results.append({
                'author': m.group(1).strip(),
                'year': m.group(2).strip(),
                'full_line': line,
            })
            continue

        # 英文格式：Author Year,"Title."…
        m = re.search(r'^(.+?)\s+(\d{4}[a-z]?)\s*[,，]', line)
        if m:
            results.append({
                'author': m.group(1).strip(),
                'year': m.group(2).strip(),
                'full_line': line,
            })
            continue

    # 处理"——"替代：向前回溯找到实际作者，并分配作者组 ID
    prev_full_author = None  # 保留完整的作者字符串（用于 resolved_author）
    prev_first_author = None  # 首作者（用于匹配逻辑）
    group_id = 0

    for r in results:
        raw = r['author']
        if raw.startswith('——') or raw.startswith('—'):
            # ——条目：继承上一条的完整作者信息
            r['resolved_author'] = prev_full_author if prev_full_author else raw
            r['is_emdash_entry'] = True
            r['author_group_id'] = group_id  # 与前一条同组
        else:
            r['resolved_author'] = raw
            r['is_emdash_entry'] = False
            group_id += 1
            r['author_group_id'] = group_id
            # 存储完整作者名和首作者
            prev_full_author = raw
            prev_first_author = _first_author(raw)

    return results


# ═══════════════════════════════════════════════
# 归一化与模糊匹配
# ═══════════════════════════════════════════════

def _normalize_author(author_str):
    """规范化引文作者串：去掉'等'/'et al.'，返回 (cleaned_str, is_multi)。"""
    s = author_str.strip()
    had_et_al = bool(re.search(r'等$', s)) or bool(
        re.search(r'et\s+al\.?\s*$', s, re.IGNORECASE))
    s = re.sub(r'\s*等$', '', s)
    s = re.sub(r'\s*et\s+al\.?\s*$', '', s, flags=re.IGNORECASE)
    return s, had_et_al


def _first_author(author_str):
    """从引文作者串中提取第一作者的姓名/姓。"""
    s, _ = _normalize_author(author_str)

    # 中文顿号分隔
    if '、' in s:
        s = s.split('、')[0].strip()
    # 英文 & 分隔
    elif ' & ' in s:
        s = s.split(' & ')[0].strip()

    # 中文姓名
    if re.search(r'[\u4e00-\u9fff]', s):
        if ',' in s or '，' in s:
            s = re.split(r'[,，]', s)[0].strip()
        return s
    else:
        # 英文 → 取逗号前姓氏
        if ',' in s:
            return s.split(',')[0].strip()
        parts = s.split()
        return parts[-1] if parts else s


def _count_cn_authors(author_str):
    """计算中文作者串中的作者人数。"""
    s = author_str.strip()
    if not re.search(r'[\u4e00-\u9fff]', s):
        return 0  # 非中文
    parts = re.split(r'[、,，]', s)
    # 过滤掉非姓名的部分（如译者说明）
    return len([p for p in parts if p.strip() and re.search(r'[\u4e00-\u9fff]', p)])


def _count_en_authors(author_str):
    """计算英文参考文献条目中的作者人数。"""
    s = author_str.strip()
    if re.search(r'[\u4e00-\u9fff]', s):
        return 0  # 非英文
    # 按 & 分隔
    amp_parts = re.split(r'\s*&\s*', s)
    if len(amp_parts) == 1:
        # 可能是单作者 "Last, First" 或多作者 "Last, First, Last2, ..."
        # 通过首字母大写后跟首字母大写来判断
        comma_parts = s.split(',')
        # 通常 "Last, First" = 1 author, "Last, F., Second Last, F." = 2
        return max(1, len(comma_parts) // 2)
    else:
        # "A, B & C" → 计算 & 前的逗号作者 + & 后
        return len(amp_parts) + max(0, amp_parts[0].count(',') // 2)


def _match_citation_to_list(cite_author, cite_year, entries, key_field='author'):
    """
    精确匹配一条正文引文到条目列表。
    使用结构化匹配，区分单作者/双作者/多作者引注格式。
    返回 (match_type, matched_entry) 或 (None, None)。
    """
    cite_clean, cite_had_et_al = _normalize_author(cite_author)
    cite_first = _first_author(cite_author)
    is_cite_cn = bool(re.search(r'[\u4e00-\u9fff]', cite_clean))

    for entry in entries:
        if key_field == 'author':
            entry_author = entry.get('resolved_author', entry.get('author', ''))
            entry_year = entry.get('year', '')
        else:
            entry_author = entry.get('author_str', '')
            entry_year = entry.get('year', '')

        if cite_year != entry_year:
            continue

        entry_first = _first_author(entry_author)

        # ── 中文引文匹配 ──
        if is_cite_cn:
            # 完全精确匹配
            if cite_clean == entry_author:
                return ('exact', entry)

            # 引注含「、」（双作者）→ 必须完整匹配参考文献作者串
            if '、' in cite_clean:
                if cite_clean == entry_author:
                    return ('exact', entry)
                # 允许参考文献含更多作者（三人以上合作但引注只列双作者）
                if entry_author.startswith(cite_clean):
                    return ('fuzzy', entry)
                continue

            # 引注含「等」→ 三人及以上，匹配首作者
            if cite_had_et_al:
                if cite_first == entry_first:
                    # 确认参考文献是多作者
                    entry_cn_count = _count_cn_authors(entry_author)
                    if entry_cn_count >= 3 or entry_cn_count == 0:
                        return ('fuzzy', entry)
                continue

            # 单作者引注 → 必须匹配单作者参考文献条目
            entry_cn_count = _count_cn_authors(entry_author)
            if entry_cn_count <= 1 and cite_first == entry_first:
                return ('exact', entry)
            # 也允许匹配含译者的条目（如"泰勒,查尔斯,林曼红译"）
            if cite_first == entry_first and '译' in entry_author:
                return ('fuzzy', entry)
            continue

        # ── 英文引文匹配 ──
        else:
            # 完整匹配
            if cite_clean == entry_author:
                return ('exact', entry)

            # 引注含 & （双作者）
            if ' & ' in cite_clean:
                cite_parts = [p.strip() for p in cite_clean.split(' & ')]
                if len(cite_parts) == 2:
                    c1, c2 = cite_parts
                    # 两个姓都在参考文献中
                    if (c1 in entry_author or c1.split(',')[0] in entry_author) and \
                       (c2 in entry_author or c2.split(',')[0] in entry_author):
                        return ('exact', entry)
                continue

            # et al. 引注 → 首作者姓匹配 + 参考文献是多作者
            if cite_had_et_al:
                cite_surname = cite_first.split(',')[0].strip()
                entry_surname = entry_first.split(',')[0].strip()
                if cite_surname == entry_surname:
                    entry_en_count = _count_en_authors(entry_author)
                    if entry_en_count >= 3:
                        return ('fuzzy', entry)
                    # 有 & 也算多作者
                    if '&' in entry_author:
                        return ('fuzzy', entry)
                continue

            # 单作者引注
            cite_surname = cite_first.split(',')[0].strip()
            entry_surname = entry_first.split(',')[0].strip()
            if cite_surname == entry_surname:
                return ('fuzzy', entry)

            # metadata 辅助匹配
            if key_field != 'author':
                entry_first_alt = entry.get('first_author_base', '')
                if cite_first == entry_first_alt:
                    return ('fuzzy', entry)

    return (None, None)


# ═══════════════════════════════════════════════
# 参考文献自动生成
# ═══════════════════════════════════════════════

def _generate_ref(meta):
    """从 metadata.json 条目生成一条参考文献字符串（简化版）。"""
    author = meta.get('author_str', '佚名')
    year = meta.get('year', 'n.d.')
    title = meta.get('title', '')
    # 清除 Zotero metadata 中可能残留的 HTML 标签（如 <i>, <em>, <b>）
    title = re.sub(r'<[^>]+>', '', title)
    journal = meta.get('publicationTitle', '')
    volume = meta.get('volume', '')
    issue = meta.get('issue', '')
    pages = meta.get('pages', '')
    is_cn = meta.get('is_chinese', True)

    if is_cn:
        vi = f"第{issue}期" if issue else ""
        return f"{author},{year},《{title}》,《{journal}》{vi}。"
    else:
        iss = f"({issue})" if issue else ""
        vi = f"{volume}{iss}" if volume else ""
        pp = f":{pages}" if pages else ""
        return f'{author} {year},"{title}." *{journal}* {vi}{pp}.'


# ═══════════════════════════════════════════════
# 主流程
# ═══════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(description="引文三向交叉核验")
    parser.add_argument("--draft", required=True, help="final_draft.md 路径")
    parser.add_argument("--metadata", required=True, help="metadata.json 路径")
    parser.add_argument("--output", default=None, help="报告输出路径（默认 stdout）")
    args = parser.parse_args()

    with open(args.draft, 'r', encoding='utf-8') as f:
        md_text = f.read()
    with open(args.metadata, 'r', encoding='utf-8') as f:
        metadata_list = json.load(f)

    body, ref_section = split_body_and_references(md_text)
    if not ref_section:
        print('⚠️ 未找到参考文献区段，请确认 final_draft.md 中包含"参考文献"标题行', file=sys.stderr)

    text_cites = extract_text_citations(body)
    ref_entries = parse_reference_entries(ref_section)

    # --- 正文引文去重（同作者+年份只保留首次，记录出现次数）---
    unique = OrderedDict()
    for tc in text_cites:
        key = f"{tc['author']}_{tc['year']}"
        if key not in unique:
            unique[key] = {**tc, 'count': 1}
        else:
            unique[key]['count'] += 1

    # ═══════ 三向比对 ═══════

    matched = []          # 正文→参考文献 成功
    missing_refs = []     # 正文引了，参考文献没列，但 metadata 有 → 可补
    ghosts = []           # 正文引了，Zotero 也没有 → 幽灵

    for key, tc in unique.items():
        mt, obj = _match_citation_to_list(tc['author'], tc['year'], ref_entries)
        if mt:
            matched.append((tc, obj, mt))
            continue
        # 参考文献没有 → 尝试匹配 metadata
        mt2, obj2 = _match_citation_to_list(
            tc['author'], tc['year'], metadata_list, key_field='meta'
        )
        if mt2:
            missing_refs.append((tc, obj2))
        else:
            ghosts.append(tc)

    # 参考文献→正文：查找未被引用的条目（反向匹配）
    uncited = []
    # 收集已匹配的作者组 ID（如果主条目被引用，其 ——子条目也视为被引用）
    matched_group_ids = set()
    for ref in ref_entries:
        ref_author = ref.get('resolved_author', ref['author'])
        if ref_author in ('——', '—'):
            continue
        found = False
        ref_year = ref.get('year', '')
        ref_first = _first_author(ref_author)
        is_ref_cn = bool(re.search(r'[\u4e00-\u9fff]', ref_author))

        for key, tc in unique.items():
            if tc['year'] != ref_year:
                continue
            # 构造反向匹配：以引文为 cite，参考文献条目为 target
            mt, _ = _match_citation_to_list(tc['author'], tc['year'], [ref])
            if mt:
                found = True
                matched_group_ids.add(ref.get('author_group_id', -1))
                break

            # 额外检查：叙述型引文中的精确匹配
            if tc.get('cite_type') == 'narrative':
                tc_clean, _ = _normalize_author(tc['author'])
                if tc_clean == ref_author or ref_author == tc_clean:
                    found = True
                    matched_group_ids.add(ref.get('author_group_id', -1))
                    break
                # 叙述型引文的首作者匹配多作者条目
                tc_first = _first_author(tc['author'])
                if is_ref_cn and tc_first == ref_first:
                    ref_cn_count = _count_cn_authors(ref_author)
                    if ref_cn_count <= 1:
                        found = True
                        matched_group_ids.add(ref.get('author_group_id', -1))
                        break
                    elif '、' in tc_clean and tc_clean == ref_author:
                        found = True
                        matched_group_ids.add(ref.get('author_group_id', -1))
                        break

        if not found:
            # ——条目：如果其父组已被引用，则不标记为未引用
            gid = ref.get('author_group_id', -1)
            if ref.get('is_emdash_entry') and gid in matched_group_ids:
                continue
            uncited.append(ref)

    # 参考文献↔metadata 元数据一致性
    mismatches = []
    for ref in ref_entries:
        ref_author = ref.get('resolved_author', ref['author'])
        if ref_author in ('——', '—'):
            continue
        mt, meta = _match_citation_to_list(
            ref_author, ref['year'], metadata_list, key_field='meta'
        )
        if meta:
            meta_title = meta.get('title', '')
            ref_line = ref['full_line']
            # 检查标题是否出现在参考文献行中
            clean = meta_title.replace('《', '').replace('》', '')
            clean = clean.replace('"', '').replace('"', '').replace('"', '')
            if meta_title and clean and clean[:15] not in ref_line and ref_line[:15] not in clean:
                mismatches.append((ref, meta, f"标题可能不一致: Zotero「{meta_title[:35]}…」"))

    # ═══════ 括注引文时间排序检查 ═══════

    chrono_issues = []
    block_pat_check = re.compile(r'[（(]([^）)]*?\d{4}[a-z]?[^）)]*?)[）)]')
    for line_no, line in enumerate(body.split('\n'), 1):
        if line.strip().startswith('#'):
            continue
        for match in block_pat_check.finditer(line):
            block = match.group(1)
            parts = re.split(r'[;；]', block)
            # 收集每个括注内的 (author, year_str) 对
            cite_pairs = []
            for part in parts:
                part = part.strip()
                m = re.match(
                    r'(.+?)\s*[,，]\s*(\d{4}[a-z]?)(?:\s*[,，]\s*\d{4}[a-z]?)*'
                    r'(?:\s*[:：]\s*\d+(?:\s*[-–—]\s*\d+)?)?\s*$',
                    part
                )
                if m:
                    author = m.group(1).strip()
                    years = re.findall(r'\d{4}[a-z]?', part[len(author):])
                    # 检查同一作者的多年份是否按升序
                    if len(years) > 1:
                        year_nums = [int(re.match(r'\d{4}', y).group()) for y in years]
                        if year_nums != sorted(year_nums):
                            chrono_issues.append({
                                'line_no': line_no,
                                'citation': match.group(0),
                                'issue': f'同一作者 {author} 的年份未按升序: {",".join(years)}',
                            })
                    for y in years:
                        cite_pairs.append((author, y))
            # 检查不同引文间的年份是否大致按升序
            if len(cite_pairs) > 1:
                all_years = [int(re.match(r'\d{4}', y).group()) for _, y in cite_pairs]
                if all_years != sorted(all_years):
                    chrono_issues.append({
                        'line_no': line_no,
                        'citation': match.group(0),
                        'issue': f'括注内引文年份未按升序排列: {[f"{a},{y}" for a,y in cite_pairs]}',
                    })

    # ═══════ 输出报告 ═══════

    rpt = []
    rpt.append("=" * 60)
    rpt.append("引文三向交叉核验报告")
    rpt.append("=" * 60)
    rpt.append(f"\n📊 正文引文 {len(unique)} 条（去重）| "
               f"参考文献 {len(ref_entries)} 条 | "
               f"Zotero 元数据 {len(metadata_list)} 条\n")

    rpt.append(f"✅ 成功匹配: {len(matched)} 条")

    if missing_refs:
        rpt.append(f"\n🔴 正文引了但参考文献未列出: {len(missing_refs)} 条")
        rpt.append("   可从 metadata.json 自动补生成：\n")
        for tc, meta in missing_refs:
            rpt.append(f"   行 {tc['line_no']}: {tc['full_match']}")
            rpt.append(f"   → 补入: {_generate_ref(meta)}")
            rpt.append("")
    else:
        rpt.append("\n✅ 正文引文均已列入参考文献")

    if ghosts:
        rpt.append(f"\n🔴🔴 幽灵引文（Zotero 无记录）: {len(ghosts)} 条")
        rpt.append("   需 agent 调用 search_library 确认或删除：\n")
        for tc in ghosts:
            rpt.append(f"   行 {tc['line_no']}: {tc['full_match']}")
            rpt.append(f"   上下文: …{tc['line_text'][:80]}…")
            rpt.append("")
    else:
        rpt.append("\n✅ 无幽灵引文")

    if uncited:
        rpt.append(f"\n⚠️ 参考文献有但正文未引用: {len(uncited)} 条")
        rpt.append("   建议删除：\n")
        for ref in uncited:
            display_author = ref.get('resolved_author', ref['author'])
            emdash_tag = " [——续条目]" if ref.get('is_emdash_entry') else ""
            rpt.append(f"   {display_author},{ref['year']}{emdash_tag}: {ref['full_line'][:70]}…")
    else:
        rpt.append("\n✅ 参考文献均被正文引用")

    if mismatches:
        rpt.append(f"\n⚠️ 参考文献与 Zotero 元数据不一致: {len(mismatches)} 条")
        for ref, meta, issue in mismatches:
            rpt.append(f"   {ref['resolved_author']},{ref['year']}: {issue}")
    else:
        rpt.append("\n✅ 参考文献与 Zotero 元数据一致")

    if chrono_issues:
        rpt.append(f"\n⚠️ 括注引文时间排序问题: {len(chrono_issues)} 处")
        rpt.append("   建议按年份升序重新排列：\n")
        for ci in chrono_issues:
            rpt.append(f"   行 {ci['line_no']}: {ci['citation']}")
            rpt.append(f"   → {ci['issue']}")
            rpt.append("")
    else:
        rpt.append("\n✅ 括注引文时间排序正确")

    rpt.append("\n" + "=" * 60)
    total = len(missing_refs) + len(ghosts) + len(uncited) + len(mismatches) + len(chrono_issues)
    if total == 0:
        rpt.append("🎉 核验通过: 0 个问题")
    else:
        rpt.append(f"⚠️ 发现 {total} 个问题需处理")
        if ghosts:
            rpt.append(f"   其中 {len(ghosts)} 条幽灵引文需 agent 介入")
    rpt.append("=" * 60)

    report_text = "\n".join(rpt)

    if args.output:
        with open(args.output, 'w', encoding='utf-8') as f:
            f.write(report_text)
        print(f"报告已写入: {args.output}")
    else:
        print(report_text)

    sys.exit(1 if ghosts else 0)


if __name__ == "__main__":
    main()
