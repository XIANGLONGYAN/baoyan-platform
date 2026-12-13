"""Preserve complete, already-read application clauses in an approved receiving notice."""
import re

from .admission_documents import _APPLICATION, _EXCLUDED, _STUDENT_LIST, _compact, safe_publication_text
from .workflow_models import Contribution, Evidence


_HEADING = re.compile(r'^[一二三四五六七八九十]+、(.+)$')
_NUMBER = re.compile(r'^(?:\d{1,2}[.．、](?=\D|\d{1,2}月|20\d\d年)|[（(]\d{1,2}[）)])')
_EXCLUDE = re.compile(r'统考|考研|录取|淘汰|分数|满分|及格|考核成绩|博士招生|夏令营|[％%]|\d分(?:[。；，]|$)')
_DATE = re.compile(r'\d{1,2}月\d{1,2}日')
FORM_NAME = re.compile(r'“[^“”]{1,55}(?:申请表|系统|预报名)”')
_REFERENCE = re.compile(r'专家推荐信')
_MAIL = re.compile(r'寄送|邮寄|寄[（(]送[)）]|寄出|寄至|送交|送达')


def receiving(title):
    title = _compact(title or '')
    return _APPLICATION.search(title) and not (_EXCLUDED.search(title) or _STUDENT_LIST.search(title)
                                               or _EXCLUDE.search(title))


def delivery_date(sentence):
    line = _compact(sentence)
    return _DATE.search(line) and (_MAIL.search(line) or '纸质材料' in line)


def _checklist(title, quote):
    label, *entries = quote.splitlines()
    if not entries or not label.endswith('申请材料清单'):
        return False
    institution = re.match(r'.{2,22}?(?:大学|学院)', _compact(label))
    return (institution and title.startswith(institution[0])
            and re.findall(r'20\d\d', label) == re.findall(r'20\d\d', title)
            and all(re.match(rf'^{i}[.．、](?!\d)', row) for i, row in enumerate(entries, 1)))


def exact_condition(sentence, quotes):
    """Only a complete sentence or list entry, never a detached condition or a second track."""
    line = _compact(sentence).rstrip('。')
    if not line or _EXCLUDE.search(line):
        return False
    for title, quote in quotes:
        if not quote or not receiving(title) or _EXCLUDE.search(quote):
            continue
        if not (delivery_date(line) or (_REFERENCE.search(line) and '直博' in line)
                or FORM_NAME.search(line) or _checklist(_compact(title), quote)):
            continue
        for part in re.split('[。\n]', quote):
            original = _compact(part)
            if line == original or line == _NUMBER.sub('', original):
                return True
    return False


def _sections(parts, title, materials, registration):
    section = ''
    groups = {}
    for p in parts:
        text = p['text']
        line = _compact(text)
        if heading := _HEADING.fullmatch(line):
            section = heading[1]
            continue
        if not text or len(text) > 720 or _EXCLUDE.search(line) or not safe_publication_text(text):
            continue
        if materials and _checklist(title, text):
            groups.setdefault('checklist', []).append(p)
            continue
        if not _NUMBER.match(line) or not line.endswith('。'):
            continue
        if materials and section in ('申请材料', '材料提交', '提交材料', '报名材料'):
            if _MAIL.search(line) and _DATE.search(line):
                groups.setdefault('delivery', []).append(p)
            elif '申请表' in line and re.search(r'盖(?:公)?章', line):
                groups.setdefault('form', []).append(p)
            elif _REFERENCE.search(line) and '直博' in line:
                groups.setdefault('reference', []).append(p)
        if registration and section in ('申请流程', '报名流程', '报名方式', '报名时间'):
            if '报名' in line and '系统' in line and _DATE.search(line):
                groups.setdefault('registration', []).append(p)
    return [groups[k][0] for k in ('delivery', 'checklist', 'registration', 'form', 'reference')
            if len(groups.get(k, ())) == 1]


def supplement(item, doc, question, kept):
    """Use only cited-window paragraphs. Do not promote a rejected, mismatched or partial source."""
    materials = bool(re.search(r'申请材料|材料清单|纸质材料|寄送|邮寄|提交截止', question))
    registration = bool(re.search(r'报名|网报', question))
    if (not (materials or registration) or re.search('不看报名|不要报名|不看材料|不要材料|无需材料|不需要材料', question)
            or item.source_type != 'official' or doc.get('platform') != 'official'
            or item.decision != 'keep' or not item.evidence or not item.contributions or doc.get('has_unread')
            or doc.get('text_truncated') or 'conflict' in item.hard_match.values() or not receiving(doc.get('title', ''))):
        return kept
    selected = _sections(doc.get('paragraphs', []), _compact(doc['title']), materials, registration)
    if not selected:
        return kept
    evidence = {e.evidence_id: e for e in item.evidence}
    chosen = {}
    claims = []
    for p in selected:
        pid, text = p['paragraph_id'], p['text']
        entry = next((e for e in evidence.values() if e.paragraph_id == pid and e.quote == text), None)
        if entry is None:
            eid = 'section-' + pid
            while eid in evidence or eid in chosen:
                eid += '-'
            entry = Evidence(evidence_id=eid, paragraph_id=pid, quote=text)
        chosen[entry.evidence_id] = entry
        claims.append(Contribution(text=text, evidence_ids=[entry.evidence_id]))
    # Retain unrelated facts with all of their references. Never truncate a cited condition.
    selected_ids = {p['paragraph_id'] for p in selected}
    for c in kept:
        if all(evidence[i].paragraph_id in selected_ids for i in c.evidence_ids):
            continue
        if len(claims) == 12 or len(set(chosen).union(c.evidence_ids)) > 12:
            item.satisfies_goal = False
            continue
        chosen.update((i, evidence[i]) for i in c.evidence_ids)
        claims.append(c)
    if item.time_basis == 'event' and item.time_value:
        # validate_assessment needs an in-window date to validate the requested event year.
        year = re.search(r'20\d{2}', item.time_value)
        if year and not any(year[0] in e.quote for e in chosen.values()):
            return kept
    item.evidence = list(chosen.values())
    return claims
