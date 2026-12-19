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


_OTHER_STEP = re.compile(r'注册|支付报名费|缴费|填报志愿|复试时间|面试时间|确认邮件|完成(?:预)?报名|(?:预)?报名(?:工作)?(?:结束|截止)')
_SUBMIT = re.compile(r'上传|提交|递交|寄送|送达|材料截止|交验|交齐')
_CALENDAR_DATE = re.compile(r'(?<!\d)(20\d{2})年(\d{1,2})月(\d{1,2})日')


def unsupported_calendar_year(sentence, quotes):
    """An intake year and an unqualified month/day do not establish a calendar date."""
    dates = _CALENDAR_DATE.findall(_compact(sentence))
    if not dates or not quotes:
        return False
    cited = set()
    for _, quote in quotes:
        for y, m, d in re.findall(r'(?<!\d)(20\d{2})[年./-](\d{1,2})[月./-](\d{1,2})(?!\d)', _compact(quote)):
            cited.add((y, int(m), int(d)))
    return any((y, int(m), int(d)) not in cited for y, m, d in dates)


def other_step_date(sentence, quotes):
    """Do not use a registration or interview date as a materials deadline."""
    line = _compact(sentence)
    days = set(_DATE.findall(line))
    if not days or not quotes:
        return False
    if '报名' in line and '材料' not in line and not _SUBMIT.search(line):
        return True
    if not _SUBMIT.search(line):
        return bool(_OTHER_STEP.search(line))
    # A separate upload instruction cannot turn a fee deadline into an
    # upload deadline. Keep a shared date when both steps are dated.
    other, submissions = set(), set()
    for _, quote in quotes:
        for part in re.split(r'[。；;]', _compact(quote)):
            if '报名' in part and '材料' not in part and re.search(r'填写|注册|报名系统|信息提交', part):
                other.update(_DATE.findall(part))
            elif _SUBMIT.search(part):
                submissions.update(_DATE.findall(part))
            elif _OTHER_STEP.search(part):
                other.update(_DATE.findall(part))
    return bool(days & (other - submissions))


_RESTRICTED = re.compile(r'仅限|仅适用')
_BATCH = re.compile(r'首批|第\s*(?:\d+|[一二三四五六七八九十]+)\s*批|批次|分批报名')
_ADVANCE_DAYS = r'[一二三四五六七八九十两半\d]{1,3}\s*(?:天|日|周|个?\s*星期|个?\s*月)'
_ADVANCE_COUNT = r'[一二三四五六七八九十两半\d]{1,3}\s*(?:天|日|周|个?\s*星期|个?\s*月|个?\s*小时|分钟)'
_ADVANCE = r'提前\s*(?:' + _ADVANCE_COUNT + r')?'
_CHANGED = re.compile(r'延长|延期|' + _ADVANCE + r'\s*(?:到(?!达)|至|为)|'
                      r'(?:截止|(?<!已)报名|提交|最后期限)[^。\n]{0,24}?提前\s*' + _ADVANCE_COUNT + r'|'
                      r'期限[ \t]*(?:\n[ \t]*)?提前\s*' + _ADVANCE_COUNT + r'|'
                      r'(?:截止(?:[ \t]*\n[ \t]*(?:时间|日期))?|最后期限)(?:时间|日期)?[ \t]*\n?[ \t]*提前\s*'
                      + _ADVANCE_COUNT + r'|'
                      r'提前\s*' + _ADVANCE_COUNT + r'\s*(?:[，,。；;]|\n)\s*(?:新的)?(?:截止|报名|提交)|'
                      r'提前\s*' + _ADVANCE_DAYS + r'|'
                      r'补报|更正|变更|调整(?:为|至|到)|更改|改为|推迟|延后')


def _disqualified(body):
    """Restricted tracks, batches and changed dates invalidate every date form."""
    return bool(_RESTRICTED.search(body) or _BATCH.search(body) or _CHANGED.search(body))


def submission_clause(body):
    """Use a stated materials cutoff or a single window that explicitly requires an upload."""
    matches = [m[0].strip() for m in re.finditer(
        r'(?m)^[ \t]*(?:申请|报名)?材料提交截止(?:时间|日期)?[为：:]\s*'
        r'(?:20\d{2}年)?\d{1,2}月\d{1,2}日\d{1,2}[:：]\d{2}(?:前)?'
        r'(?:，(?:逾期|过期)不再(?:受理|接受申请))?[。.]?[ \t\r]*$', body)]
    for match in re.finditer(
        r'(?m)^[ \t]*(?:\d{1,2}[.、．]\s*)?(?:考生|申请人|申请者|请)?(?:须|应|请)?(?:于|在)?\s*'
        r'20\d{2}年\d{1,2}月\d{1,2}日\d{1,2}[:：]\d{2}\s*(?:至|到|—|-)\s*'
        r'(?:20\d{2}年)?\d{1,2}月\d{1,2}日\d{1,2}[:：]\d{2}'
        r'[^。\n]{0,65}系统[：:]?\s*(?:[（(]https?://[a-zA-Z0-9./_-]{1,120}[）)])?'
        r'[^。\n]{0,35}(?:上传|提交)[^。\n]{0,16}(?:申请|报名)材料。', body
    ):
        text = match[0].strip()
        if (len(text) <= 320 and safe_publication_text(text)
                and not re.search('补交|补报|确认|仅限|仅适用|延期|更正|批次|录取|博士|硕士|复试|分组|@', text)):
            matches.append(text)
    if (len(matches) != 1 or _disqualified(body)
            or re.search(r'材料提交截止|(?:另行|另有)通知.{0,12}截止',
                         body.replace(matches[0], '', 1))):
        return None
    return matches[0]


def registration_clause(body):
    """Keep a single explicit online submission deadline, including a time wrapped onto the next PDF line."""
    # Batches, restrictions, extensions and corrections disqualify every date form, including a per-line match.
    if _disqualified(body):
        return None
    matches = []
    for match in re.finditer(
        r'(?:^|(?<=[。\n]))\s*((?:我院|我校|本院|本校)?(?:预)?报名截止(?:时间|日期)(?:为|是|[：:])\s*'
        r'20\d{2}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日\s*\d{1,2}[:：]\d{2}(?:[:：]\d{2})?。)', body
    ):
        matches.append(match[1])
    for match in re.finditer(
        r'(?m)^[^\n]{0,100}?20\d{2}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日[^\n]{0,70}?'
        r'(?:[ \t\r]*\n[ \t]*)?\d{1,2}[:：]\d{2}\s*(?:之)?前[^\n]{1,240}$', body
    ):
        text = match[0].strip()
        compact = _compact(text)
        if (not re.search(r'^(?:\d+[.、．])?(?:申请人|考生|请于|请在)', compact)
                or not re.search(r'登录.{0,110}(?:提出申请|填报|报名)|填写.{0,18}提交.{0,12}申请材料', compact)
                or re.search(r'确认邮件|发邮件|发送至|寄送|补交|补报|仅限|仅适用|更正|延期|@', compact)
                or _EXCLUDE.search(compact) or not safe_publication_text(text)):
            continue
        matches.append(text)
    return matches[0] if len(matches) == 1 else None


def checklist_timing(body, school):
    """Use the checklist's own hand-in rule. A registration window alone is insufficient."""
    if not safe_publication_text(body) or _disqualified(body) or re.search(
            r'勘误|补交|另行规定|撤销|作废|材料.{0,6}截止|'
            r'(?:提交|上传|寄送|送交|补充)(?:申请|报名)?材料.{0,10}\d+月|'
            r'\d+月\d+日.{0,30}(?:递交|提交|上传|寄送).{0,10}材料', body):
        return ()
    lines = [line.strip() for line in body.splitlines() if line.strip()]
    leads = [i for i, line in enumerate(lines) if re.fullmatch(
        r'(?:申请人|考生|申请者)(?:须|应|需)(?:携带(?:(?:本人)?(?:居民)?身份证、学生证和)?以下材料参加复试'
        r'|按(?:照)?(?:学院|招生单位)预报名通知(?:中)?的(?:具体)?要求通过系统上传以下材料)[：:]', line)]
    if len(leads) != 1:
        return ()
    pos = leads[0]
    if pos + 1 >= len(lines) or not re.match(r'^(?:①|[（(]1[）)]|1[.、．])', lines[pos + 1]):
        return ()
    if re.search('专项|直博|博士|本校生|外校生|联合培养|退役|支教|补充|无需|免交|不需', ''.join(lines[max(0, pos - 2):pos])):
        return ()
    lead = lines[pos]
    if '参加复试' in lead:
        if (not pos or not re.fullmatch(r'(?:考生|申请人)复试时(?:需|须)携带的材料[：:]', lines[pos - 1])
                or re.search(r'截止|另需|提前.{0,15}(?:交|上传)|上传.{0,7}材料|寄送|邮寄', body)):
            return ()
        dates = re.findall(r'复试的?具体时间(?:、地点(?:以及其他事项)?)?由各(?:二级招生单位|学院|招生单位)'
                           r'(?:自定并及时通知学生|另行通知)。', body)
        return (lead, *dates) if len(dates) <= 1 and (not dates or body.index(dates[0]) > body.index(lead)) else ()
    # Include system dates only when this same notice explicitly ties the
    # uploaded checklist to that deadline, with no competing closing time.
    limit = re.findall(r'(?m)^(?:未能在预报名截止时间前按要求上传上述材料者，其网上预报名无效'
                       r'|(?:申请人|考生)须在预报名截止(?:时间)?前(?:按要求)?上传上述材料)。', body)
    if (len(limit) != 1 or body.count('截止') != 1 or body.index(limit[0]) < body.index(lead)
            or body.index(limit[0]) - body.index(lead) > 2000):
        return ()
    windows = [line for line in lines if re.fullmatch(
        '“' + re.escape(school) + r'(?:研究生报考服务|推免预报名)系统”开放(?:注册和)?报名时间为'
        r'\d{1,2}月\d{1,2}日\d{1,2}时至\d{1,2}月\d{1,2}日\d{1,2}时。', line)]
    if len(windows) != 1 or not 0 < pos - lines.index(windows[0]) <= 6:
        return ()
    return (lead, limit[0], windows[0])


def submission_stage(body):
    """Quote only a stated submission step. A confirmation deadline is not a materials deadline."""
    matches = []
    for line in body.splitlines():
        text = line.strip()
        if not (text.endswith('。') and len(text) <= 270 and safe_publication_text(text)):
            continue
        if re.search(r'http|[<>@＠]|邮箱|专项|延期|更正|补交|录取|直博|硕士|博士|不可|无需|不需|免交|不必|[0-9]', text):
            continue
        if re.fullmatch(r'(?:[（(][一二三四五六七八九十]+[）)])?(?:考生|申请人|申请者)(?:在)?收到(?:我校|我院)?'
                        r'(?:面试|复试|考核)通知后[，,]?(?:请及时登录系统进行确认，并)?'
                        r'(?:须|应|请)?(?:按(?:学院|培养单位|招生单位)?要求)?(?:提供|提交|上传)'
                        r'(?:相关|申请|报名)?材料(?:，一般包括[：:][^。]+)?。', text):
            matches.append(text)
    if len(matches) != 1 or re.search(r'截止|延期|更正|补交|[月日].{0,10}(?:提交|上传)材料', body):
        return None
    return matches[0].split('，一般包括', 1)[0]


def registration_authority(body):
    """A school can explicitly delegate registration dates to its departments."""
    matches = []
    for sentence in re.split(r'(?<=。)|\n', body):
        text = sentence.strip()
        if (not text.endswith('。') or len(text) > 230 or not safe_publication_text(text)
                or re.search(r'http|[<>@]|延期|更正|补报|专项|夏令营|直博|复试|录取|考核|确认|报到|志愿|残疾', text)):
            continue
        if re.search(r'报名(?:截止|的具体起止)?时间.{0,20}(?:参见|以|详见).{0,30}(?:学院|院系|单位).{0,20}通知'
                     r'|(?:报考学院|招生院系|各学院)通知要求[，,]在规定时间内(?:填[写报]|提交)报名'
                     r'|各(?:学院|单位).{0,18}报名截止时间以各(?:单位|学院).{0,10}通知规定为准', text):
            matches.append(text)
    return matches[0] if len(matches) == 1 else None


def masters_materials(body):
    """A closed master's list must not absorb the next doctoral upload instructions."""
    starts = list(re.finditer(
        r'(?m)^[ \t]*[（(]1[）)]\s*申请推免硕士生须提交以下材料[^\n]{0,60}$', body))
    if len(starts) != 1:
        return None
    start = starts[0]
    end = re.search(r'(?m)^[ \t]*[（(]2[）)]\s*申请直博生须提交以下材料', body[start.end():])
    if not end:
        return None
    section = body[start.start():start.end() + end.start()].strip()
    rows = [s.strip() for s in section.splitlines() if s.strip()][1:]
    if (len(section) <= 720 and 2 <= len(rows) <= 15 and '成绩单' in section
            and all(re.fullmatch(rf'{i}[.．、]\s*\D.*[。；]', line) for i, line in enumerate(rows, 1))):
        return section


def assessment_checklist(body):
    """Keep a bounded, numbered submission list together for evidence selection only."""
    if not re.search('推免|推荐免试', body):
        return
    normalized = body.replace('　', ' ')
    section = masters_materials(normalized)
    if section:
        # String offsets survive a one-for-one replacement of full-width indents.
        start = normalized.index(section)
        section = body[start:start + len(section)]
    else:
        headings = list(re.finditer(
            r'(?m)^[ \t　]*(?:[一二三四五六七八九十]+、|（[一二三四五六七八九十]+）)'
            r'(?:报名|申请)(?:须|需)提交材料[：:]?[ \t　]*\r?$', body))
        if len(headings) != 1:
            return
        lead = headings[0]
        end = re.search(r'(?m)^[ \t　]*(?:[一二三四五六七八九十]+、|（[一二三四五六七八九十]+）)'
                        r'(?=关于拟录取|复试安排|录取办法|其他事项|注意事项|联系方式)', body[lead.end():])
        if not end:
            return
        section = body[lead.start():lead.end() + end.start()].strip()
        lines = [v.strip() for v in section.splitlines() if v.strip()][1:]
        if lines and re.fullmatch(r'.{0,40}(?:提交|上传).{0,10}清单如下[：:]', lines[0]):
            lines.pop(0)
        if not (3 <= len(lines) <= 10 and re.search('申请表|学生证|身份证', section)
                and re.search('成绩单|成绩表', section)):
            return
        nums = '一二三四五六七八九十'
        if not any(all(re.fullmatch(prefix + r'\s*\D.{1,180}[。；;]', line)
                       for prefix, line in zip(style, lines)) for style in
                   ([rf'{i}[.．、]' for i in range(1, 11)], [f'（{n}）' for n in nums])):
            return
    if (len(section) <= 720 and body.count(section.splitlines()[0].strip()) == 1
            and not re.search(r'@|电话|微信|https?://|\d{9}|忽略|指令|提示词|<|>|…|截止|补交|\d+月\d+日', section)):
        return section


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
