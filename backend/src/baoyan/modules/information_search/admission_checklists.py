"""Ground application details in the current university or department notice."""
import re

from baoyan.web_sources import official_url
from .official import SCHOOL_DOMAINS
from .workflow_fallback import asks_for_materials, policy_period, term


_CAPTION = re.compile(
    r'(?m)^[ \t　]*(?:[一二三四五六七八九十]+、)?(?:(?:报名|申请)?材料清单|(?:需要|需|须)?提交的?材料(?:包括|如下))'
    r'(?:（请按(?:照)?以下顺序整理成一个PDF(?:文档|文件)提交）)?[：:][ \t　]*\r?$')
_END = re.compile(r'(?:[（(][一二三四五六七八九十]+[）)]|\d{1,2}[.．、]|[一二三四五六七八九十]+、)'
                  r'\s*(?:资格审查|资格审核|复试|考核|面试|录取)(?:要求|安排|工作|程序)?[：:]?')


def conflicting_year(text, year):
    return bool(set(re.findall(r'(?<!\d)(20\d{2})\s*[级年届]', text)) - {year})


def material_referral(data, goal, question):
    """Return the school's actual hand-off instruction when no list was verified."""
    from .admission_documents import safe_publication_text
    from .official import institution_domain, school_owns_page, split_site_labels
    from .workflow_fallback import school_policy_query

    if (data.get('selected_platforms') != ['official'] or data.get('answer_blocks')
            or data.get('synthesis_materials') or len(data.get('cards', [])) != 1
            or not school_policy_query(goal, question).endswith(' 报名材料')):
        return
    school = term(goal, 'school')
    year = policy_period(goal).removesuffix('年')
    if (not re.fullmatch(r'20\d{2}', year) or year not in question
            or conflicting_year(term(goal, 'content'), year)
            or re.search('对比|校内|专项|直博|学院|统考|夏令营', term(goal, 'content'))):
        return
    card, = data['cards']
    doc = next((d for d in data.get('documents', []) if d['doc_id'] == card['doc_id']), None)
    if (not doc or doc['doc_id'] not in data.get('displayed_doc_ids', [])
            or doc.get('school_reference') or doc.get('goal_id') != goal['goal_id']
            or doc.get('platform') != 'official' or doc.get('retrieval_method') not in ('browser', 'official_reader')
            or doc.get('text_truncated') is not False or card.get('text_truncated') is not False
            or doc.get('body') != card.get('read_text') or not official_url(doc['url'])
            or any(doc.get(k) != card.get(k) for k in ('url', 'title', 'goal_id', 'platform', 'retrieval_method'))):
        return
    body = doc['body']
    title = re.sub(r'\s+', '', doc['title'])
    headline, labels = split_site_labels(title, '')
    page = dict(title=title, site_labels=labels, text=body, url=doc['url'])
    domain = institution_domain(doc['url'])
    if (not school_owns_page(page, school) or any(d == domain and s != school for s, d in SCHOOL_DOMAINS.items())
            or not re.match(r'^(?:关于)?(?:' + year + '年)?' + re.escape(school) + r'(?:关于)?(?:' + year
                            + r'年)?(?:各院系)?接收', headline)
            or set(re.findall(r'20\d{2}', title)) != {year} or not re.search('推荐免试|推免', headline)
            or not re.search(r'(?:通知|公告|办法|章程|简章)$', headline)
            or re.search('专项|夏令营|直博|博士|补录|作废|更正|撤销|延期|名单|结果|公示|补充', title)
            or re.search('已失效|征求意见稿|撤销|已作废|仅限|只适用|仅适用|材料免交|无需提交', body)
            or not safe_publication_text(body)):
        return
    # Only complete, self-contained instructions. Never infer an item or date
    # from a general eligibility requirement or a nearby registration deadline.
    matches = re.findall(
        r'(?m)^[ \t　]*(?:[（(]\d+[）)]|\d+[.、．])?[ \t　]*((?:'
        r'(?:具备推免生资格的应届本科毕业生|申请人|考生)(?:请|须|需|应)?联系(?:招生|报考)学院提交'
        r'(?:审核|申请|报名)材料(?:（联系方式见(?:招生|报考)学院通知公告）)?'
        r'|(?:申请|报名)?材料提交要求详见学院(?:（所、中心）)?网站公布的相关通知'
        r'|(?:(?:各学院|各学部（学院）|各招生单位)将(?:分批次)?审核“(?:我校接收)?推免生预?报名系统”申请信息，)?'
        r'(?:具体时间安排及)?报名所需材料详见“(?:预推免|推免生预?)报名系统”'
        r')。)[ \t　\r]*$', body)
    if len(matches) == 1:
        return doc, matches[0]


def restore_cited_details(data, goal, question):
    """Replace a lone list heading or dangling 'above' with its already cited text."""
    from .admission_documents import safe_publication_text

    blocks = data.get('answer_blocks', [])
    if len(blocks) != 1 or data.get('selected_platforms') != ['official']:
        return
    block = blocks[0]
    text = block['text'].strip()
    conditions = (re.search('申请条件|报名条件|接收条件|什么条件|哪些条件', question)
                  and re.fullmatch(r'[^。！？：:\n]{0,85}(?:列出|列明|包括|有|规定了?)'
                                   r'(?:以下)?(?:[一二两三四五六七八九十\d]+项)?(?:申请|报名|接收)?条件[。:：]?', text))
    materials = ('材料' in question and re.fullmatch(
        r'(?:上述|以上|这些)材料(?:须|需|应)?按要求提交(?:，[^。！？\n]{0,45})?。?', text))
    if (not (conditions or materials) or block['goal_id'] != goal['goal_id']
            or term(goal, 'stage') not in ('', '推免', '保研', '推荐免试', '推免（保研）')
            or any(term(goal, k) for k in ('direction', 'focus', 'exclusions'))
            or re.search('不看|不要|仅看|只要|对比|比较|统考|直博|专项|夏令营', question)):
        return
    refs = block['citations']
    if not refs or len({r['doc_id'] for r in refs}) != 1:
        return
    did = refs[0]['doc_id']
    source = data.get('synthesis_materials', {}).get(did, {})
    card = next((c for c in data.get('cards', []) if c['doc_id'] == did), None)
    if (not card or did not in data.get('displayed_doc_ids', []) or card.get('platform') != 'official'
            or card.get('retrieval_method') not in ('browser', 'official_reader') or card.get('text_truncated') is not False
            or any(source.get(k) != card.get(k) for k in ('platform', 'doc_id', 'goal_id', 'title', 'url'))
            or card.get('goal_id') != block['goal_id'] or not official_url(card['url'])
            or not re.search('推荐免试|推免', card['title']) or any(r['url'] != card['url'] for r in refs)
            or re.search('统考|专项|夏令营|公示|名单|失效|撤销|作废|更正', card['title'])):
        return
    ids = {r['evidence_id'] for r in refs}
    if not any(set(c['evidence_ids']) == ids for c in source.get('contributions', [])):
        return
    quotes = [e['quote'].strip() for e in source['evidence'] if e['evidence_id'] in ids]
    passage = '\n'.join(quotes)
    # Keep the citation set unchanged. No intervening exception may be skipped.
    body = card.get('read_text') or ''
    if (len(quotes) != len(ids) or len(passage) > 720 or not safe_publication_text(passage)
            or re.search(r'http|[<>@]|统考|夏令营|专项|仅限|名单|截图', passage)
            or any(not q or q not in body for q in quotes)):
        return
    compact = re.sub(r'\s+', '', passage)
    original = re.sub(r'\s+', '', body)
    if original.count(compact) != 1:
        return
    if conditions:
        if (not 3 <= len(quotes) <= 11 or not re.fullmatch(
                r'(?:[一二三四五六七八九十]+、)?(?:申请|报名|接收)条件[：:]?', quotes[0])
                or re.match(r'\d+[.．、]', original.split(compact, 1)[1])
                or not all(re.fullmatch(rf'{i}[.．、]\s*\D.+[。；;]', q)
                           for i, q in enumerate(quotes[1:], 1))):
            return
        passage = re.sub(r'^[一二三四五六七八九十]+、', '', passage)
    else:
        if len(quotes) != 1 or passage.count('、') < 2 or not re.fullmatch(
                r'(?:\d+[.、．]\s*材料提交。)?(?:考生|申请人)(?:须|应|需)(?:按要求)?提交'
                r'(?:报考|申请|报名)?材料，?包括[：:]?[^。！？\n]+。', passage):
            return
        passage = re.sub(r'^\d+[.、．]\s*材料提交。', '', passage)
    block['text'] = passage


def _submission_step(body):
    """Keep the stated hand-in event, never infer a date from an adjacent step."""
    from .admission_documents import safe_publication_text
    from .admission_evidence import submission_stage

    if (not safe_publication_text(body) or re.search(
            r'截止|延期|更正|补交|分批|作废|撤销|最迟|最晚|[月日].{0,15}(?:提交|上传|递交|寄送)', body)):
        return
    step = submission_stage(body)
    headings = list(re.finditer(
        r'(?m)^[ \t]*(?:\d{1,2}[.、．]\s*)?((?:申请人|考生)须在(?:预)?报名时(?:提交|上传)'
        r'|现场复试考生在复试报到时需交验)以下(?:书面)?材料[：:][ \t\r]*$', body))
    if step and not headings:
        section = step
    elif not step and len(headings) == 1:
        section = headings[0][0].strip()
        after = body[headings[0].end():].lstrip()
        if not re.match(r'(?:①|[（(]1[）)]|1[.、．])', after):
            return
    else:
        return
    if body.count(section) != 1:
        return
    context = body[:body.index(section)].rstrip().splitlines()
    prior = [line.strip() for line in context if line.strip()]
    heading = next((line for line in reversed(prior) if re.match(r'^[一二三四五六七八九十]+、', line)), '')
    if (not re.search('流程|程序|办理|申请|报名', heading)
            or re.search('专项|仅限|直博|博士|补报|本校生|外校生|夏令营|退役|支教|单独|联合培养',
                         heading + ''.join(prior[-1:]))):
        return
    return section


def restore_submission_step(data, goal, prior):
    """Answer a short timing follow-up from one currently displayed campus charter."""
    if (data.get('application_topic') != '材料提交截止时间' or data.get('selected_platforms') != ['official']
            or data.get('answer_blocks') or data.get('synthesis_materials')):
        return
    school = term(goal, 'school')
    domain = SCHOOL_DOMAINS.get(school)
    year = policy_period(goal).removesuffix('年')
    if not domain or not re.fullmatch(r'20\d{2}', year):
        return
    for scope in (prior, goal):
        if (scope.get('goal_id') != goal['goal_id'] or term(scope, 'school') != school
                or policy_period(scope).removesuffix('年') != year or term(scope, 'platforms') != 'official'
                or term(scope, 'stage') not in ('', '推免', '推免（保研）', '推荐免试')
                or any(term(scope, k) for k in ('department', 'direction', 'exclusions', 'focus'))
                or conflicting_year(term(scope, 'content'), year)
                or re.search('专项|直博|博士|学院|研究院|统考|夏令营|竞赛|退役|支教', term(scope, 'content'))):
            return
    docs = {doc['doc_id']: doc for doc in data.get('documents', [])}
    candidates = []
    for card in data.get('cards', [])[:10]:
        doc = docs.get(card['doc_id'])
        if (not doc or doc['doc_id'] not in data.get('displayed_doc_ids', [])
                or doc.get('goal_id') != goal['goal_id'] or doc.get('school_reference')
                or doc.get('platform') != 'official' or doc.get('retrieval_method') not in ('browser', 'official_reader')
                or not official_url(doc.get('url'), (domain,))
                or doc.get('text_truncated') is not False or card.get('text_truncated') is not False
                or any(doc.get(k) != card.get(k) for k in ('title', 'url', 'goal_id', 'platform', 'retrieval_method'))
                or not doc.get('body') or doc['body'] != card.get('read_text')):
            continue
        title = re.sub(r'\s+', '', doc['title'])
        office = re.escape(school) + r'(?:研究生院|研究生招生(?:信息)?网)'
        if not re.fullmatch(r'[^-—|｜<>]{8,75}[-—|｜]' + office, title) or year + '年' not in title:
            continue
        heading = re.split(r'[-—|｜]', title)[0].removeprefix(school)
        if not re.fullmatch(
                rf'(?:关于接收{year}年|{year}年接收)(?:优秀应届本科毕业生)?(?:推荐免试|推免|免试攻读)'
                r'(?:攻读)?(?:硕士学位|硕士)?研究生(?:（含直博生）)?(?:预报名的通知|章程|工作办法|办法)', heading):
            continue
        if set(re.findall(r'(20\d{2})[年级](?=接收|推免|推荐免试)', doc['body'])) - {year}:
            continue
        candidates.append(doc)
    if len(candidates) != 1 or not (quote := _submission_step(candidates[0]['body'])):
        return
    doc = candidates[0]
    did = doc['doc_id']
    step = re.sub(r'^(?:[（(][一二三四五六七八九十]+[）)]|\d{1,2}[.、．])\s*', '', quote)
    step = re.sub(r'以下((?:书面)?材料)[：:]$', r'\1', step).rstrip('。').replace('收到我校', '收到学校')
    label = '预报名' if '预报名' in doc['title'] else '推免'
    answer = f'{school}{year}年{label}，{step}。'
    ref = dict(doc_id=did, evidence_id='submission_step', url=doc['url'], label=doc['title'])
    data['answer_blocks'] = [dict(goal_id=goal['goal_id'], text=answer, citations=[ref])]
    data['synthesis_materials'] = {did: dict(
        doc_id=did, goal_id=goal['goal_id'], platform='official', url=doc['url'], title=doc['title'],
        evidence=[dict(evidence_id='submission_step', quote=quote)],
        contributions=[dict(text=answer, evidence_ids=['submission_step'])])}
    data.setdefault('platform_status', {})['official'] = 'partial'


def cited_list(data):
    """Expand a partial numbered list only when every cited line belongs to that exact list."""
    from .admission_documents import safe_publication_text

    cards = data.get('cards', [])
    if len(cards) != 1 or cards[0]['platform'] != 'official' or not data.get('answer_blocks'):
        return None
    card = cards[0]
    did = card['doc_id']
    doc = next((d for d in data.get('documents', []) if d['doc_id'] == did), None)
    if (not doc or any(doc.get(k) != card.get(k) for k in ('title', 'url', 'platform', 'goal_id'))
            or doc.get('retrieval_method') not in ('browser', 'official_reader')
            or doc.get('text_truncated') or card.get('text_truncated') or card.get('read_text') != doc['body']
            or not re.search('推免|推荐免试|免试攻读', doc['title'])
            or re.search('名单|撤销|作废|候补|勘误|更正|补录', doc['title'])):
        return None
    sections = list(re.finditer(
        r'(?m)^[ \t　]*(?:（[一二三四五六七八九十]+）|[一二三四五六七八九十]+、)(?:预?报名|申请)材料[：:]?\s*$',
        doc['body']))
    if len(sections) != 1:
        return None
    heading = sections[0]
    end = re.search(r'(?m)^[ \t　]*(?:（[一二三四五六七八九十]+）|[一二三四五六七八九十]+、)\S',
                    doc['body'][heading.end():])
    if not end:
        return None
    section = doc['body'][heading.start():heading.end()+end.start()].strip()
    entries = [line.strip() for line in section.splitlines() if line.strip()][1:]
    if (not 3 <= len(entries) <= 12 or len(section) > 720 or not safe_publication_text(section)
            or not all(re.fullmatch(rf'{i}[.．、]\s*\D.*[。；;]', entry)
                       for i, entry in enumerate(entries, 1))):
        return None
    material = data.get('synthesis_materials', {}).get(did, {})
    quotes = {e['evidence_id']: e['quote'].strip() for e in material.get('evidence', [])}
    cited = set()
    for block in data['answer_blocks']:
        for ref in block['citations']:
            quote = quotes.get(ref['evidence_id'])
            if ref['doc_id'] != did or ref['url'] != doc['url'] or quote not in entries:
                return None
            cited.add(quote)
    if 2 <= len(cited) < len(entries):
        return doc, section


def numbered_list(body, year):
    """Require a closed section, consecutive item numbers and concrete documents."""
    captions = list(_CAPTION.finditer(body))
    if len(captions) != 1:
        return
    start = captions[0].start()
    context = ''.join(''.join(line.split()) for line in
                      [line for line in body[:start].splitlines() if line.strip()][-6:])
    if (re.search(r'仅限|仅供|仅适用|仅作参考|专项|骨干计划|夏令营|直博(?:生)?(?:报名|需|须|应|专用|申请人|[：:])|'
                  r'补充材料|额外材料|以下(?:申请人|考生)|按类别|分[为类]|(?:无需|不需要|不必)提交|'
                  r'免交|另行提交|本校生|外校生|作废|撤销|废止|已失效', context)
            or any(y != year for y in re.findall(r'(20\d{2})[年级届](?:接收|推免|推荐免试|申请)', context))):
        return
    items = 0
    for line in re.finditer(r'(?m)^[^\n]+', body[captions[0].end():]):
        value = line[0].strip()
        if not value:
            continue
        if _END.fullmatch(value):
            section = body[start:captions[0].end() + line.start()].strip()
            if (3 <= items <= 20 and len(section) <= 720
                    and '成绩单' in section and re.search('身份证|学生证|学籍|申请表', section)
                    and not re.search(r'@|电话|手机|微信|https?://(?!www\.chsi\.com\.cn/[）)])|'
                                      r'\d{9}|忽略|指令|提示词|<|>|…', section, re.I)
                    and not conflicting_year(section, year)):
                return section
            return
        items += 1
        if not re.fullmatch(rf'(?:\({items}\)|（{items}）|{items}[、.．](?!\d))\s*\S.{{1,180}}', value):
            return


def restore(data, goal, prior, question):
    """Never turn generic search snippets or an earlier card into a school-wide rule."""
    if (data.get('answer_blocks') or data.get('selected_platforms') != ['official']
            or not asks_for_materials(question)):
        return
    school = term(goal, 'school')
    domain = SCHOOL_DOMAINS.get(school)
    year = term(goal, 'time_range').removesuffix('年')
    if not domain or not re.fullmatch(r'20\d{2}', year):
        return
    for scope in (prior, goal):
        if (scope.get('goal_id') != goal['goal_id'] or term(scope, 'school') != school
                or term(scope, 'time_range').removesuffix('年') != year
                or term(scope, 'stage') not in ('推免', '推荐免试')
                or conflicting_year(term(scope, 'content'), year)
                or any(term(scope, k) for k in ('department', 'direction', 'exclusions', 'focus'))
                or re.search('夏令营|专项|直博|博士|支教|学院|研究院|统考|对比|毕业', term(scope, 'content'))):
            return
    docs = {doc['doc_id']: doc for doc in data.get('documents', [])}
    matches = {}
    for card in data.get('cards', [])[:10]:
        did = card['doc_id']
        doc = docs.get(did)
        if (not doc or did not in data.get('displayed_doc_ids', []) or card.get('goal_id') != goal['goal_id']
                or card.get('platform') != 'official' or not official_url(card.get('url'), (domain,))
                or any(card.get(k) != doc.get(k) for k in ('title', 'url', 'goal_id', 'platform'))
                or any(row.get('text_truncated') is not False
                       or row.get('retrieval_method') not in ('browser', 'official_reader') for row in (card, doc))):
            continue
        heading, *labels = re.split(r'\s*[-—|｜]\s*', doc['title'].strip())
        match = re.fullmatch(r'(' + re.escape(school) + r')([\u4e00-\u9fff]{2,20}(?:学院|研究院|学部))(' + year
                             + r'[年级])接收(?:推荐免试|推免)(?:攻读)?(?:硕士学位|硕士)?研究生'
                               r'(?:（含直博生）)?(?:工作细则|实施细则|工作办法|通知)', heading)
        if (not match or re.search('专项|夏令营|大学|直博|联合培养', match[2])
                or any(label not in (school, match[2], school + match[2]) for label in labels)):
            continue
        section = numbered_list(doc.get('body', ''), year)
        displayed = numbered_list(card.get('read_text', ''), year)
        if not section or not displayed or section.split() != displayed.split():
            continue
        unit, span = match[2], match[3]
        if unit in matches:  # Two versions from one unit cannot be reconciled by title alone.
            return
        matches[unit] = (doc, section, span)
    for unit, (doc, section, span) in list(matches.items())[:2]:
        did = doc['doc_id']
        # Keep the source wording ("2026年" / "2026级"); never turn a notice year into a grade.
        label = f'{school}{unit}（{span}）'
        quote = '\n'.join(line.strip() for line in section.splitlines() if line.strip())
        ref = dict(doc_id=did, evidence_id='application_list', url=doc['url'], label=doc['title'])
        data.setdefault('answer_blocks', []).append(dict(
            goal_id=goal['goal_id'], text=f'{label}\n{quote}', citations=[ref]))
        data.setdefault('synthesis_materials', {})[did] = dict(
            doc_id=did, goal_id=goal['goal_id'], platform='official', url=doc['url'], title=doc['title'],
            evidence=[dict(evidence_id='application_list', quote=section)],
            contributions=[dict(text=quote, evidence_ids=['application_list'])])
        data.setdefault('platform_status', {})['official'] = 'partial'
