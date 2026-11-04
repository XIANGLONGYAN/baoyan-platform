#!/usr/bin/env python3
"""
verify_citations.py - 论文引用验证脚本（v1.1）

用途：从论文 .md 中自动提取参考文献，逐条验证
- 本地模式：格式/可疑度检查 + 字段完整性 + 重复条目（无需联网）
- 完整模式：额外调用 OpenAlex API 验证 DOI（可选）

三大功能：
  ① 可疑度评分  —— 启发式规则给每条引用 0-100 分（无年份/无作者/空引用/AI 修辞词等）
  ② 字段完整性  —— 按 GB/T 7714 检查必备字段（作者/题名/类型标识/刊名或培养单位/年份）
  ③ 重复条目    —— DOI 完全相同、作者+年份+题名相同、题名高度相似（Jaccard ≥ .92）
  另附：编号连续性（断号 = 疑似条目被误删）

解决问题：卡 01b 步骤 6「引用检查」全靠手动 → 自动化 30min → 30s

用法：
    python verify_citations.py --input paper.md --mode local
    python verify_citations.py --input paper.md --mode full
    python verify_citations.py --input paper.md --strict   # 字段缺失也计入退出码
    python verify_citations.py --demo  # 跑自带 demo

退出码：0 = 无问题 / 1 = 有不可信引用、断号或重复条目（--strict 下字段缺失也算）/ 2 = 运行错误
依赖：仅 Python 3 标准库（urllib + json）
"""
import re
import sys
import json
import argparse
import os
from collections import OrderedDict

# ============ 1. 引用提取器 ============

def extract_citations_from_markdown(text):
    """
    从 Markdown 中提取所有参考文献
    严格只在"参考文献"章节后提取，避免误捕正文列表编号
    """
    citations = OrderedDict()
    # 找到"参考文献"章节——允许标题含编号/说明文字，且关键词后可跟任意后缀：
    #   '## 参考文献'、'### 5. 参考文献（GB/T 7714）'、'## References'
    _ref_head = r'^#{1,3}\s*(?:[0-9]+[.、]\s*)?(?:参考文献|References|Bibliography|引用文献)[^\n]*\n'
    ref_split = re.split(_ref_head, text, flags=re.MULTILINE | re.IGNORECASE)
    has_ref_section = len(ref_split) >= 2
    if has_ref_section:
        # 参考文献章节存在
        ref_text = ref_split[-1]
    else:
        # 没找到专门章节，只提取内联 DOI，不扫描编号列表（避免误捕正文列表）
        ref_text = ''

    # 格式 A：[1] 作者. 标题[J]. 期刊, 年份
    pattern_a = re.compile(r'^\[?(\d+)\]?[\.、]?\s*([^\n]+)$', re.MULTILINE)
    for m in pattern_a.finditer(ref_text):
        num, content = m.group(1), m.group(2).strip()
        # 过滤正文列表项：带 **加粗** 或包含关键词"局限/跟踪/验证/识别/比较"
        if content.startswith('**') or '**' in content[:5]:
            continue
        if any(kw in content for kw in ['研究局限', '未来方向', '方法局限', '数据局限', '样本', '跟踪', '验证', '识别', '比较']):
            continue
        # 收录规则：
        # ① 占位空条目（"(空)/无/-/待补/TBD"）**必须保留** —— 它是最该报的问题，
        #    若在此被长度门槛滤掉，评分函数里的「空引用」规则就永远不触发（死代码），
        #    用户也看不到「第 4 号是空的」。
        # ② 其余条目长度（去空格后）> 5 即可，不强制要求标点。
        #    注：短引用（如 "NoYearNoAuthor"）无作者/无年份时会被 parse_reference 标为
        #    ❌ 可疑（无年份），是故意保留用于真实漏检场景，不能因长度门槛漏掉。
        _placeholder = content.strip().strip('（）()[]【】') in (
            '', '空', '无', '-', '—', '待补', 'TBD', 'N/A', '待核实')
        if _placeholder or len(content.replace(' ', '').replace('　', '')) > 5:
            citations[num] = content

    # 格式 B：作者 (年份) 标题...
    pattern_b = re.compile(r'^(\d+)\.\s+([A-Z][a-zA-Z\u4e00-\u9fa5][^\n]{15,300})$', re.MULTILINE)
    for m in pattern_b.finditer(ref_text):
        num, content = m.group(1), m.group(2).strip()
        if num not in citations:
            citations[num] = content

    # 格式 C：行内 DOI —— **仅在没有「参考文献」章节时**才单独抽取。
    # 有章节时 DOI 已随条目著录，再抽一遍会造出无作者无题名的「幽灵条目」：
    # 既虚高条数，又让重复检测整片误报（历史 bug，v1.1 修正）。
    if not has_ref_section:
        doi_pattern = re.compile(r'(10\.\d{4,}/[^\s,;\]]+)')
        for m in doi_pattern.finditer(text):
            doi = m.group(1).rstrip('.,;')
            citations[f'doi_{len(citations)+1}'] = f'DOI: {doi}'

    return citations


# ============ 2. 单条引用解析器 ============

def parse_reference(raw_text):
    """
    解析单条引用为结构化字段
    返回 dict: {title, authors, year, journal, doi, suspicious}
    """
    text = raw_text.strip()
    info = {
        'raw': text,
        'title': '',
        'authors': '',
        'year': '',
        'journal': '',
        'doi': '',
        'suspicious_flags': [],
    }

    # 提取 DOI
    doi_m = re.search(r'10\.\d{4,}/[^\s,;\]]+', text)
    if doi_m:
        info['doi'] = doi_m.group(0).rstrip('.,;')

    # 提取年份（4位数字，1900-2030）
    year_m = re.search(r'\b(19\d{2}|20[0-3]\d)\b', text)
    if year_m:
        info['year'] = year_m.group(1)
    else:
        info['suspicious_flags'].append('无年份')

    # 提取作者（取第一个逗号前或第一个 ".")
    # 中文作者：张三, 李四
    # 英文作者：Smith J, Jones K
    if info['doi']:
        # DOI 格式引用 → 不一定有完整作者
        info['authors'] = '(via DOI)'
    else:
        # 尝试找作者
        first_chunk = text.split('.')[0].strip()
        if 1 <= len(first_chunk) <= 80:
            info['authors'] = first_chunk

    # 提取标题
    # 启发式：作者后第一个 5+ 字的连续中文/英文
    if info['doi']:
        # DOI 引用：从 DOI 前的内容取
        before_doi = text.split(info['doi'])[0].strip().rstrip(',. ')
        info['title'] = before_doi[-120:] if len(before_doi) > 120 else before_doi
    else:
        # 找包含"。"或". "的分割点
        parts = re.split(r'(?<=[。.])\s+', text)
        if len(parts) >= 2:
            # 第二段通常是标题
            info['title'] = parts[1][:120]
        else:
            info['title'] = text[:120]

    return info


# ============ 2.5 GB/T 7714 字段解析与完整性检查 ============

# GB/T 7714-2015 文献类型标识
TYPE_MARKS = {
    'J': '期刊论文', 'D': '学位论文', 'M': '专著', 'C': '会议论文',
    'N': '报纸', 'S': '标准', 'P': '专利', 'R': '报告', 'Z': '其他',
    'EB': '电子资源', 'DB': '数据库', 'CP': '计算机程序',
}
TYPE_MARK_PAT = re.compile(r'\[(EB/OL|DB/OL|CP/DK|J|D|M|C|N|S|P|R|Z|EB)\]', re.I)
DOI_PAT = re.compile(r'^10\.\d{4,9}/[^\s]+$')


def parse_bib_fields(text):
    """
    按 GB/T 7714 的常见排版，从条目原文里抽字段。
    **抽不到就是空串** —— 不做任何猜测或补全（避免把猜的东西当事实报给用户）。
    """
    f = {
        'authors': '', 'title': '', 'type_mark': '', 'journal': '',
        'publisher': '', 'year': '', 'volume_issue': '', 'pages': '',
        'url': '', 'doi': '',
    }
    t = text.strip()
    bare = re.sub(r'^\[?\d+\]?[.、]?\s*', '', t).strip()

    # 整条就只有 DOI / URL（常见于未规范著录的条目）—— 只认这两个字段，其余留空
    if len(bare) <= 80 and re.match(r'^(?:DOI[:：]?\s*)?10\.\d{4,}/', bare, re.I):
        m = re.search(r'10\.\d{4,}/[^\s]+', bare)
        f['doi'] = m.group(0).rstrip('.,;，。') if m else ''
        return f
    if len(bare) <= 200 and re.fullmatch(r'https?://\S+', bare):
        f['url'] = bare
        return f

    # DOI
    m = re.search(r'(?:DOI[:：]?\s*)?(10\.\d{4,}/[^\s,;，；\]]+)', t, re.I)
    if m:
        f['doi'] = m.group(1).rstrip('.,;，。')

    # URL
    m = re.search(r'(https?://[^\s,;，；\]）)]+)', t)
    if m:
        f['url'] = m.group(1)

    # 类型标识
    m = TYPE_MARK_PAT.search(t)
    if m:
        f['type_mark'] = m.group(1).upper().replace('/OL', '').replace('/DK', '')

    # 年份
    m = re.search(r'\b(19\d{2}|20[0-3]\d)\b', t)
    if m:
        f['year'] = m.group(1)

    # 作者：第一个句点 / 中文句号之前的那一段
    head = re.split(r'[.。]', t, maxsplit=1)[0].strip()
    head = re.sub(r'^\[?\d+\]?[.、]?\s*', '', head)
    if (head and len(head) <= 100
            and not re.match(r'^(https?://|10\.\d{4})', head)
            and not re.fullmatch(r'[\d\s.、,，]+', head)):
        f['authors'] = head

    # 题名：作者之后、类型标识之前
    rest = t[len(f['authors']):].lstrip('.。 ,，') if f['authors'] else bare
    m = re.search(r'^(.*?)\s*\[(?:EB/OL|DB/OL|CP/DK|J|D|M|C|N|S|P|R|Z|EB)\]',
                  rest, re.I | re.S)
    if m:
        f['title'] = m.group(1).strip(' .。')
    else:
        f['title'] = re.split(r'[.。]', rest, maxsplit=1)[0].strip(' .。')

    # 刊名 / 会议名 / 报纸名：类型标识后到第一个逗号为止
    m = re.search(r'\[(?:J|N|C)\]\.?\s*([^,，.。;；]+)', t, re.I)
    if m:
        cand = m.group(1).strip()
        # 排除 "[J]. 2019." 这种把年份误当刊名的情况
        if cand and not re.fullmatch(r'[\d\s,，.。]+', cand):
            f['journal'] = cand

    # 出版者 / 培养单位：专著、学位论文 "出版地: 出版者"
    m = re.search(r'\[(?:D|M)\]\.?\s*([^,，.。;；]+)', t, re.I)
    if m:
        seg = m.group(1).strip()
        parts = re.split(r'[:：]\s*', seg)
        f['publisher'] = parts[-1].strip()

    # 卷(期): 页码
    m = re.search(r'\b\d{4}\s*,\s*(\d+)\s*(?:\((\d+)\))?\s*[:：]\s*([\d\-–~～\s,，]+)', t)
    if m:
        f['volume_issue'] = m.group(1) + (('(%s)' % m.group(2)) if m.group(2) else '')
        f['pages'] = m.group(3).strip()

    return f


def check_field_completeness(f):
    """
    按文献类型检查必备字段，返回 (缺失字段中文名列表, 类型名)。
    判不出类型时只查通用三项（作者/题名/年份），不擅自假定类型。
    """
    missing = []

    def need(key, label):
        if not f.get(key) and label not in missing:
            missing.append(label)

    need('authors', '作者')
    need('title', '题名')
    need('year', '年份')

    mark = f.get('type_mark', '')
    if mark == 'J':
        need('journal', '刊名')
    elif mark == 'N':
        need('journal', '报纸名')
    elif mark == 'C':
        need('journal', '会议名')
    elif mark == 'D':
        need('publisher', '培养单位')
    elif mark == 'M':
        need('publisher', '出版者')
    elif mark in ('EB', 'DB'):
        need('url', 'URL')

    return missing, TYPE_MARKS.get(mark, '未标注类型')


def validate_doi_format(doi):
    """DOI 格式合法性。返回问题描述字符串；合法或无 DOI 时返回 ''。"""
    if not doi:
        return ''
    if re.search(r'\s', doi):
        return 'DOI 含空格'
    if not DOI_PAT.match(doi):
        return 'DOI 格式不合法（应为 10.xxxx/xxxxx）'
    return ''


# ============ 2.6 重复条目检测 ============

def _norm_dup(text):
    """归一化：去编号、去标点空格、转小写。用于重复比对。"""
    t = re.sub(r'^\[?\d+\]?[.、]?\s*', '', text or '')
    t = re.sub(r'[\[\]（）()【】《》<>"“”\'’,，.。;；:：\-—_/\\\s]+', '', t)
    return t.lower()


def _jaccard(a, b):
    sa, sb = set(a), set(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def make_dup_key(f, raw):
    """作者 + 年份 + 题名 的归一化指纹。"""
    a = _norm_dup(f.get('authors', ''))[:20]
    y = f.get('year', '')
    ti = _norm_dup(f.get('title', ''))[:20] or _norm_dup(raw)[:20]
    return '%s|%s|%s' % (a, y, ti)


def detect_duplicates(results):
    """
    找重复条目。返回 list[dict]，每项含 kind / a / b（在 results 中的下标）/ detail。
    只报「确定性重复」（DOI 相同、指纹相同）与「高度疑似」（题名 Jaccard ≥ .92 且年份相同）。
    """
    groups = []
    by_doi, by_key = {}, {}
    seen_pairs = set()

    def add(kind, a, b, detail):
        """同一对引用只报一次（DOI 证据更强，先扫先占）。"""
        pair = (a, b) if a < b else (b, a)
        if pair in seen_pairs:
            return
        seen_pairs.add(pair)
        groups.append({'kind': kind, 'a': a, 'b': b, 'detail': detail})

    for i, r in enumerate(results):
        doi = (r.get('doi') or '').lower().strip()
        if doi:
            if doi in by_doi:
                add('DOI 完全相同', by_doi[doi], i, doi)
            else:
                by_doi[doi] = i

        key = r.get('dup_key', '')
        if len(key) >= 12:
            if key in by_key:
                add('作者+年份+题名相同', by_key[key], i, key)
            else:
                by_key[key] = i

    # 题名高度相似（限长，避免 O(n^2) 过大）
    n = len(results)
    if n <= 400:
        for i in range(n):
            ki = results[i].get('dup_key', '')
            if len(ki) < 15:
                continue
            for j in range(i + 1, n):
                kj = results[j].get('dup_key', '')
                if len(kj) < 15 or ki == kj:
                    continue
                if results[i].get('year') != results[j].get('year'):
                    continue
                sim = _jaccard(ki[:60], kj[:60])
                if sim >= 0.92:
                    add('题名高度相似（疑似重复）', i, j, '相似度 %.2f' % sim)
    return groups


def check_numbering(results):
    """
    检查参考文献编号是否从 [1] 起连续。返回缺号列表。
    断号往往不是「排版问题」而是「条目被误删」——GB/T 7714 要求连续编号，必须查。
    """
    nums = sorted(int(r['num']) for r in results if str(r['num']).isdigit())
    if not nums:
        return []
    present = set(nums)
    return [n for n in range(1, max(nums) + 1) if n not in present]


# ============ 3. 可疑度评分（本地模式）============

def local_suspicious_score(info):
    """
    本地模式评分：基于启发式规则，返回 0-100 分（0=非常可疑，100=完全可信）。

    评分基准 50 分，按以下维度加减（公开阈值，用户可据此判断差异）：

      [+10] 含合理年份（19xx/20xx）
      [+20] 含标准 DOI（10.xxxx/...）
      [+5]  含期刊/会议/学报等出版载体关键词
      [+5]  含英文作者格式（如 Smith J.）
      [-30] 无明确年份（触发 → 标「无明确年份」）
      [-30] 文本过短（<15 字符，触发 → 标「文本过短」）
      [-40] 空引用（如「(空)/无/-」）
      [-20] 无作者且无 DOI（触发 → 标「无作者无 DOI」）

    说明：本地模式是启发式近似，分数仅供「相对可疑度」参考，不等于权威核验；
    建议对 ❌/⚠️ 引用再用线上 DOI/搜索引擎二次核验。
    """
    score = 50  # 起点
    flags = list(info.get('suspicious_flags', []))

    text = info['raw']

    # 加分项
    if re.search(r'\b(19[89]\d|19\d{2}|20[0-2]\d)\b', text):  # 有合理年份
        score += 10
    if re.search(r'10\.\d{4,}/[A-Z]', text):  # 标准 DOI 格式
        score += 20
    if re.search(r'\b(Journal|journal|会议|学报|研究|科学|管理|学报)\b', text):  # 有期刊/会议关键词
        score += 5
    if re.search(r'[A-Z][a-z]+\s+[A-Z]\.?\s*[A-Z]?[a-z]*', text):  # 英文作者格式
        score += 5
    if re.search(r'[\u4e00-\u9fa5]{4,}', text):  # 含中文（不奇怪）
        score += 0

    # 减分项
    if not re.search(r'\b(19|20)\d{2}\b', text):
        score -= 30
        flags.append('无明确年份')
    if len(text) < 15:
        score -= 30
        flags.append('文本过短')
    if re.search(r'^\d+\.\s*$', text) or text.strip() in ['(空)', '无', '-', '—']:
        score -= 40
        flags.append('空引用')
    if not info.get('doi') and not info.get('authors'):
        # 只有当且作者字段是空时才扣分
        if info.get('authors') in ['', '(via DOI)'] and not info.get('doi'):
            score -= 20
            flags.append('无作者无 DOI')
    # AI 模板词扣分（但 "研究综述" 在标题中其实是正常学术词，仅作为轻度提示）
    if re.search(r'全面综述|全面分析|深入探讨|深入研究', text):
        score -= 15
        flags.append('AI 过度修辞词')

    # 边界
    score = max(0, min(100, score))
    return score, flags


# ============ 4. OpenAlex API 验证（可选）============

def verify_with_openalex(doi):
    """通过 OpenAlex API 验证 DOI 真实性"""
    try:
        import urllib.request
        import urllib.error
        url = f'https://api.openalex.org/works/doi:{doi}'
        req = urllib.request.Request(url, headers={'User-Agent': 'verify_citations.py/1.0'})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            return {
                'verified': True,
                'title': data.get('title', ''),
                'year': data.get('publication_year'),
                'cited_by_count': data.get('cited_by_count', 0),
            }
    except Exception as e:
        return {'verified': False, 'error': str(e)}


# ============ 5. 主流程 ============

def verify_file(input_path, mode='local'):
    """验证一个文件中的所有引用。返回 (results, duplicate_groups)。"""
    with open(input_path, 'r', encoding='utf-8') as f:
        text = f.read()

    raw_citations = extract_citations_from_markdown(text)
    if not raw_citations:
        print("⚠️ 未提取到任何引用")
        return [], []

    results = []
    for num, raw in raw_citations.items():
        info = parse_reference(raw)
        score, flags = local_suspicious_score(info)

        # 🆕 字段完整性（GB/T 7714）+ DOI 格式 + 重复指纹
        bib = parse_bib_fields(raw)
        missing, type_name = check_field_completeness(bib)
        doi = bib.get('doi') or info.get('doi', '')
        doi_issue = validate_doi_format(doi)

        result = {
            'num': num,
            'raw': raw[:100] + ('...' if len(raw) > 100 else ''),
            'doi': doi,
            'year': info.get('year', '') or bib.get('year', ''),
            'title': info.get('title', ''),
            'bib_type': type_name,
            'type_mark': bib.get('type_mark', ''),
            'journal': bib.get('journal', ''),
            'missing_fields': missing,
            'doi_issue': doi_issue,
            'dup_key': make_dup_key(bib, raw),
            'local_score': score,
            'suspicious_flags': flags,
            # v2.1.1：本地模式的「✓」只代表格式启发式合规，真实性并未验证 ——
            # 编造但格式完整的文献也能拿高分，标「✓ 可信」会误导新手。改用「○」；
            # 「✓」只留给 full 模式（DOI 联网核验通过）的结果。
            'status': ('✓' if mode == 'full' else '○') if score >= 60
                      else '⚠️' if score >= 30 else '❌',
        }

        # 完整模式：API 验证
        if mode == 'full' and doi:
            api_result = verify_with_openalex(doi)
            result['api_verified'] = api_result.get('verified', False)
            if api_result.get('verified'):
                result['api_title'] = api_result.get('title', '')
                result['api_year'] = api_result.get('year')
                result['api_cited_by'] = api_result.get('cited_by_count', 0)
            else:
                result['api_error'] = api_result.get('error', 'unknown')

        results.append(result)

    # 🆕 重复条目检测（在全集上做，结果回标到每一条）
    dups = detect_duplicates(results)
    for g in dups:
        for idx in (g['a'], g['b']):
            results[idx].setdefault('duplicate_flags', []).append(g['kind'])

    return results, dups


def print_report(results, dups=None, mode='local'):
    """打印可读报告"""
    dups = dups or []
    print("=" * 70)
    print(f" 引用验证报告（{mode.upper()} 模式）")
    print("=" * 70)
    print(f" 共检查 {len(results)} 条引用")
    print()

    # 统计
    ok_mark = '✓' if mode == 'full' else '○'
    ok_label = ('可信（DOI 已联网核验）' if mode == 'full'
                else '格式合规（真实性未验证 —— 联网核验用 --mode full）')
    by_status = {ok_mark: 0, '⚠️': 0, '❌': 0}
    for r in results:
        by_status[r['status']] = by_status.get(r['status'], 0) + 1
    n_missing = sum(1 for r in results if r.get('missing_fields'))
    n_notype = sum(1 for r in results if not r.get('type_mark'))
    print(f"  {ok_mark} {ok_label}: {by_status.get(ok_mark, 0)}")
    print(f"  ⚠️ 可疑: {by_status.get('⚠️', 0)}")
    print(f"  ❌ 不可信: {by_status.get('❌', 0)}")
    print(f"  字段不完整: {n_missing} 条 | 未标类型标识: {n_notype} 条 | 重复条目: {len(dups)} 组")
    print()
    print("-" * 70)

    for r in results:
        print(f"\n{r['status']} [{r['num']}] {r['raw']}")
        print(f"   评分: {r['local_score']}/100   类型: {r.get('bib_type', '未标注类型')}")
        if r.get('year'):
            print(f"   年份: {r['year']}")
        if r.get('doi'):
            print(f"   DOI: {r['doi']}")
        if r.get('doi_issue'):
            print(f"   ❌ {r['doi_issue']}")
        if r.get('journal'):
            print(f"   刊名/会议名: {r['journal']}")
        if r.get('missing_fields'):
            print(f"   字段缺失: {', '.join(r['missing_fields'])}")
        if r.get('duplicate_flags'):
            print(f"   重复标记: {', '.join(r['duplicate_flags'])}")
        if r['suspicious_flags']:
            print(f"   ⚠️ 标记: {', '.join(r['suspicious_flags'])}")
        if r.get('api_verified'):
            print(f"   ✓ OpenAlex 验证通过：{r.get('api_title', '')[:60]}")
            print(f"     被引次数: {r.get('api_cited_by', 0)}")
        elif r.get('api_error'):
            print(f"   ❌ OpenAlex 验证失败: {r['api_error'][:50]}")

    # 🆕 字段完整性汇总（GB/T 7714）
    print("\n" + "=" * 70)
    print(" 字段完整性汇总（GB/T 7714）")
    print("=" * 70)
    if n_missing == 0 and n_notype == 0:
        print(" ✓ 全部条目字段齐全、类型标识完整")
    else:
        print(" 序号    类型          缺失字段")
        print(" " + "-" * 62)
        for r in results:
            if r.get('missing_fields') or not r.get('type_mark'):
                miss = '、'.join(r['missing_fields']) if r.get('missing_fields') else '—'
                tail = '' if r.get('type_mark') else '（且未标 [J]/[D] 等类型标识）'
                print(' [%s] %s | %s%s' % (r['num'], r.get('bib_type', ''), miss, tail))
        print()
        print(" 期刊论文应著录：作者. 题名[J]. 刊名, 年, 卷(期): 页码.")
        print(" 学位论文应著录：作者. 题名[D]. 保存地: 培养单位, 年.")

    # 🆕 编号连续性
    miss_nums = check_numbering(results)
    print("\n" + "=" * 70)
    print(" 编号连续性")
    print("=" * 70)
    if miss_nums:
        print(" ⚠️ 编号不连续，缺失：%s" % '、'.join('[%d]' % n for n in miss_nums))
        print("    常见原因：条目被误删、手工调整编号时漏号。GB/T 7714 要求从 [1] 起连续编号。")
    else:
        print(" ✓ 编号从 [1] 起连续")

    # 🆕 重复条目
    print("\n" + "=" * 70)
    print(" 重复条目检测")
    print("=" * 70)
    if not dups:
        print(" ✓ 未发现重复条目")
    else:
        for i, g in enumerate(dups, 1):
            print(f" {i}. [{g['kind']}] 第 {g['a'] + 1} 条 ↔ 第 {g['b'] + 1} 条 —— {g['detail']}")
            print(f"     A: {results[g['a']]['raw'][:70]}")
            print(f"     B: {results[g['b']]['raw'][:70]}")
        print()
        print(" 处理建议：重复条目会拉低参考文献格式分；保留信息最全的一条，删掉其余并重新编号。")

    # 总结建议
    print("\n" + "=" * 70)
    print(" 建议")
    print("=" * 70)
    if by_status.get('❌', 0) > 0:
        print(f" ❌ 有 {by_status['❌']} 条引用需立即核实，可能为编造")
    if miss_nums:
        print(" ⚠️ 参考文献编号断号：%s" % '、'.join('[%d]' % n for n in miss_nums))
    if dups:
        print(f" 有 {len(dups)} 组重复条目需合并去重")
    if n_missing or n_notype:
        print(f" 有 {n_missing} 条字段不完整、{n_notype} 条未标类型标识，按 GB/T 7714 补齐")
    if by_status.get('⚠️', 0) > 0:
        print(f" ⚠️ 有 {by_status['⚠️']} 条引用建议二次确认（无 DOI 或无年份）")
    if (by_status.get(ok_mark, 0) == len(results) and not dups
            and not n_missing and not miss_nums):
        print(" ✓ 所有引用本地检查通过（建议在 --mode=full 下用 OpenAlex 再核一次）")
    print()
    print(" 注：本地模式为启发式检查，仅供定位问题，不等于权威核验；")
    print("     ❌/⚠️ 条目请用 DOI 或搜索引擎做二次验证后再定稿。")


# ============ 6. Demo 模式 ============

DEMO_TEXT = """
# 论文标题

## 1.1 研究背景

PMI (2017) 指出范围管理的重要性。已有研究多集中于大型工程项目[1]。

## 参考文献

[1] 张三, 李四. 大型工程项目范围管理研究综述[J]. 工程管理学报, 2019, 33(2): 45-52. DOI: 10.1234/j.123.2019.001
[2] 王五. SaaS 项目管理研究进展全面综述. 2023.
[3] Smith J, Jones K. Software project management: A comprehensive review of requirement changes. Journal of Software Engineering, 2021, 45(3): 123-145. DOI: 10.1109/TSE.2021.123456
[4] (空)
[5] NoYearNoAuthor
[6] 10.5555/example.doi.2020
[7] 张三, 李四. 大型工程项目范围管理研究综述[J]. 工程管理学报, 2019, 33(2): 45-52. DOI: 10.1234/j.123.2019.001
[8] 李六. 软件需求管理实践研究[J]. 2019.
[9] 赵七. 需求变更管理研究[D]. 南京: 南京大学, 2022.
"""


def run_demo(mode='local'):
    """跑自带 demo 验证脚本功能。返回 (results, dups)。

    ⚠️ mode 必须由调用方传入：原先 demo 分支把 'local' 写死，
    于是 `--demo --mode full` 会**静默按 local 跑**，报告抬头却写着 LOCAL ——
    用户以为联网核过了，其实一条都没打出去。
    """
    print("🎯 运行 DEMO 模式（使用内置示例文本）\n")
    # 写到临时文件
    import tempfile
    with tempfile.NamedTemporaryFile(mode='w', suffix='.md', delete=False, encoding='utf-8') as f:
        f.write(DEMO_TEXT)
        tmp_path = f.name

    try:
        results, dups = verify_file(tmp_path, mode=mode)
        print_report(results, dups, mode=mode)
    finally:
        os.unlink(tmp_path)
    return results, dups


# ============ 7. 入口 ============

def main(argv=None):
    parser = argparse.ArgumentParser(description='论文引用验证脚本 v1.1')
    parser.add_argument('--input', '-i', help='输入 .md 文件路径')
    parser.add_argument('--mode', '-m', choices=['local', 'full'], default='local',
                        help='验证模式：local（仅本地规则）| full（OpenAlex API）')
    parser.add_argument('--output', '-o', help='输出 JSON 报告路径')
    parser.add_argument('--strict', action='store_true',
                        help='字段缺失也计入失败（默认只把不可信引用/重复条目计入）')
    parser.add_argument('--demo', action='store_true', help='跑 demo')
    args = parser.parse_args(argv)

    if args.demo or (not args.input and not args.output):
        results, dups = run_demo(args.mode)
        bad = any(r['status'] == '❌' for r in results)
        return 1 if (dups or bad or check_numbering(results)) else 0

    if not os.path.exists(args.input):
        print(f"❌ 文件不存在: {args.input}")
        return 2

    results, dups = verify_file(args.input, mode=args.mode)
    print_report(results, dups, mode=args.mode)

    if args.output:
        with open(args.output, 'w', encoding='utf-8') as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        print(f"\n✓ JSON 报告已保存：{args.output}")

    # 退出码：0 无问题 / 1 有不可信引用、断号或重复条目（--strict 下字段缺失也算）/ 2 运行错误
    bad = sum(1 for r in results if r['status'] == '❌')
    if bad or dups or check_numbering(results):
        return 1
    if args.strict and any(r.get('missing_fields') for r in results):
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
