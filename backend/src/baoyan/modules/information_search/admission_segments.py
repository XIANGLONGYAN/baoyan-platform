"""Literal, grouped excerpts from a verified admissions notice, without attachments or contact details."""

from calendar import monthrange
from datetime import datetime
import re

from . import workflow_model

_HEADING = re.compile(r'(?m)^[一二三四五六七八九十]{1,3}、([^\n]{2,30})$')
_YEAR = re.compile(r'(?<!\d)(20\d{2})\s*[届级年]')
_CALENDAR_DAY = re.compile(r'(?:(20\d\d)\s*年\s*)?(?<!\d)(\d{1,2})\s*月\s*(\d{1,2})\s*日')
_MATERIALS = re.compile(r'(?:申请|报考|报名|提交|所需|哪些)材料(?!学院)|材料清单|准备.{0,5}材料|材料(?:都有|有|包括)哪些')
_WRITTEN = re.compile(r'(?m)^申请人应提交以下(?:书面)?申请材料[：:][ \t]*$')
_CHANGE = re.compile('更正|修订|(?<!有权)撤销|推迟|延期|变更|作废|暂停|取消报名|原定|另有规定|以最新')
_PRIVATE = re.compile(r'[\w.+-]+@|身份证号|(?:报名|学|考生|准考证)号|联系方式|邮编|群号|微信|手机|QQ|'
                      r'通讯|电子邮件|老师|同学[：:]|序号|录取编号|拟录取人员|(?:考生|学生)[㐀-鿿]{2,4}(?:同学|入选|获录取)|\d{7,}|0\d{2,3}[-—]\d{6,8}|[\w.-]+\.(?:com|cn|net|org)\b', re.I)
# Process prose, never a published list. No colon, names, or arbitrary text after the noun.
_PROCESS = re.compile(r'择优(?:确定|筛选)进入(?:下一轮|面试|复试)(?:考核)?的考生名单'
                      r'(?=，在(?:网上)?报名系统中公布审核结果。)')
# Only the literal naming convention, not a student's name or email address.
_TEMPLATE = r'“(?:推免申请|申请材料)\+(?:本科|所在)学校名称\+姓名”'
_NAMING = re.compile(r'，(邮件主题为' + _TEMPLATE + r'，所有材料按顺序整理成一份PDF文件，文件命名为'
                     + _TEMPLATE + r'。)$', re.I)


def _valid(part, query):
    from .official_passages import _UNSAFE, displayable_excerpt

    compact = re.sub(r'\s+', '', part)
    checked = _PROCESS.sub('', compact)
    if ('姓名' in checked and not _NAMING.fullmatch('，' + checked)
            or _PRIVATE.search(checked) or _UNSAFE.search(checked)
            or not displayable_excerpt(checked) or not displayable_excerpt(_PROCESS.sub('', part))
            or workflow_model.conflicting_admission_track(compact, query, {})):
        return False
    return len(part) <= 1200 and all(part.count(left) == part.count(right)
                                     for left, right in ('（）', '()', '《》', '“”'))


def _conditions(section):
    """An 'any of the following' list must not be reduced to its first option."""
    numbers = re.findall(r'(?m)^\s*(\d{1,2})[．、.](?!\d)', section)
    if (not 2 <= len(numbers) <= 15 or list(map(int, numbers)) != list(range(1, len(numbers) + 1))
            or not re.search(r'(?:水平|资格).{0,10}条件之一', section) or not section.endswith('。')):
        return ''
    return section


def _review(section):
    # Keep the assessment steps together through the end of this section.
    if (re.search(r'(?m)^（一）材料审[核查]\s*$', section)
            and re.search(r'(?m)^（二）(?:复试|面试)\s*$', section)
            and '择优' in section and section.endswith('。')):
        return section
    return ''


_LINK = re.compile(r'（(?:\[(https?://[A-Za-z0-9./_-]+)\]\(\1\)|https?://[A-Za-z0-9./_-]+)）')


def _application_steps(section):
    """Preserve both steps. Elide nothing except standalone parenthesized URLs."""
    group = re.search(r'(?m)^1[.．][ \t]*([^\n]{20,350}。)\s*2[.．][ \t]*([^\n]{20,350}。)'
                      r'\s*(?=^（[一二三四]）|\Z)', section)
    if not group:
        return []
    steps = []
    for line in group.groups():
        links = list(_LINK.finditer(line))
        if len(links) != 1:
            return []
        steps.extend([line[:links[0].start()], line[links[0].end():].lstrip('，')])
    pre, upload, opens, confirmation = steps
    if (re.fullmatch(r'\d{1,2}月\d{1,2}日至\d{1,2}月\d{1,2}日，申请人可登录[㐀-鿿]{2,24}系统', pre)
            and re.search(r'上传[^。]{0,18}材料[^。]{0,24}(?:成功|完成)。$', upload)
            and re.fullmatch(r'待教育部开通“[^”\n]{2,60}系统”', opens)
            and re.fullmatch(r'后，[^。]{1,55}考核[^。]{1,25}推免资格[^。]{1,35}报名确认[^。]{1,85}。', confirmation)):
        return steps
    return []


def asks_for_materials(question):
    return bool(_MATERIALS.search(question))


def checklist_only(question):
    return asks_for_materials(question) and not re.search(
        '截止|时间|日期|寄送|邮寄|什么时候|流程|条件|资格|面试|考核|复试|如何提交|怎么提交', question)


_CLOCK = r'(?:(?:[01]?\d|2[0-3])[:：][0-5]\d|24[:：]00)'
_PERIOD = re.compile(
    r'符合申请条件的申请人请于(20\d\d)年(\d{1,2})月(\d{1,2})日(' + _CLOCK + r')至'
    r'(\d{1,2})月(\d{1,2})日(' + _CLOCK + r')登录“[㐀-鿿]{2,40}博士网上报名系统”，'
    r'提交报名信息，缴纳报名考试费(?:（报名考试费[^（）\r\n。]{1,65}）)?。')
_PAPER = re.compile(
    r'网上报名成功后，须在报名系统上提交电子版申请材料，并于(\d{1,2})月(\d{1,2})日(?:(2[0-3]|[01]?\d)点)?前提交纸质版材料(?=至[：:])')


def _doctoral_steps(section, materials, registration, intake):
    """Use only the registration window and the initial application list, never the interview checklist."""
    rows = section.splitlines()
    if (len(rows) < 7 or rows[1].strip() != '（一）网上报名和缴费'
            or rows[3].strip() != '（二）提交申请材料'):
        return []
    window = _PERIOD.match(rows[2].strip())
    delivery = _PAPER.match(rows[4].strip())
    if not window or not delivery or re.search('除外|特殊|另行|仅限|不接受|无需|补交|分批', rows[2] + rows[4]):
        return []
    # The second date and paper deadline omit the year in this structure.
    # A year change or a reversed window cannot be resolved by guessing.
    year = int(window[1])
    if year not in (intake - 1, intake):
        return []
    for month, day in ((window[2], window[3]), (window[5], window[6]), delivery.groups()[:2]):
        if not 1 <= int(month) <= 12 or not 1 <= int(day) <= monthrange(year, int(month))[1]:
            return []
    def stamp(month, day, clock):
        hour, minute = re.split('[:：]', clock)
        return tuple(map(int, (month, day, hour, minute)))
    deadline = (delivery[3] or '24') + ':00'
    if not (stamp(*window.groups()[1:4]) < stamp(*window.groups()[4:])
            <= stamp(delivery[1], delivery[2], deadline)):
        return []
    parts = [window[0], delivery[0]] if registration else [delivery[0]]
    if not materials:
        return parts
    end = next((i for i in range(5, len(rows)) if rows[i].strip().startswith('（三）')), None)
    if not end:
        return []
    numbers = []
    for row in rows[5:end]:
        line = row.strip()
        if not line:
            continue
        match = re.fullmatch(r'(\d{1,2})[．、.](?!\d).+(?:。|》\.)', line)
        if match:
            numbers.append(int(match[1]))
        elif not (numbers and line.startswith('以同等学力身份报考的考生') and line.endswith('。')):
            return []
    if len(numbers) < 2 or numbers != list(range(1, len(numbers) + 1)):
        return []
    return [*parts, '\n'.join(rows[5:end]).strip()]


def doctoral_postal_list(title, body, question):
    return (asks_for_materials(question) and '博士研究生' in title
            and '纸质申请材料寄送' in re.sub(r'\s+', '', body))


def _wrapped_items(text):
    """PDF line breaks can split any item. The notes restart their own numbering."""
    items = re.split(r'(?m)^[ \t]*（(\d{1,2})）', text.strip())
    return (not items[0] and 5 <= len(items) <= 31
            and all(n == str(i) and 2 <= len(item.strip()) <= 320 and item.strip().endswith(('。', '；'))
                    for i, (n, item) in enumerate(zip(items[1::2], items[2::2]), 1)))


def _postal_materials(section):
    """Quote the mailing sentence and the complete initial list. Omit the address and label template."""
    delivery = re.search(r'(?m)^（二）纸质申请材料寄送\s*(?:寄送至本学院的材料[：:]\s*)?'
                         r'(网上报名后，请将下列指定材料[^。]{10,210}。)', section)
    if not delivery:
        return []
    dates = _CALENDAR_DAY.findall(re.sub(r'\s+', '', delivery[1]))
    if (not dates or not dates[0][0] or len(dates) > 2
            or any(d[0] and d[0] != dates[0][0] or tuple(map(int, d[1:])) != tuple(map(int, dates[0][1:]))
                   for d in dates[1:])):
        return []
    tail = section[delivery.end():]
    first = re.search(r'(?m)^[ \t]*（1）', tail)
    if not first:
        return []
    gap = re.sub(r'\s+', '', tail[:first.start()])
    if gap and (not re.fullmatch(r'邮寄地址[：:][^。]{1,165}。(?:所有材料装入档案袋[^。]{0,68}姓名[：:])?', gap)
                or re.search('仅限|补交|除外|无需|另行|专项|复试|面试|名单|通知|（[一二三四]）', gap)):
        return []
    block = re.split(r'\n[ \t]*\n', tail[first.start():], maxsplit=1)[0].strip()
    groups = re.split(r'(?m)^备注[：:][ \t]*$', block)
    if len(groups) != 2 or not all(_wrapped_items(part) for part in groups):
        return []
    return [delivery[1], block]


def _ordered_materials(section, years):
    """Return the full written checklist, including the ordering and upload rules."""
    start = _WRITTEN.search(section)
    if not start:
        return ''
    part = section[start.start():]
    rows = [line.strip() for line in part.splitlines() if line.strip()]
    if (not 4 <= len(rows) <= 17 or set(_YEAR.findall(part)) - years
            or not re.fullmatch(r'请将以上材料按照1[-—至]' + str(len(rows) - 2)
                                + r'项顺序整理成一(?:个|份)PDF文件[^。\n]{0,50}上传报名系统。', rows[-1])):
        return ''
    for index, row in enumerate(rows[1:-1], 1):
        if not re.fullmatch(str(index) + r'[.．、](?!\d)[ \t]*\S.{0,300}[。；]', row):
            return ''
    return part


def _valid_days(part):
    for year, month, day in _CALENDAR_DAY.findall(part):
        # Month and day without an explicit calendar year may belong to a leap year.
        if not 1 <= int(month) <= 12 or not 1 <= int(day) <= monthrange(int(year or '2000'), int(month))[1]:
            return False
    return True


def _numbered_requirements(part):
    """Keep all alternatives and any qualifiers below the last numbered line."""
    numbers = re.findall(r'(?m)^[ \t]*(\d{1,2})[．、.](?!\d)', part)
    if not (2 <= len(numbers) <= 15 and numbers == [str(i + 1) for i in range(len(numbers))]):
        return False
    for item in re.split(r'(?m)^[ \t]*\d{1,2}[．、.](?!\d)', part)[1:]:
        if not item.strip().endswith(('。', '；', '）', ')')):
            return False
        nested = re.findall(r'(?m)^[ \t]*（(\d{1,2})）', item)
        if nested and nested != [str(i + 1) for i in range(len(nested))]:
            return False
    return True


def degree_passage(title, body, question, query):
    """None defers to the general reader. An empty string vetoes a misleading single item."""
    if (not re.search(r'[博硕]士(?:研究)?生', title) or '招生' not in title
            or not re.search('招生简章|招生章程|招生办法|招生选拔实施细则', title)):
        return None
    headings = list(_HEADING.finditer(body))
    wants_conditions = re.search(r'(?:报考|报名|申请)(?:条件|要求|资格)|谁能报|哪些人可以报', question)
    overview = (not wants_conditions and '招生办法' in question
                and not re.search('条件|材料清单|何时|截止|时间|怎么|报名|流程|考核', question))
    if not wants_conditions and not overview:
        return None
    wanted = ('申请条件', '报考条件', '报名条件') if wants_conditions else ('招生方式和招生类型',)
    matched = [i for i, h in enumerate(headings) if h[1].strip() in wanted]
    if not matched:
        return None
    years = set(_YEAR.findall(title))
    requested = set(_YEAR.findall(query + ' ' + question))
    if (len(years) != 1 or requested and requested != years or len(matched) != 1
            or matched[0] + 1 >= len(headings) or re.search('更正|变更|作废|撤回|已废止|补充通知|拟录取|公示', title)
            or workflow_model.conflicting_admission_track(title, query, {})):
        return ''
    first, following = headings[matched[0]:matched[0] + 2]
    section = body[first.start():following.start()].strip()
    if len(section) > 4000 or not section.endswith('。'):
        return ''
    if overview:
        return section if len(section) <= 360 and _valid(section, query) else None
    # Never turn a targeted question into the conditions for a different programme.
    if re.search('材料清单|寄送|截止|哪天|日期|时间|面试|费用|学费|招生计划', question):
        return None
    subs = list(re.finditer(r'(?m)^[ \t]*（([一二三四五六七八九十])）', section))
    if subs:
        if ''.join(m[1] for m in subs) != '一二三四五六七八九十'[:len(subs)]:
            return ''
        if len(section) > 1200:
            # Only quote a complete, explicitly labelled national-exam block,
            # never one sub-item from an either/or academic-qualification list.
            if (len(subs) < 2 or not re.match(r'（一）报名参加全国硕士研究生招生考试的人员，须符合下列条件[：:]',
                                               section[subs[0].start():])
                    or re.search('专项|少数民族|士兵|分校|专业学位|定向|法学|管理|医学', query + question)):
                return ''
            section = section[:subs[1].start()].strip()
            subs = subs[:1]
        blocks = [section[m.start():subs[i + 1].start() if i + 1 < len(subs) else None]
                  for i, m in enumerate(subs)]
    else:
        blocks = [section]
    if (any(not _numbered_requirements(part) for part in blocks)
            or re.search('更正|撤销|作废|暂停(?!参加国家教育考试处理)|变更|取消报名|原定|另行通知', section)
            or not _valid_days(section) or not _valid(section, query)):
        return ''
    return section


def charter_registration(title, body, question, query):
    """Quote both the official and preliminary window, without the preceding form URL."""
    from .campus_admissions import registration_when

    if not ('硕士研究生招生章程' in title and registration_when(question)):
        return None
    years = set(_YEAR.findall(title))
    requested = set(_YEAR.findall(query))
    if (len(years) != 1 or requested and requested != years
            or re.search('专项|推免|报考点|考区|少数民族|直博|退役|预推免|士兵|分校', query)
            or re.search('更正|作废|变更|延期|补报|原定', title)):
        return ''
    heads = list(_HEADING.finditer(body))
    indices = [i for i, h in enumerate(heads) if h[1].strip() == '报名']
    if len(indices) != 1 or indices[0] + 1 >= len(heads):
        return None
    section = body[heads[indices[0]].end():heads[indices[0]+1].start()]
    if '参加报名，报名时间为' not in section:
        return None
    if len(re.findall('(?<!预)报名时间|延长报名|报名延期|暂停报名|补报名', section)) != 1:
        return ''
    window = re.search(
        r'(?m)^\d+[.．]考生应在规定时间登录“中国研究生招生信息网”'
        r'（网址[：:]https://yz\.chsi\.com\.cn/?）参加报名，'
        r'(报名时间为(20\d\d)年(\d\d?)月(\d\d?)日至(\d\d?)月(\d\d?)日'
        r'（预报名时间为(20\d\d)年(\d\d?)月(\d\d?)日至(\d\d?)月(\d\d?)日，'
        r'相关工作安排由各省级教育招生考试机构确定并公布），每日(\d\d?):([0-5]\d)[—-](\d\d?):([0-5]\d)。)$',
        section)
    if not window or not _valid(window[1], query):
        return ''
    year = int(next(iter(years))) - 1
    try:
        begin = datetime(*map(int, window.group(2, 3, 4, 12, 13)))
        end = datetime(year, *map(int, window.group(5, 6, 14, 15)))
        first = datetime(*map(int, window.group(7, 8, 9)))
        last = datetime(year, *map(int, window.group(10, 11)))
    except ValueError:
        return ''
    if not (year == begin.year == first.year and first <= last < begin <= end and begin.time() < end.time()):
        return ''
    return window[1]


def special_registration(title, body, question, query):
    """Extract a complete dated statement after a platform URL in a programme-specific notice."""
    if not ('骨干' in title and '报考须知' in title and re.search('少数民族|少民骨干|少骨|民族骨干|骨干计划', query)
            and re.search(r'报名|报考时间|截止|什么时候', question)):
        return None
    heads = list(_HEADING.finditer(body))
    indices = [i for i, h in enumerate(heads) if h[1].strip() == '报名']
    if len(indices) != 1:
        return ''
    following = indices[0] + 1
    terminal = following == len(heads)
    section = body[heads[indices[0]].end():len(body) if terminal else heads[following].start()].strip()
    if _CHANGE.search(section) or len(re.findall(r'报名时间|截止|延期|延长|补报|例外', section)) != 1:
        return ''
    period = re.search(
        r'(?:^|。|\n)(报名时间为(20\d\d)年(\d\d?)月(\d\d?)日(\d\d?):([0-5]\d)'
        r'(?:-|—|至)(?:(20\d\d)年)?(\d\d?)月(\d\d?)日(\d\d?):([0-5]\d)。'
        r'(?:由于[^。]{1,90}请考生[^。]{1,50}。)?)', section)
    if not period or (terminal and section != period[1]) or not _valid(period[1], query):
        return ''
    years = set(_YEAR.findall(title))
    requested = set(_YEAR.findall(query))
    if len(years) != 1 or requested and requested != years:
        return ''
    intake = int(next(iter(years)))
    try:
        begin = datetime(*map(int, period.group(2, 3, 4, 5, 6)))
        end = datetime(int(period[7] or period[2]), *map(int, period.group(8, 9, 10, 11)))
    except ValueError:
        return ''
    if not (intake - 1 <= begin.year <= end.year <= intake and begin < end):
        return ''
    return period[1]


def registration_groups(title, body, question, query):
    """Quote the entire set of registration windows, not the first applicant group."""
    from .campus_admissions import registration_when

    if not (re.search(r'博士(?:研究)?生', title) and '招生' in title):
        return None
    if checklist_only(question) and '网上报名须知' in title:
        # A university-wide notice often directs candidates to the individual
        # department's list. Its general registration date never answers this turn.
        lines = [s.strip() for s in body.splitlines() if '申请材料清单' in s
                 and re.search(r'招生院系|院系|招生单位', s) and s.endswith('。')]
        if len(lines) == 1 and _valid(lines[0], query):
            return lines[0]
        return None
    if not (registration_when(question) or '网上报名须知' in question and '报名时间' not in question):
        return None
    years = set(_YEAR.findall(title))
    requested = set(_YEAR.findall(query))
    if len(years) != 1 or requested and requested != years:
        return ''
    heads = list(_HEADING.finditer(body))
    for i, h in enumerate(heads):
        if h[1].strip() not in ('网上报名时间', '报名和材料递交'):
            continue
        if i + 1 == len(heads):
            return ''
        section = body[h.start():heads[i + 1].start()].strip()
        if h[1].strip() == '网上报名时间':
            if len(re.findall(r'报名时间为\s*20\d\d', section)) < 2:
                return None
            if len(section) > 460 or not section.endswith('。'):
                return ''
        else:
            block = re.search(r'(?m)^（一）报名时间\s*\n([\s\S]{20,1180}?)\n（二）材料递交', section)
            if not block:
                return None
            section = block[0].rpartition('\n')[0].strip()
            tracks = re.findall(r'(?m)^(\d+[.．][㐀-鿿]{2,6})[：:]', section)
            if (tracks != ['1.直接攻博', '2.硕博连读', '3.普通招考']
                    or re.findall(r'(?m)^（(\d+)）', section) != ['1', '2'] or not section.endswith('。')):
                return ''
        # Remove only the parenthesized form URL. Every displayed fragment
        # remains an exact passage from the same section in document order.
        pieces = [part.strip() for part in re.split(r'（网址：https?://yz\.chsi\.com\.cn/tm/?）', section)]
        visible = ''.join(pieces)
        intake = int(next(iter(years)))
        if (not _valid(visible, query) or not _valid_days(visible) or any(not s for s in pieces)
                or re.search(r'更正|变更|延期|补报名|延长报名|暂停报名|作废', visible)
                or any(not intake-1 <= int(y) <= intake for y in re.findall(r'(20\d\d)年\d+月', visible))):
            return ''
        for period in re.finditer(
                r'(20\d\d)年(\d\d?)月(\d\d?)日(\d\d?):(\d\d)(?:至|-|—)'
                r'(20\d\d)年(\d\d?)月(\d\d?)日(\d\d?):(\d\d)', visible):
            try:
                if datetime(*map(int, period.groups()[:5])) >= datetime(*map(int, period.groups()[5:])):
                    return ''
            except ValueError:
                return ''
        return '\n…\n'.join(pieces)
    return None


def _submission(section):
    # Some PDFs wrap both the generic file name and the mail subject.
    for item in re.finditer(r'(?m)^(完成网上申请的学生于\d{1,2}\s*月\d{1,2}\s*日前提交资格审查材料)\s*'
                            r'至电子邮箱[.\w-]+@[.\w-]+，(邮件主题为[^。]{1,110}。)[ \t]*$', section):
        part = item[2]
        if _NAMING.fullmatch('，' + re.sub(r'\s+', '', part)):
            return [item[1], part]
    return []


def admission_segments(title: str, body: str, question: str, query: str) -> list[str]:
    """Caller verifies ownership, original link and completeness; keep each returned group intact."""
    years = set(_YEAR.findall(title))
    requested = set(_YEAR.findall(query + ' ' + question))
    if (not re.search('招生|推免|推荐[^，。]{0,16}免试|预选拔', title) or re.search('名单|录取结果|公示|补充|拟录取', title)
            or len(years) != 1 or requested and years != requested
            or _CHANGE.search(title + body) or re.search('去年|今年|明年|上一届|最新|本届', query + question)
            or workflow_model.conflicting_admission_track(title, query, {})):
        return []
    exam = re.search('考核|复试|面试|笔试', question)
    registration = (not checklist_only(question)
                    and re.search('报名|申请流程|截止|资格审查|提交材料|申请时间', question))
    postal = doctoral_postal_list(title, body, question)
    if postal and ('博士' not in query or len(re.findall(r'(?m)^（[一二三四五]）纸质申请材料寄送[ \t]*$', body)) != 1
                   or re.search('硕博连读|直博|直接攻博|专项|应届|在读博士|定向|复审|复试|面试|非全日制|同等学力',
                                title + query + question)
                   or any(track in query + question and track not in title for track in ('学术学位', '专业学位'))):
        return []
    materials = asks_for_materials(question) and len(_WRITTEN.findall(body)) == 1
    eligibility = re.search('条件|报名资格|报考资格', question)
    headings = list(_HEADING.finditer(body))
    if len({h[1].strip() for h in headings}) != len(headings):
        return []
    parts = []
    historical_scope = False
    historical_exam = False
    for i, start in enumerate(headings):
        key = start[1].strip()
        section = body[start.start():headings[i + 1].start() if i + 1 < len(headings) else len(body)].strip()
        if len(section) > 4000:
            continue
        if postal:
            if (key == '报名安排' and i + 1 < len(headings)
                    and headings[i + 1][1].strip() in ('材料审核', '资格审查')):
                parts.extend(_postal_materials(section))
            continue
        if (key == '报考流程' and '博士研究生招生简章' in title and '博士' in query
                and not re.search('硕博连读|直博|直接攻博|专项|统考|同等学力|应届|定向|复审|考核|面试|资格|条件', query)
                and (asks_for_materials(question) or registration or '招生简章' in question)):
            parts.extend(_doctoral_steps(section, asks_for_materials(question), not checklist_only(question),
                                         int(next(iter(years)))))
        if eligibility and key in ('申请条件', '报考条件') and i + 1 < len(headings):
            parts.append(_conditions(section))
        if (exam and '流程' in question and '推免' in title and key == '工作安排'
                and i + 1 < len(headings) and headings[i + 1][1].strip() == '考核内容'):
            # Keep screening conditions and time qualifications with the test overview.
            mode = re.search(r'(?m)^我院(20\d\d)年推免研究生招生采用[^\n。]{2,25}考核方式。$', section)
            steps = re.search(r'(?m)^\d+[.．]资格审查[：:][^\n]{1,80}。\s*'
                              r'(?:[^\n]{1,140}。\s*)?\d+[.．]考核时间[：:][^\n]{2,60}'
                              r'(?:\s*（[一二三]）地点[：:][^\n]{2,50})?\Z', section)
            overview = re.match(r'[一二三四五六七八九十]+、考核内容\s+考核内容包括[^。\n]{8,125}。',
                                body[headings[i + 1].start():])
            if mode and mode[1] in years and steps and overview:
                parts.extend((mode[0], steps[0], overview[0]))
        if exam and key in ('综合考核', '复试考核'):
            parts.append(_review(section))
        if exam and '历史通知' in title and '预选拔' in key:
            limit = re.search(r'(?m)^[^。\n]{1,75}预选拔[^。\n]{1,35}仅(?:开放|面向)[^。\n]{2,40}。$', section)
            if limit:
                historical_scope = True
                parts.append(limit[0])
        if exam and '复试' in key:
            detail = re.search(r'(?m)^\d+[.．]复试考核内容[^\n]{1,100}。\s*\d+[.．]复试考核采用'
                               r'[^\n]{1,60}。\s*笔试时间[：:][^\n]{1,160}面试[^\n]{1,100}。$', section)
            if detail:
                historical_exam = True
                parts.append(detail[0])
        if key in ('申请程序', '报名程序', '申请流程', '申请材料'):
            if registration:
                parts.extend(_application_steps(section))
            if materials:
                parts.append(_ordered_materials(section, years))
        if registration and key in ('资格审查', '材料审核'):
            parts.extend(_submission(section))
        if registration and re.search('面试|复试', key):
            schedule = re.search(r'(?m)^[^\n]{1,35}组织两\s*轮面试。\s*第一轮面试时间：[^。]{1,80}'
                                 r'资格审核\s*材料提交截止时间：[^。]{1,18}。\s*第二轮面试时间：[^。]{1,80}'
                                 r'资格审核\s*材料提交截止时间：[^。]{1,18}。$', section)
            if schedule:
                parts.append(schedule[0])
    parts = list(dict.fromkeys(p for p in parts if p))
    if '历史通知' in title and not (historical_scope and historical_exam):
        return []
    intake = int(next(iter(years)))
    if any(not intake - 1 <= int(y) <= intake
           for part in parts for y in re.findall(r'(20\d\d)\s*年\s*\d{1,2}\s*月(?!\s*以前)', part)):
        return []
    return parts if all(part in body and _valid_days(part) and _valid(part, query) for part in parts) else []
