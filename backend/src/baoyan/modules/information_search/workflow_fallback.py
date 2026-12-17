"""Two official-web attempts, then a bounded school reference only for eligible empty turns."""
import asyncio
import hashlib
from urllib.parse import urljoin, urlsplit
import re

from fastapi import HTTPException
from httpx2 import HTTPError
from ..xiaohongshu.connector.model import ModelProtocolError
from baoyan.web_sources import WebError, official_url

from . import workflow_model as model
from .official import direction_matches, joint_direction
from .workflow_models import Card, Composition
from .public_terms import public_terms


def term(goal, key):
    field = goal.get(key, {})
    if field.get('status') in ('missing', 'unrestricted', 'skipped'):
        return ''
    value = field.get('value') or ''
    return ' '.join(value) if isinstance(value, list) else value


def official_topic_terms(text):
    matches = re.findall(r'20\d{2}届|夏令营|推免|保研|推荐免试|免试攻读|统考|考研|全国硕士研究生招生考试|统一考试|'
                         r'(?:硕士|博士)(?:研究)?生(?:网上)?报名|博士(?:招生|申请|考核)|'
                         r'申请考核制|直博|考博|待录取|确认|截止|导师|师资|复试|面试|招生|公告', text)
    return list(dict.fromkeys(matches))


def named_mentor(goal, question):
    if (not question or re.search(r'比较|对比|分别|其他|另[一外]|还有|补充.{0,16}(?:导师|老师|教授)', question)
            or len(re.findall(r'老师|教授', question)) != 1):
        return ''
    # Prefer a name confirmed in both the interpreted goal and the current turn.
    # A short follow-up often has a broad inherited goal, but names the person directly.
    match = re.match(r'^([\u3400-\u9fff·]{2,4}?)(老师|教授)', term(goal, 'content'))
    if not match or match[0] not in question:
        match = re.match(r'^\s*(?:请问|请查一下|再查一下|再看看|那|请介绍一下)?\s*'
                         r'([\u3400-\u9fff·]{2,4}?)(?:老师|教授)(?=怎么|如何|呢|的|团队|课题组|[，。？！?]|$)', question)
    if not match:
        return ''
    name = match[1]
    generic = (r'哪些|哪位|什么|几个|几位|一位|多位|本院|学校|学院|导师|相关|目标|这位|某位|该位|这个|那个|'
               r'上述|之前|上面|年轻|推荐|方向|介绍|再找|所有|研究|负责|优秀|海外|任课|实验室|大学|专业|'
               r'好的|匹配|合适|看看|适合|一下|的$')
    return '' if re.search(generic, name) else name


def _direction(goal, question):
    # A short follow-up may be more specific than the inherited direction.
    pair = joint_direction(question) or joint_direction(term(goal, 'direction')) or joint_direction(term(goal, 'focus'))
    if pair:
        return '+'.join(pair)
    direction = re.split(r'[，。；;、]|海外经历|就业去向|留学经历|毕业去向', term(goal, 'direction'))[0].strip()
    if re.fullmatch(r'(?:研究)?方向不限|不限(?:研究方向|方向)?|不限制(?:研究方向|方向)?', direction):
        return ''
    # The planner can assign the admission task itself to the direction slot.
    # Only discard a complete generic phrase, never a discipline or qualifier.
    if re.fullmatch(r'(?:接收)?(?:推荐免试研究生|推免生?)的?(?:申请条件|申请资格|报名条件|接收条件|申请材料|报名材料)',
                    re.sub(r'\s+', '', term(goal, 'direction'))):
        return ''
    return direction


def school_policy_query(goal, question):
    school = term(goal, 'school')
    # Keep the topic and intake of a spoken request such as “报名要交什么材料”.
    # Require the whole remainder to be the same simple request we accept for
    # a follow-up. A qualifier (programme, exception, special track) stays intact.
    compact = re.sub(r'\s+', '', question)
    material = re.fullmatch(
        r'(?:只[查看]官网[,，]?)?' + re.escape(school)
        + r'(?:(20\d{2})年?)?(?:接收)?(?:推免生?|推荐免试研究生)的?'
          r'([^，,。？?]+)[，,。？?]?(?:只[查看]官网[。]?)?', compact)
    if material and asks_for_materials(material[2]):
        period = policy_period(goal)
        if (not school or term(goal, 'department') or _direction(goal, question) or term(goal, 'exclusions')
                or term(goal, 'focus') not in ('', '申请材料', '报名材料')
                or term(goal, 'stage') not in ('', '推免', '保研', '推免（保研）', '推免（接收推免生）', '推荐免试')
                or (period and not re.fullmatch(r'20\d{2}年?', period))
                or (period and material[1] and period[:4] != material[1])):
            return ''
        return ' '.join(filter(None, (school, material[1] or period[:4], '接收推免生', '报名材料')))
    # A conversational eligibility question may contain no literal “申请条件”.
    # Only normalize the full, unqualified question. A follow-up about another
    # year, programme or subject must still use its own scope.
    plain = re.fullmatch(
        r'(?:只[查看]官网[,，]?)?(' + re.escape(school)
        + r'(?:20\d{2}年?)?接收(?:推免生?|推荐免试研究生))(?:需要|要|需)?(?:满足|具备|符合)?'
          r'(?:哪些|什么)条件[，,？?。]?(?:只[查看]官网[。]?)?', re.sub(r'\s+', '', question))
    if plain and not term(goal, 'focus') and term(goal, 'stage') in (
            '', '推免', '保研', '推免（保研）', '推免（接收推免生）', '推荐免试'):
        question = plain[1] + '申请条件'
    if (not school or school not in question or term(goal, 'department') or _direction(goal, question)
            or term(goal, 'exclusions') or not re.search('推免|推荐免试|免试攻读', question)
            or not re.search('申请条件|申请资格|报名条件|申请材料|报名材料|接收条件', question)
            or re.search('学院|专项|博士|直博|夏令营|复试|面试|毕业|届|对比|比较|排除|不要|https?://', question)):
        return ''
    years = set(re.findall(r'(?<!\d)20\d{2}(?!\d)', question + ' ' + term(goal, 'time_range')))
    if not years and not term(goal, 'time_range') and re.fullmatch(
        r'(?:只[查看]官网[,，]?)?' + re.escape(school)
        + r'(?:接收)?(?:推免生?|推荐免试研究生)(?:的|有哪些)?(?:申请条件|申请资格|报名条件|接收条件)'
          r'(?:有哪些|是什么)?[，,？?。]?(?:直接搜索[。]?)?', re.sub(r'\s+', '', question)
    ):
        return f'{school} 接收推免生 办法 研究生招生网'
    if len(years) != 1:
        return ''
    return f'{school} {years.pop()} 接收推免生 办法 研究生招生网'


def refined(goal, original='', *, mentor=False, person=''):
    from .registration_notice import intake_year
    if not mentor and not person and (policy := school_policy_query(goal, original)):
        return policy
    direction = _direction(goal, original)
    content = term(goal, 'content')
    topics = ['导师'] if mentor or re.search(r'导师|教师|教授|研究方向|师资', content) else []
    context = ' '.join(term(goal, key) for key in ('content', 'focus', 'time_range'))
    if not official_topic_terms(context):
        context = original
    topics.extend(official_topic_terms(model.admission_query(context, original, goal)))
    # Expand the first attempt only. The second can still use the original wording.
    if model.receiving_interview(original, goal) and re.search('预审|预选拔', original + context):
        topics.extend(('招生', '预选拔'))
    year = intake_year(goal, original)
    if not mentor and '推免' in topics and '复试' in topics:
        period = term(goal, 'time_range')
        years = set(re.findall(r'(?<!\d)20\d{2}(?!\d)', original + ' ' + period))
        if (len(years) == 1 and (re.fullmatch(r'20\d{2}年?', period)
                or (not period and goal.get('time_range', {}).get('status') in (None, 'missing')
                    and re.search(r'20\d{2}年(?:推免|推荐免试)', original)))
                and not re.search(r'20\d{2}[届级]|毕业|对比|比较', original)):
            year = years.pop() + '年'
    parts = (term(goal, 'school'), term(goal, 'department'), person or named_mentor(goal, original),
             direction[:36], year, *dict.fromkeys(topics))
    return ' '.join(filter(None, parts))[:128]


def asks_for_materials(question):
    return bool(re.fullmatch(r'(?:只(?:看|查)官网[,，]?)?(?:(?:报名|申请)|'
                             r'(?:需要|要|需)?(?:提交|交|准备|上传)?(?:什么|哪些)(?:报名|申请)|'
                             r'(?:报名|申请)?(?:需要|要|需)?(?:提交|交|准备|上传)?(?:什么|哪些))'
                             r'材料(?:呢)?[？?。]?(?:直接搜索[。]?)?', re.sub(r'\s+', '', question)))


def application_topic(question):
    if asks_for_materials(question):
        return '报名材料'
    if re.fullmatch(r'(?:只(?:看|查)官网[,，]?)?(?:报名|申请)(?:的)?'
                    r'(?:截止(?:时间|日期)?(?:是)?(?:什么时候|哪天)?|什么时候截止|何时截止)'
                    r'(?:呢|吗)?[?？。]?(?:只(?:看|查)官网[,，]?)?(?:直接搜索[。]?)?',
                    re.sub(r'\s+', '', question)):
        return '报名截止时间'
    return ''


def policy_period(goal):
    """Keep an explicit intake year when the model appends the admissions track to it."""
    period = term(goal, 'time_range').strip()
    if re.search('推免|推荐免试', term(goal, 'content') + term(goal, 'stage')):
        return re.sub(r'^(20\d{2}年?)\s*(?:推免|推荐免试)$', r'\1', period)
    return period


def policy_subject(goal):
    content = re.sub(r'\s+', '', term(goal, 'content'))
    return re.sub(r'^((?:20\d{2}年?)?)接收(?:推免生?|推荐免试研究生)(?:需要满足的|的)?条件$',
                  r'\1接收推免生申请条件', content)


def replacement_policy_queries(goal):
    """A bare school switch needs the previous subject and intake on every attempt."""
    topic = re.search(r'(?:申请|报名)(?:条件|资格|材料|截止时间)', policy_subject(goal))
    if not topic or not term(goal, 'school'):
        return ()
    prefix = ' '.join(filter(None, (term(goal, 'school'), policy_period(goal))))
    return (f'{prefix} 推免 {topic[0]}', f'{prefix} 接收推免生 {topic[0]} 研究生院',
            f'{prefix} 接收推荐免试研究生 {topic[0]}')


def application_retries(goal, topic, question):
    """Preserve the confirmed detail and scope if a short follow-up needs a web retry."""
    school, period = term(goal, 'school'), policy_period(goal)
    if (not school or topic not in ('材料提交截止时间', '报名截止时间', '报名材料')
            or term(goal, 'content') not in ('推免' + topic, '接收推免生' + topic) or term(goal, 'platforms') != 'official'
            or any(term(goal, key) for key in ('direction', 'exclusions', 'focus'))
            or (period and not re.fullmatch(r'20\d{2}年?', period))):
        return ()
    prefix = ' '.join(filter(None, (school, term(goal, 'department'), period)))
    detail = '报名材料 ' + question if topic == '材料提交截止时间' else question
    return f'{prefix} 接收推免生 {topic}', f'{prefix} 推免 {detail}'


def _web_queries(goal, question, initial, *, multi_followup=False, person=''):
    school, department = term(goal, 'school'), term(goal, 'department')
    direction, focus = _direction(goal, question), term(goal, 'focus')
    person = person or named_mentor(goal, question)
    changed_track = model.changed_admission_track(question, initial, goal)
    # Reuse the school and intake, not an earlier turn's eligibility question.
    topic = application_topic(question)
    if (not multi_followup and not person and not changed_track
            and topic
            and (not focus or focus == topic
                 or (topic == '报名材料' and re.fullmatch(
                     r'(?:报名|申请)?(?:需|要|需要)?(?:提交|准备|上传)?的?(?:申请|报名)?材料', focus))
                 or re.fullmatch(r'(?:仅查看|仅限|只看)?(?:学校)?(?:官网|官方网站)', focus.replace(school, '')))
            and school_policy_query(goal, initial)):
        year = re.search(r'20\d{2}', initial + ' ' + term(goal, 'time_range'))
        prefix = f'{school} {year[0]}' if year else school
        return f'{prefix} 接收推免生 {topic}', f'{prefix} 推免 {question}'
    mentor = bool(direction and not changed_track and
                  re.search('导师|教师|教授|师资|研究方向', term(goal, 'content') or initial))
    first = refined(goal, question, mentor=mentor, person=person)
    if focus and not changed_track:
        # A follow-up may repeat only one field from a multi-item focus.
        fields = goal['focus']['value']
        for field in fields if isinstance(fields, list) else [focus]:
            if field and field in public_terms(question) and field not in initial and field not in first:
                first = f'{first} {field[:36]}'[:128]
    second = initial
    if person and person not in initial:
        second = ' '.join(filter(None, (school, department, question)))
    elif multi_followup and direction and not changed_track:
        # The raw follow-up can name several schools with different directions.
        # Retry this goal only, using its own confirmed fields.
        parts = (school, department, '导师' if mentor else term(goal, 'content'), direction, focus)
        second = ' '.join(dict.fromkeys(filter(None, parts)))[:128]
    elif question and question.strip() != initial.strip() and any(
        value and value not in initial for value in (school, department, direction, focus)
    ):
        # Keep the current institution and task for a narrowed follow-up. Do not
        # send an entire multi-school question under one goal's institution.
        context = [school, department, direction, '导师' if mentor else '', focus]
        parts = [part for part in dict.fromkeys(context) if part and part not in question]
        second = ' '.join([*parts, question])
    if changed_track:
        second = model.admission_query(second, question, goal)
    return first, second


def eligible(scope, platforms):
    return [g for g in scope['goals'] if 'official' in (term(g, 'platforms').split() or platforms)
            and (term(g, 'school') or term(g, 'department'))]


def quoted_passages(parts, goal, *, title='', question=''):
    """Use independently addressable passages for the facts users compare."""
    subject = ' '.join(term(goal,key) for key in ('direction','content','focus'))
    scope = ' '.join((subject, term(goal,'stage'), question))
    if (re.search('推免|保研|免试|统考|考研|直博|考博|博士申请|复试|初试|面试|考核|夏令营|招生', scope)
            and not re.search('导师|师资|研究方向|教师|教授|课题组', subject)):
        # Admission documents also mention PhD degrees and supervisors. Use
        # the relevant notice paragraph instead of a mentor-profile snippet.
        terms = set(official_topic_terms(scope) + re.findall('初试|报名|考核|英语|科研|项目|双向选择|成绩|拟录取', scope))
        ranked = []
        for part in parts:
            line = part['text'].strip()
            if len(line)<15 or '](' in line or re.search('报名号|考生编号|身份证号|录取代码', line):
                continue
            if re.search('直博|博士研究生',line) and not re.search('直博|博士',subject+term(goal,'stage')):
                continue
            if not model.matching_notice_excerpt(line, title, question, goal):
                continue
            score = sum(word in line for word in terms)
            if score:
                ranked.append((score,part['paragraph_id'],line[:330]))
        if ranked:
            return {pid:line for _,pid,line in sorted(ranked,key=lambda row:-row[0])[:3]}
        return {}
    direction = term(goal,'direction')
    patterns = [pattern for pattern in [re.escape(direction) if direction else '',
        r'研究方向|研究领域|主要研究|主要从事|研究兴趣|研究内容',
        r'海外|访学|留学|访问学者|博士后', r'博士学位|教育(?:经历|背景)|工作经历|任职',
        r'毕业去向|就业|毕业生|校友去向',r'教授|讲师|研究员|博士生导师|硕士生导师'] if pattern]
    selected = {}
    # A labelled "research interests" heading can omit the more precise financed project
    # or publication which demonstrates a cross-disciplinary claim.
    words = set(re.findall(r'[a-zA-Z]{2,}',subject.casefold()))
    for run in re.findall(r'[㐀-鿿]{2,}',subject):
        words.update(run[i:i+size] for size in (2,3,4) for i in range(len(run)-size+1))
    words -= {'研究','方向','导师','教师','大学','学院','推荐','项目','领域','课题','教授','官网','原文','问题'}
    ranked = []
    for part in parts:
        text = part['text']
        if len(text)<12 or not re.search(r'基金|主持|课题编号|项目编号|论文题目|doi\b|发[表布]于',text,re.I):
            continue
        matches = [w for w in words if w in text.casefold()]
        if matches:
            ranked.append((sum(len(w) for w in matches),part,matches))
    for _,part,matches in sorted(ranked,key=lambda item:-item[0])[:2]:
        loc=part['text'].casefold().find(max(matches,key=len))
        start=max(0,loc-100)
        selected[part['paragraph_id']]=part['text'][start:start+330]
    for pattern in patterns:
        for index, part in enumerate(parts):
            if re.search(r'\]\([^)]*/list/[^)]*\)',part['text']):
                continue
            match = re.search(pattern,part['text'],re.I)
            if not match:
                continue
            # A heading alone is insufficient. Include the following substantive passage.
            chosen = part
            heading = re.sub(r'[A-Za-z\s：:]', '',part['text'])
            if len(heading) < 12 and index+1<len(parts):
                chosen = next((p for p in parts[index+1:index+4] if len(p['text'])>=12),part)
            start = max(0,match.start()-35) if chosen is part else 0
            excerpt = chosen['text'][start:start+330]
            if '](' in excerpt:
                excerpt = excerpt.split('](',1)[0].lstrip('[').strip()
            if len(excerpt)>=8:
                selected.setdefault(chosen['paragraph_id'],excerpt)
                break
    if not selected:
        chosen = next((p for p in parts if len(p['text'])>=16),parts[0])
        selected[chosen['paragraph_id']]=chosen['text'][:330]
    return selected


def supported_claims(assessment, title, question, goal):
    """Validate even a single-claim fallback against its own quoted evidence."""
    evidence = {e.evidence_id:e.quote for e in assessment.evidence}
    claims = []
    for item in assessment.contributions:
        quotes = [(title,evidence[eid]) for eid in item.evidence_ids if eid in evidence]
        text = model.filter_admission_text(item.text,question,goal,quotes)
        if text:
            claims.append({**item.model_dump(),'text':text})
    return claims


def school_plan_query(goal, question, primary, cards):
    """Look for the university's central directory only after outcomes alone."""
    school = term(goal, 'school')
    context = ' '.join((question, primary, term(goal, 'content'), term(goal, 'focus')))
    if (not school or not term(goal,'department') or not cards
            or not re.search('推免|推荐免试|保研', context)
            or not re.search('复试|面试|考核', context)
            or not re.search('方案|环节|安排|内容|细则|考什么|怎么考|考核|形式|流程|题型|追问', context)
            or re.search('https?://|统考|考研|夏令营|硕士统招|博士|名单|成绩|分数线|双选|仅限学院|只看学院', question)
            or not all(re.search('成绩|名单|双选|双向选择|分数线|拟录取', c['title']) for c in cards)):
        return ''
    return f'{school} 各院系 预推免 复试方案'


def _matching_plan(source, cards, question):
    from .official import DOMAINS, YEAR, institution_domain
    title = source.get('title','')
    url = official_url(source.get('url',''),DOMAINS)
    if (not url or source.get('platform')!='official' or source.get('read_status')!='readable'
            or not source.get('read_text','').strip() or source.get('retrieval_method')=='official_index'
            or not re.search('推免|推荐免试', title)
            or re.search('统考|考研|夏令营|博士招生|博士研究生招生|申请考核制', title)
            or not re.search('复试方案|复试安排|复试细则|复试工作方案|复试实施细则|复试考核方案',title)
            or institution_domain(url) not in {institution_domain(c['url']) for c in cards}):
        return None
    years = set(YEAR.findall(question)) or {y for c in cards for y in YEAR.findall(c['title'])}
    if years and years.isdisjoint(YEAR.findall(title)):
        return None
    return dict(title=title,url=url,retrieval_method=source.get('retrieval_method'))


_CENTRAL_PLAN = re.compile(r'各(?:招生)?院[（(]?系|各学院|各接收院')


def _department_plan_title(title, school, department):
    # Avoid substring matches such as 材料学院 inside 新材料学院.
    if not department:
        return False
    title = re.sub(r'\s+', '', title)
    prefix = r'(?:关于)?(?:公布|发布|印发)?(?:' + re.escape(school) + r')?(?:20\d{2}年(?:度)?)?'
    return bool(re.match(prefix + re.escape(department), title))


_INTERVIEW_COLUMNS = {
    ('北京大学', '计算机学院'): 'https://cs.pku.edu.cn/zsxx/yjszs.htm',
}


def _interview_heading(title, school, department, year):
    heading = re.sub(r'^20\d{2}\.\d{2}\.\d{2}', '', title).removesuffix('-' + school + department)
    return heading == school + department + year + '年推荐免试研究生复试安排'


def _notice_plan(old, school, department, year):
    from bs4 import BeautifulSoup
    from ..official_notices import reader
    from .official import DOMAINS

    host = urlsplit(old).hostname

    def check(url):
        if not official_url(url, DOMAINS) or urlsplit(url).hostname != host:
            raise WebError('OFFICIAL_REDIRECT_BLOCKED')

    def link(url, accept):
        final, mime, raw = reader.download(url, DOMAINS, check_redirect=check)
        if 'html' not in mime:
            return None
        for anchor in BeautifulSoup(raw, 'html.parser').select('a[href]'):
            label = re.sub(r'\s+', '', anchor.get_text(strip=True))
            if accept(label):
                dest = urljoin(final, anchor['href'])
                if official_url(dest, DOMAINS) and urlsplit(dest).hostname == host:
                    return dest
        return None

    def matches(title):
        if old == _INTERVIEW_COLUMNS.get((school, department)):
            return _interview_heading(title, school, department, year)
        heading = title.removeprefix(school)
        return (heading.startswith(department) and set(re.findall(r'20\d{2}', heading)) == {year}
                and re.search('推免|推荐免试', heading) and '实施细则' in heading
                and not re.search('博士|公示|名单|专项|夏令营', heading))

    column = old if old == _INTERVIEW_COLUMNS.get((school, department)) else link(old, lambda text: text == '通知公告')
    detail = column and link(column, matches)
    if not detail:
        return None
    page = reader.direct_read(detail, DOMAINS, attachments=False,
                              downloaded=reader.download(detail, DOMAINS, check_redirect=check))
    if not matches(page['title']) or school not in page['text'] or '复试' not in page['text']:
        return None
    return dict(platform='official', read_status='readable', url=page['url'], title=page['title'],
                read_text=page['text'], text_truncated=page['text_truncated'], retrieval_method='official_reader')


async def _current_plan(sources, goal, question, budget):
    from .official import DOMAINS

    school, department = term(goal, 'school'), term(goal, 'department')
    years = set(re.findall(r'20\d{2}', question + term(goal, 'time_range')))
    if (not school or not department or len(years) != 1 or not re.search('推免|推荐免试', question)
            or '复试' not in question or budget.remaining() < 3):
        return None
    year = years.pop()
    column = _INTERVIEW_COLUMNS.get((school, department))
    if column:
        if any(row.get('platform') == 'official' and row.get('read_status') == 'readable'
               and (row.get('read_text') or '').strip()
               and _interview_heading(row.get('title') or '', school, department, year)
               and urlsplit(row.get('url') or '').hostname == urlsplit(column).hostname
               for row in sources):
            return None
        try:
            return await budget.wait(asyncio.to_thread(_notice_plan, column, school, department, year), timeout=10)
        except (WebError, TimeoutError, OSError, ValueError):
            return None
    for source in sources:
        title = source.get('title', '')
        url = official_url(source.get('url', ''), DOMAINS)
        if (url and source.get('platform') == 'official' and source.get('read_status') == 'readable'
                and school in title and title.removeprefix(school).startswith(department)
                and re.search(r'20\d{2}年.*(?:推荐免试|推免).*实施细则', title) and year not in title):
            try:
                return await budget.wait(asyncio.to_thread(_notice_plan, url, school, department, year), timeout=10)
            except (WebError, TimeoutError, OSError, ValueError):
                return None


async def supplement(runtime, owner, row, request, scope, data, save, failure=None, *, budget=None):
    from . import registration_notice
    from .official import WORKFLOW_READ_ALL, DOMAINS
    from .workflow_displayed import matches_person
    from .workflow_runtime import explicit_official_links, paragraphs, validate_assessment
    goals = eligible(scope, data.get('selected_platforms', []))
    if not runtime.fallback_search or not goals or re.search(r'第(?:[一二三四五六七八九十]|\d+)篇', request.question):
        return False
    # An explicit request to read these pages should surface the direct result.
    # Other teachers found by keyword search cannot verify those pages.
    if (re.match(r'^\s*(?:请\s*)?(?:先\s*)?(?:打开|查看|读取|阅读|核对)', request.question)
            and explicit_official_links(request.question)
            and not re.search(r'再(?:搜|找|查)|另外|补充搜索', request.question)):
        return False
    recovered_query = data.get('recovered_interview_query')
    original = recovered_query or runtime.store.initial_question(owner, row['task'])
    excluded = set()
    if request.question.strip() == '再找一些':
        excluded.update(c['url'] for history in runtime.store.completed(owner,row['task']) for c in history.get('cards', []))
    cards, docs, materials = [], [], []
    seen = set()
    snapshots = set()
    attempts = data['web_fallback_attempts'] = []
    if failure:
        data['primary_error_code'] = failure
    budget = budget or model.Budget()
    complete_goals = set()
    card_by_id = {}
    needs_evidence = set()
    # Only an empty but successfully assessed *current* turn can reuse its
    # rejected outcome notice. A failed assessment must still get recovery.
    rejected_outcomes = {}
    if not failure and data.get('assessments') == [] and not data.get('cards'):
        rejected_outcomes = {
            (doc['goal_id'], doc['url'], doc['title'], doc['body'], bool(doc.get('text_truncated')),
             doc.get('retrieval_method')): doc['doc_id']
            for doc in data.get('documents', []) if doc.get('platform') == 'official'
        }
    reused = set()
    single_goal = len(scope['goals']) == 1
    current_question = recovered_query or (request.question if single_goal else '')
    exact = None
    multi_followup = not single_goal and request.question.strip() != original.strip()
    for original_mode in (False, True):
        before = len(docs)
        stage = 'web_fallback_original' if original_mode else 'web_fallback_refined'
        save('searching')
        by_query = {}
        for goal in goals:
            if goal['goal_id'] in complete_goals:
                continue
            person = (data.get('named_followup') if single_goal else None) or named_mentor(goal, current_question)
            detail = application_retries(goal, data.get('application_topic'), current_question) if single_goal else ()
            if detail:
                primary, retry = detail
            elif single_goal and data.get('changed_application_school') and (policy := replacement_policy_queries(goal)):
                _, primary, retry = policy
            else:
                primary, retry = _web_queries(goal, current_question, original, multi_followup=multi_followup, person=person)
            # Reuse the second attempt. An overview is a navigation link,
            # never evidence for a particular department's interview rules.
            directory = (school_plan_query(goal,current_question,primary,cards)
                         if original_mode and single_goal and not materials else '')
            query = public_terms(directory or (retry if original_mode else primary))
            direction = _direction(goal, current_question)
            if not query or budget.remaining() <= 0:
                continue
            if query not in by_query:
                token = WORKFLOW_READ_ALL.set(True)
                receipt = dict(stage='web_fallback_school_plan' if directory else stage, query=query, readable=0)
                attempts.append(receipt)
                try:
                    rows = await budget.wait(runtime.fallback_search(owner, query, original_query=original_mode and not directory), timeout=12 if directory else 32)
                except (WebError, TimeoutError, OSError) as error:
                    rows = []
                    receipt['error'] = getattr(error, 'code', type(error).__name__)
                finally:
                    WORKFLOW_READ_ALL.reset(token)
                by_query[query] = rows
                receipt['readable'] = sum(bool(r.get('read_text')) for r in rows if r.get('read_status') == 'readable')
            sources = by_query[query]
            if single_goal and not original_mode and not person:
                plan = await _current_plan(sources, goal, current_question, budget)
                if plan:
                    sources = [plan, *sources]
            intake = registration_notice.intake_year(goal, current_question)
            if directory:
                date_context = current_question if re.search(r'20[0-9]{2}',current_question) else original
                # A search for the university directory can also find an actual
                # departmental plan. Assess it separately, never cite the index.
                department = term(goal, 'department')
                plans = []
                for source in sources:
                    link = _matching_plan(source, cards, date_context)
                    if not link:
                        continue
                    if _CENTRAL_PLAN.search(link['title']):
                        data.setdefault('school_plan_links', [link])
                    elif _department_plan_title(link['title'], term(goal, 'school'), department):
                        plans.append(source)
                sources = plans
            for source in sources:
                url = official_url(source.get('url', ''), DOMAINS)
                body = source.get('read_text', '').strip()
                title = source.get('title', '')
                if registration_notice.mismatched_title(title, intake):
                    continue
                if not url or source.get('platform') != 'official' or source.get('read_status') != 'readable' or not body or url in excluded or (goal['goal_id'],url) in seen:
                    continue
                if model.unrelated_nomination_notice(title, body, current_question, goal):
                    continue
                if person and not matches_person(person, goal, title, body):
                    continue
                if re.search(r'导师|师资|教授|教师', term(goal,'content')):
                    name = re.split(r'[-–—|｜]', title, maxsplit=1)[0].strip()
                    name = name.removeprefix(term(goal,'school')).strip()
                    profile = (name not in ('教授','副教授','讲师','研究员','教师','博士生导师','硕士生导师') and re.fullmatch(r'[\u3400-\u9fff·]{2,6}',name)
                               and re.search(r'教授|讲师|导师|研究员|教师',title+body))
                    directory = re.search(r'教师主页|个人主页|师资(?:介绍|队伍)|导师(?:名单|简介|介绍|名录|(?:及信息)?一览表)|导师$',title)
                    if not (profile or directory):
                        continue
                # Raw question may describe an earlier school or omit the current department.
                # Do not attach earlier material to a changed goal on the strength of query text alone.
                if original_mode and any(value and value not in query and value not in title + body
                                         for value in (term(goal, 'school'), term(goal, 'department'))):
                    continue
                snapshot = (goal['goal_id'],title,re.sub(r'\s+', '', body))
                if snapshot in snapshots:
                    continue
                snapshots.add(snapshot)
                seen.add((goal['goal_id'],url))
                gid = goal['goal_id']
                doc_id = 'd' + hashlib.sha256((gid + url).encode()).hexdigest()[:20]
                if single_goal and school_plan_query(goal, current_question, primary, [{'title': title}]):
                    prior_id = rejected_outcomes.get((gid, url, title, body, bool(source.get('text_truncated')),
                                                      source.get('retrieval_method')))
                    if prior_id:
                        doc_id = prior_id
                        reused.add(doc_id)
                if not person and joint_direction(direction) and not direction_matches(title + '\n' + body, direction):
                    # Keep candidates available to the assessor: real pages may
                    # describe the intersection using specialist terminology.
                    needs_evidence.add(doc_id)
                parts = paragraphs(body)
                named_parts = [part for part in parts if person in part['text']] if person and person not in title else []
                # A preview is not evidence. For notices only show an explicit,
                # matching, non-scoring passage until assessment succeeds.
                quotations = quoted_passages(named_parts or parts, goal, title=title, question=current_question)
                text = model.filter_admission_text(next(iter(quotations.values()), ''), current_question, goal)
                card = Card(doc_id=doc_id,goal_id=gid,title=title or '院校官网原文',url=url,platform='official',
                            summary=text,read_text=body,retrieval_method=source.get('retrieval_method'),text_truncated=bool(source.get('text_truncated')))
                cards.append(card.model_dump())
                card_by_id[doc_id] = cards[-1]
                docs.append(dict(doc_id=doc_id,goal_id=gid,title=card.title,url=url,platform='official',publisher='',
                                 body=body,paragraphs=parts,retrieval_method=card.retrieval_method,text_truncated=card.text_truncated,created_at=''))
        # Reading a page makes it available as a card, not as a verified
        # contribution. Both the refined and the original query need assessment.
        if docs[before:]:
            for goal in goals:
                batch = [d for d in docs[before:] if d['goal_id']==goal['goal_id'] and d['doc_id'] not in reused]
                if not batch:
                    continue
                if single_goal and not explicit_official_links(current_question):
                    # A department PDF can first surface in the fallback search.
                    # Follow its verified referral before spending the remaining budget on other notices.
                    if '报名' in current_question and budget.remaining() > 5:
                        try:
                            campus = await budget.wait(
                                registration_notice.related_notice(batch, goal, current_question),
                                timeout=min(8, budget.remaining() - 4))
                        except (TimeoutError, OSError):
                            campus = None
                        if campus and campus['url'] not in excluded:
                            gid = goal['goal_id']
                            did = 'd' + hashlib.sha256((gid + campus['url']).encode()).hexdigest()[:20]
                            batch.append(dict(doc_id=did, goal_id=gid, title=campus['title'], url=campus['url'],
                                              platform='official', publisher='', body=campus['read_text'],
                                              paragraphs=paragraphs(campus['read_text']), retrieval_method='official_reader',
                                              text_truncated=False, created_at=''))
                    match = registration_notice.verified_passage(batch, goal, current_question)
                    if match:
                        doc, part = match
                        checked = registration_notice.literal_assessment(doc, part)
                        if checked and validate_assessment(checked, doc, registration_notice.assessment_scope(
                                goal, current_question, doc)):
                            from .workflow_synthesis_sources import capture
                            exact = checked
                            capture(data, [(doc, exact)])
                            docs.extend(d for d in batch if d not in docs)
                            card = next(c for c in data['cards'] if c['doc_id'] == doc['doc_id'])
                            cards[:] = [card]
                            card_by_id[doc['doc_id']] = card
                            materials[:] = [data['synthesis_materials'][doc['doc_id']]]
                            complete_goals.add(goal['goal_id'])
                            continue
                try:
                    assessed = await runtime._assess_documents(request, goal, batch, budget)
                except (HTTPException, HTTPError, ModelProtocolError, ValueError, TimeoutError, OSError):
                    continue
                for doc, assessment in assessed:
                    card = card_by_id[doc['doc_id']]
                    claims = supported_claims(assessment,card['title'],request.question,goal)
                    card['summary'] = ' '.join(c['text'] for c in claims)[:800]
                    if not claims:
                        continue
                    used = {eid for c in claims for eid in c['evidence_ids']}
                    materials.append(dict(doc_id=doc['doc_id'],goal_id=goal['goal_id'],title=card['title'],
                                          platform='official',evidence=[e.model_dump() for e in assessment.evidence if e.evidence_id in used],
                                          contributions=claims))
                    if assessment.satisfies_goal and len(claims)==len(assessment.contributions):
                        complete_goals.add(goal['goal_id'])
            if len(complete_goals)==len(goals):
                break
    data.pop('owner_for_links',None)
    data.pop('read_documents_for_links',None)
    if needs_evidence:
        unsupported = needs_evidence - {m['doc_id'] for m in materials}
        cards = [card for card in cards if card['doc_id'] not in unsupported]
        docs = [doc for doc in docs if doc['doc_id'] not in unsupported]
    if not cards:
        if single_goal and not data.get('cards') and not data.get('answer_blocks'):
            from . import school_interview
            if await school_interview.supplement(runtime, owner, goals[0], request.question, original,
                                                 data, budget, save):
                return True
        # Preserve the underlying model failure for diagnostics when both searches are empty.
        return not failure
    citations = {m['doc_id']:(m['goal_id'],{e['evidence_id'] for e in m['evidence']},card_by_id[m['doc_id']]) for m in materials[:10]}
    blocks = []
    try:
        composed = await model.call('compose',dict(question=request.question,goals=goals,approved_materials=materials[:10],
            coverage_summary={'limitations':'仅据引文汇总已知信息，未核实的推荐条件须标明。'},platform_status={},budget_status={}),
            'deepseek-flash',Composition,budget,runtime.runner) if materials else None
        if exact and composed:
            composed = registration_notice.preserve_deadline(current_question, exact, composed)
        for block in composed.answer_blocks if composed else ():
            valid = all(c.doc_id in citations and citations[c.doc_id][0]==block.goal_id and c.evidence_id in citations[c.doc_id][1] for c in block.citations)
            if valid:
                value=block.model_dump()
                for cite in value['citations']:
                    card=citations[cite['doc_id']][2]
                    cite.update(url=card['url'],label=card['title'])
                blocks.append(value)
    except (HTTPException, HTTPError, ModelProtocolError, ValueError, TimeoutError, OSError):
        pass
    # On an empty final composition, use only previously validated claims and
    # their precise citations. Raw fallback excerpts are still just source cards.
    answered = {block['goal_id'] for block in blocks}
    for material in materials:
        doc_id, goal_id = material['doc_id'], material['goal_id']
        if goal_id in answered:
            continue
        card = card_by_id[doc_id]
        claim = material['contributions'][0]
        blocks.append(dict(goal_id=goal_id, text=model.clean_answer_text(claim['text']), citations=[
            dict(doc_id=doc_id, evidence_id=eid, url=card['url'], label=card['title'])
            for eid in claim['evidence_ids']
        ]))
        answered.add(goal_id)
    for material in materials:
        material = {**material, 'url':card_by_id[material['doc_id']]['url']}
        data.setdefault('synthesis_materials',{}).setdefault(material['doc_id'],material)
    prior_cards=data.get('cards',[])
    prior_docs=data.get('documents',[])
    cards=list({c['doc_id']:c for c in [*cards,*prior_cards]}.values())
    docs=list({d['doc_id']:d for d in [*docs,*prior_docs]}.values())
    blocks=[*data.get('answer_blocks',[]), *blocks]
    data.update(cards=cards, documents=docs, answer_blocks=blocks, can_continue=True,
                displayed_doc_ids=[c['doc_id'] for c in cards[:10]],exposed_doc_ids=[c['doc_id'] for c in cards[:10]])
    data.setdefault('platform_status',{})['official']='completed' if len(complete_goals)==len(goals) else 'partial'
    data.get('platform_reasons',{}).pop('official', None)
    return True
