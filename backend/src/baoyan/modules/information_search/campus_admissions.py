"""Match the admissions office's live entries to the requested programme, not just its year."""
import re

from .admission_documents import inactive_or_unrelated_notice

OFFICES = {'复旦大学': '研究生院', '厦门大学': '招生网'}
_BROCHURE = re.compile('招生(?:简章|章程)')
_DEGREE = re.compile(r'(?<!硕)博士(?!后)|硕士')
_CENTRE = re.compile(r'报考点|考点|考区|考场')
_AID = re.compile(r'残疾|合理便利|无障碍')
_TRACKS = (
    re.compile(r'少数民族|少民骨干|少骨|民族骨干|骨干计划'),
    re.compile(r'退役|士兵计划'),
    re.compile(r'推免|推荐免试|免试攻读'),
    re.compile(r'硕博连读'),
    re.compile(r'直博|直接攻博|直接攻读博士'),
    re.compile(r'港澳台|港澳臺'),
    re.compile(r'留学生|国际学生'),
)


def campus_scope(school, remaining):
    """Only infer a campus-wide office for a stand-alone, unambiguous degree request."""
    office = OFFICES.get(school)
    if not office:
        return ''
    if re.fullmatch(
            r'(?:20\d\d[年级届]?)?(?:博士|硕士)(?:研究)?生(?:招生)?'
            r'(?:章程|简章|报名公告|网上报名须知|网上报名公告|(?:网上)?报名(?:截止)?时间)[？?。]?',
            re.sub(r'\s+', '', remaining)):
        return office
    return ''


_REGISTRATION_WHEN = re.compile(
    r'(?:请问|那|请告诉我)?(?:网上)?(?:报名(?:的)?(?:截止)?(?:时间|日期|到哪天|什么时候|到什么时候|几号|哪天)'
    r'(?:是(?:什么时候|哪天|几号|什么)|截止|开始|结束)?|(?:什么时候|哪天|几号)(?:开始|截止|可以)?报名|'
    r'(?:报名)?(?:什么时候|哪天|几号)?截止(?:[到是](?:什么时候|哪天|几号)|了吗|呢)?)'
    r'[？?。]?')


def registration_when(question):
    return bool(_REGISTRATION_WHEN.fullmatch(re.sub(r'\s+', '', question)))


def office_followup(school, unit, topic, question):
    """Keep the same publisher on later turns, even if the user only named the university."""
    if not unit or unit != OFFICES.get(school):
        return
    # The ordinary application notice points to the intake charter for the
    # registration window. Do not switch programmes or use a test-centre notice.
    topic = re.sub(r'\s+', '', topic).rstrip('？?。')
    notice = re.fullmatch(r'(20\d\d)年硕士研究生(?:招生)?网上报名公告', topic)
    if school == '厦门大学' and notice and registration_when(question):
        topic = notice[1] + '年硕士研究生招生章程'
    return ' '.join((school, unit, topic, question.strip()))


def brochure_section(directory, links, request):
    """Accept a visible link to the named sibling section, never a guessed article URL."""
    if not _BROCHURE.search(request):
        return
    expected = {
        'https://zs.xmu.edu.cn/sss.htm': 'https://zs.xmu.edu.cn/sss/zsjz.htm',
        'https://zs.xmu.edu.cn/bss.htm': 'https://zs.xmu.edu.cn/bss/zsjz.htm',
    }.get(directory)
    if expected and {url for url, label, _ in links if _BROCHURE.fullmatch(label)} == {expected}:
        return expected


def campus_matches(label, request):
    """Apply to the listing and again to the actual title, including indexed results."""
    title = re.sub(r'\s+', '', label)
    question = re.sub(r'\s+', '', request)
    if not title or inactive_or_unrelated_notice(title, question):
        return False
    levels = set(_DEGREE.findall(question))
    if len(levels) == 1 and '硕博' not in question and set(_DEGREE.findall(title)) != levels:
        return False
    if _BROCHURE.search(question) and not _BROCHURE.search(title):
        return False
    for pattern in _TRACKS:
        if bool(pattern.search(question)) != bool(pattern.search(title)):
            return False
    if '专项' in question and '专项' not in title and not any(p.search(question) for p in _TRACKS):
        return False
    if bool(_AID.search(question)) != bool(_AID.search(title)):
        return False
    if not _AID.search(question) and bool(_CENTRE.search(question)) != bool(_CENTRE.search(title)):
        return False
    if '预通知' in title and '预通知' not in question:
        return False
    if re.search('报[名考]须知|报名公告', question) and not re.search('报[名考]须知|报名公告', title):
        return False
    return True
