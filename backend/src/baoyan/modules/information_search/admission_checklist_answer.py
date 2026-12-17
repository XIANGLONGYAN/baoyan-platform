"""Retain the verified master's application list when a first answer omitted items."""
import re

from baoyan.web_sources import official_url
from .admission_documents import inactive_or_unrelated_notice, safe_publication_text
from .admission_evidence import assessment_checklist
from .official import SCHOOL_DOMAINS, institution_domain, school_owns_page
from .workflow_fallback import term
from .workflow_models import Contribution, Evidence


def _materials_only(question, goal, school):
    if not school or school not in question or any(term(goal, k) for k in (
            'department', 'direction', 'focus', 'exclusions')):
        return False
    plain = re.sub(r'\s+|不限学院|不限年份', '', question)
    if (re.search(r'学院|院系|专业|博士|直博|硕博|夏令营|统考|考研|专项|对比|截止|提交时间|流程|'
                  r'不要|无需|不看|排除|除外|不含|不问|面试|复试|校内|推荐资格|去年|今年|明年|最新',
                  plain + term(goal, 'content') + term(goal, 'stage'))
            or re.search('大学|院校|高校|学校', plain.replace(school, ''))):
        return False
    return bool(re.search(re.escape(school) + r'(?:20\d\d年)?(?:预推免|推免生?|推荐免试)(?:硕士生?)?'
                          r'(?:报名|申请|需要|准备|提交|上传|什么|哪些|要|需|的){1,6}材料(?:清单)?[？?。！!，,]*$', plain))


def _matched(doc, goal, school, question):
    from .workflow_runtime import reading_view
    from .workflow_model import filter_admission_text

    title, body = doc['title'], doc['body']
    if (doc.get('text_truncated') is not False or doc.get('retrieval_method') not in ('browser', 'official_reader')
            or doc.get('school_reference') or not official_url(doc['url'])
            or not school_owns_page(dict(title=title, text=body, url=doc['url']), school)
            or not safe_publication_text(body) or inactive_or_unrelated_notice(title, question)
            or re.search(r'大学|学院|学部|研究所|中心|直博|博士|有误|撤销|名单|更正|补充|公示|专项|转载|转发|'
                         r'夏令营|征求意见|目录|统考|校内推荐|免试资格|外推|新闻|专业招生', title.replace(school, ''))
            or not (re.search(r'(?:接收|招收).{0,30}(?:推荐免试|推免).{0,30}(?:办法|细则|简章|公告|通知)', title)
                    or re.fullmatch(re.escape(school) + r'研究生招生(?:信息)?网', title))
            or re.search(r'本文已|已撤销|已作废|已撤回|已失效|仅限|仅适用|仅对|无需提交|免交', body)):
        return
    section = assessment_checklist(body)
    if (not section or not safe_publication_text(section)
            or filter_admission_text(section, question, goal, [(title, section)]) != section
            or re.search(r'直博|博士|专项|考研|统考|仅限|本科直升|目录|公示|学院|后台|内部|指令|执行|链接|电话|名单', section)):
        return
    form = re.search(r'《' + re.escape(school) + r'(20\d\d)年(?=[^》]{0,32}(?:推荐免试|推免))'
                     r'(?=[^》]{0,32}硕士)[^》]{0,42}申请表》', section)
    if (not form or set(re.findall(r'20\d\d', title + section + term(goal, 'time_range') + question
                                   + term(goal, 'content'))) != {form[1]}
            or re.search(r'大学(?!阶段|期间|学习|成绩|英语|本科)|学院', section.replace(school, ''))):
        return
    view = reading_view(doc)
    parts = [p for p in view['paragraphs'] if p['text'] == section]
    if not view['has_unread'] and len(parts) == 1:
        return parts[0]


def preserve(question, goal, approved, blocks, data):
    """A single observed checklist can replace its own summary, never another source's facts."""
    from .workflow_runtime import validate_assessment, visible_text
    from .workflow_synthesis_sources import capture

    school = term(goal, 'school')
    domain = SCHOOL_DOMAINS.get(school)
    if not domain or not _materials_only(question, goal, school):
        return
    candidates = []
    for i, (doc, item) in enumerate(approved):
        if doc['platform'] != 'official':
            continue
        if (doc['goal_id'] != goal['goal_id'] or institution_domain(doc['url']) != domain
                or doc['doc_id'] != item.doc_id or doc['goal_id'] != item.goal_id):
            return
        if (item.decision != 'keep' or item.source_type != 'official' or 'conflict' in item.hard_match.values()
                or item.hard_match.get('school') != 'match' or item.hard_match.get('content') != 'match'):
            continue
        if part := _matched(doc, goal, school, question):
            candidates.append((i, doc, item, part))
    if len(candidates) != 1:
        return
    index, doc, item, part = candidates[0]
    if any(d['url'] == doc['url'] and d.get('body') != doc['body'] for d, _ in approved):
        return
    if not any(r['doc_id'] == doc['doc_id'] for b in blocks for r in b['citations']):
        return
    other = []
    for block in blocks:
        ids = {r['doc_id'] for r in block['citations']}
        # Only replace material from this same notice. Do not discard an
        # independently cited requirement when restoring a master's list.
        if ids != {doc['doc_id']} or re.search(r'跨专业|跨一级学科|另需|另行|额外|外语要求|仅适用', block['text']):
            other.append(block)
    if len(other) >= 16:
        return
    revised = item.model_copy(deep=True)
    text = part['text']
    evidence = next((e for e in revised.evidence if e.paragraph_id == part['paragraph_id'] and e.quote == text), None)
    if evidence is None:
        eid = 'checklist-' + part['paragraph_id']
        if len(revised.evidence) >= 12 or any(e.evidence_id == eid for e in revised.evidence):
            return
        evidence = Evidence(evidence_id=eid, paragraph_id=part['paragraph_id'], quote=text)
        revised.evidence.append(evidence)
    if not any(c.text == text and evidence.evidence_id in c.evidence_ids for c in revised.contributions):
        if len(revised.contributions) >= 12:
            return
        revised.contributions.insert(0, Contribution(text=text, evidence_ids=[evidence.evidence_id]))
    try:
        if not validate_assessment(revised, doc, goal):
            return
        visible_text(text)
    except ValueError:
        return
    ref = dict(doc_id=doc['doc_id'], evidence_id=evidence.evidence_id, url=doc['url'], label=doc['title'])
    approved[index] = (doc, revised)
    capture(data, [approved[index]])
    blocks[:] = [dict(goal_id=doc['goal_id'], text=text, citations=[ref]), *other]
