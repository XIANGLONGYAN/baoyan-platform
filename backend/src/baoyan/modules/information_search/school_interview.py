"""A narrowly scoped university reference when department searches were empty."""
import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
import re
from urllib.parse import urlsplit

from baoyan.web_sources import WebError, official_url
from . import workflow_model as model
from .official import DOMAINS, SCHOOL_DOMAINS, WORKFLOW_READ_ALL, YEAR, institution_domain
from .workflow_models import Card


# Reviewed admissions portals only, never a user- or model-provided host.
PORTALS = {'北京邮电大学': 'zsc.bupt.edu.cn'}
_INCOMPATIBLE = re.compile(
    r'https?://|只|仅|限于|排除|不要|不看|不查|不含|除了|学院自身|学院自己|院系自己|院级|非校级|'
    r'经验|经历|面经|回忆|分享|亲历|真题|具体题|往届|考生反馈|同学反馈|题库|计算题|考题|学长|学姐|'
    r'机试|上机|笔试|英语|英文|口语|编程|追问|例题|分数|占比|时长|多久|通知时间|名单|预审|夏令营|'
    r'博士|直博|考研|统考|统招|资格|校内|本校|比较|对比|区别|今年|去年|明年|上届|前年|近(?![2两二]年)[0-9一二三四五六七八九十]+年|往年'
)


def _years():
    # The second half of a calendar year opens the next intake.
    today = datetime.now(timezone(timedelta(hours=8))).date()
    latest = today.year + int(today.month >= 7)
    return {latest - 1, latest}


def _scope(goal, question, initial):
    from .workflow_fallback import term
    school, department = term(goal, 'school'), term(goal, 'department')
    if school not in PORTALS or not department or term(goal, 'exclusions'):
        return None
    if any(goal.get(k, {}).get('status') == 'needs_recheck' for k in ('school', 'department')):
        return None
    context = ' '.join((initial, question, *(term(goal, k) for k in
                           ('stage', 'content', 'focus', 'direction', 'time_range'))))
    compact = re.sub(r'\s+', '', context)
    if (school not in initial or department not in initial or not model.receiving_interview(question, goal)
            or not re.search('推免|保研|推荐免试', initial)
            or re.search(r'大学|学院|学部|学系', compact.replace(school, '').replace(department, ''))
            or _INCOMPATIBLE.search(compact) or re.search(r'(?<!\d)\d{2}[年级届]', compact)
            or not re.search(r'(?:面试|复试).{0,8}(?:考什么|考哪些|怎么考|内容|考核什么|考察什么)', question)):
        return None
    years = {int(y) for y in YEAR.findall(compact)}
    if len(years) > 1 or (years and re.search('近[两二2]年', compact)):
        return None
    return school, years or _years()


def _passage(text):
    # Require an explicit content heading. Do not treat timing, results,
    # department appendices or institution-specific exceptions as the syllabus.
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    for i, line in enumerate(lines):
        if not re.fullmatch(r'[（(]?\d*[）).．、]?\s*(?:面试|复试)(?:考核)?内容[：:]?', line):
            continue
        for index in range(i+1, min(i+9, len(lines)-1)):
            heading = lines[index]
            if re.search(r'学院|学部|专项|直博|博士|夏令营|统考|录取|附件|^\d+[.．、]|^[一二三四五六七八九十]+、|^[(（][一二三四五六七八九十]', heading):
                break
            if re.fullmatch(r'[（(]?\d*[）).．、]?\s*专业面试[：:]?', heading):
                quote = lines[index+1]
                if (re.fullmatch(r'(?:主要|重点)?考核[^\n]{6,225}。', quote)
                        and not re.search(r'[\d%％@]|学院|学部|专项|博士|另行|除外|录取|加试|报名|https?|\]\(', quote)):
                    return quote
                break
    return ''


def _verified(source, school, years):
    url = official_url(source.get('url'), DOMAINS)
    body = (source.get('read_text') or '').strip()
    title = re.split(r'[-—|｜]', source.get('title') or '', maxsplit=1)[0].strip()
    if (not url or urlsplit(url).hostname != PORTALS[school] or institution_domain(url) != SCHOOL_DOMAINS.get(school)
            or source.get('platform') != 'official' or source.get('read_status') != 'readable'
            or source.get('retrieval_method') not in ('browser', 'official_reader') or not body
            or not re.fullmatch(re.escape(school) + r'20\d{2}年接收(?:优秀应届本科毕业生免试攻读研究生|推免生)'
                                r'(?:工作|实施)?(?:办法|方案|细则)', title)):
        return None
    year = int(YEAR.search(title).group())
    intakes = re.findall(re.escape(school) + r'(20\d{2})年接收', body[:240])
    if (year not in years or any(int(y) != year for y in intakes) or not re.search('面试|复试', body)
            or re.search(r'^(?:【|\[)?(?:转载|转发|摘自)', body)):
        return None
    return year, url, title, body


def present(data, doc):
    """Expose a source card and its original for bookmarks, never a department claim."""
    did = doc['doc_id']
    card = Card(doc_id=did, goal_id=doc['goal_id'], title=doc['title'], url=doc['url'], platform='official',
                publisher='校级要求', summary=doc['school_quote'], read_text=doc['body'],
                retrieval_method=doc['retrieval_method'], text_truncated=doc['text_truncated'])
    data.update(cards=[card.model_dump()], documents=[*data.get('documents', []), doc], answer_blocks=[],
                displayed_doc_ids=[did], exposed_doc_ids=[did], can_continue=True)


def _scut_intake(goal, question, initial):
    from .workflow_fallback import term
    school = '华南理工大学'
    if school not in initial or term(goal, 'school') not in ('', school) or term(goal, 'exclusions'):
        return None
    context = initial + ' ' + question
    if (re.search(r'大学|只(?:看|查|搜|找)(?:学院|院系)|仅限|院级|学院自身|学院自己|不要|不查|名单|公示|成绩|统考|考研|夏令营|'
                  r'博士|直博|历年|对比|比较|换成|改查|https?://', context.replace(school, ''))
            or not re.search('推免|推荐免试', initial)
            or not re.search('面试|复试', initial)
            or not re.search('面试|复试|官网原文依据|官网明确要求', question)):
        return None
    years = set(YEAR.findall(context + ' ' + term(goal, 'time_range')))
    return next(iter(years)) if len(years) == 1 else None


def _scut_answer(body, quote):
    # The linked directory rolls over to the next intake. Only quote the dated notice.
    confirmation = re.search(
        re.escape(quote) + r'(?:（\[https://yanzhao\.scut\.edu\.cn/MasterTm/Jsfa\.aspx\]'
        r'\(https://yanzhao\.scut\.edu\.cn/MasterTm/Jsfa\.aspx\)）)?。\s*'
        r'请各位考生根据院（系）复试安排在华南理工大学接收推荐免试研究生预报名系统'
        r'(?:（\[点击\]\(https://yanzhao\.scut\.edu\.cn/MasterTm/Signin\.aspx\)）)?'
        r'查看是否获得复试资格，并及时确认是否参加复试。', body)
    if confirmation:
        return (f'复试时间和考核内容以院系方案为准。华南理工大学研招办通知写明：“{quote}”。'
                '请在推免预报名系统查看复试资格，并及时确认是否参加复试。', confirmation.group())
    return f'华南理工大学研招办通知写明：“{quote}”。', quote


def reuse_notice(previous, goal, displayed_id, data):
    """Only reuse the single cited university notice already shown in this task."""
    from .workflow_fallback import term
    cards = previous.get('cards', [])
    prior = previous.get('scope', {}).get('goals', [])
    if len(cards) != 1 or cards[0]['doc_id'] != displayed_id or len(prior) != 1:
        return False
    doc = next((d for d in previous.get('documents', []) if d['doc_id'] == displayed_id), None)
    if (not doc or doc.get('school_reference') != '华南理工大学' or doc.get('text_truncated')
            or doc.get('platform') != 'official' or doc['goal_id'] != goal['goal_id']
            or cards[0]['url'] != doc['url'] or cards[0].get('read_text') != doc.get('body')):
        return False
    if any(term(prior[0], key) != term(goal, key)
           for key in ('school', 'department', 'time_range', 'stage', 'exclusions')):
        return False
    quote = doc.get('school_quote', '').removeprefix('校级通知 · ')
    visible = previous.get('answer_blocks', [])
    blocks = previous.get('pre_diandian_answers', visible)
    if (not quote or quote not in doc['body'] or len(blocks) != 1
            or blocks[0]['goal_id'] != goal['goal_id']
            or not re.fullmatch(r'具体安排见各接收院系20\d\d年研究生招生预推免接收工作复试方案', quote)
            or blocks[0]['text'] != _scut_answer(doc['body'], quote)[0]):
        return False
    refs = blocks[0].get('citations', [])
    if (len(refs) != 1 or refs[0]['doc_id'] != displayed_id or refs[0].get('url') != doc['url']
            or refs[0].get('evidence_id') != 'school_notice'
            or not any(b['goal_id'] == goal['goal_id'] and refs[0] in b['citations'] for b in visible)):
        return False
    present(data, doc)
    data['answer_blocks'] = blocks
    data['platform_status'] = {'official': 'reused'}
    return True


def _scut_plan(year):
    from .official_direct import _links, _html
    title = f'关于公布各院（系）{year}年研究生招生预推免接收工作复试方案的通知'
    for page in ('list', 'list2', 'list3'):
        url = f'https://yz.scut.edu.cn/sszs/{page}.htm'
        matches = {href for href, label, _ in _links(url) if label == title and re.fullmatch(
            r'https://yz\.scut\.edu\.cn/20\d\d/\d{4}/c\d+a\d+/page\.htm', href)}
        if not matches:
            continue
        if len(matches) != 1:
            return None
        target = matches.pop()
        result = _html(target)
        if not result:
            return None
        article = result[0]
        body = article['text']
        quote = f'具体安排见各接收院系{year}年研究生招生预推免接收工作复试方案'
        if (article['url'] != target or article['title'].strip() != title or article.get('text_truncated')
                or '华南理工大学研究生招生办公室' not in body[-150:] or quote not in body
                or '复试资格审核' not in body):
            return None
        return target, title, body, quote
    return None


async def _scut_reference(goal, year, data, budget, save):
    if budget.remaining() < 2:
        return False
    attempt = dict(stage='web_fallback_school_reference', query=f'华南理工大学 {year} 推免复试方案', readable=0)
    data['web_fallback_attempts'].append(attempt)
    save('searching')
    try:
        result = await budget.wait(asyncio.to_thread(_scut_plan, year), timeout=min(12, budget.remaining() - 1))
    except (WebError, TimeoutError, OSError, ValueError, RecursionError):
        return False
    if not result:
        return False
    url, title, body, quote = result
    attempt['readable'] = 1
    doc = dict(doc_id='school_' + hashlib.sha256(url.encode()).hexdigest()[:16], goal_id=goal['goal_id'],
               title=title, url=url, platform='official', publisher='校级要求', body=body,
               school_reference='华南理工大学', school_quote='校级通知 · ' + quote,
               retrieval_method='official_reader', text_truncated=False, created_at='')
    present(data, doc)
    citation = dict(doc_id=doc['doc_id'], evidence_id='school_notice', url=url, label=title)
    text, passage = _scut_answer(body, quote)
    data['answer_blocks'] = [dict(goal_id=doc['goal_id'], text=text, citations=[citation])]
    # The joint summary must be able to cite the same verified passage as the standalone answer.
    data.setdefault('synthesis_materials', {})[doc['doc_id']] = dict(
        doc_id=doc['doc_id'], goal_id=doc['goal_id'], title=title, platform='official', url=url,
        evidence=[dict(evidence_id='school_notice', quote=passage)],
        contributions=[dict(text=text, evidence_ids=['school_notice'])])
    data.setdefault('platform_status', {})['official'] = 'partial'
    data.get('platform_reasons', {}).pop('official', None)
    return True


async def supplement(runtime, owner, goal, question, initial, data, budget, save):
    if year := _scut_intake(goal, question, initial):
        return await _scut_reference(goal, year, data, budget, save)
    scope = _scope(goal, question, initial)
    if not scope or budget.remaining() < 2:
        return False
    school, years = scope
    query = f'{school} 招生网 推免 面试 考核 site:{PORTALS[school]}'
    attempt = dict(stage='web_fallback_school_reference', query=query, readable=0)
    data['web_fallback_attempts'].append(attempt)
    save('searching')
    token = WORKFLOW_READ_ALL.set(True)
    try:
        sources = await budget.wait(runtime.fallback_search(owner, query, original_query=False), timeout=12)
    except (WebError, TimeoutError, OSError) as error:
        attempt['error'] = getattr(error, 'code', type(error).__name__)
        return False
    finally:
        WORKFLOW_READ_ALL.reset(token)
    verified = [(page, source) for source in sources if (page := _verified(source, school, years))]
    if not verified:
        return False
    attempt['readable'] = len(verified)
    (year, url, title, body), source = max(verified, key=lambda row: row[0][0])
    method = source['retrieval_method']
    data.setdefault('platform_status', {})['official'] = 'partial'
    data.get('platform_reasons', {}).pop('official', None)
    quote = _passage(body)
    if not quote:
        data.setdefault('school_plan_links', []).append(dict(title='校级要求 · ' + title, url=url, retrieval_method=method))
        return True
    doc = dict(doc_id='school_' + hashlib.sha256(url.encode()).hexdigest()[:16], goal_id=goal['goal_id'],
               title=title, url=url, platform='official', publisher='校级要求', body=body,
               school_reference=school, school_quote=f'{year}年校级要求 · 专业面试原文\n{quote}',
               retrieval_method=method, text_truncated=bool(source.get('text_truncated')), created_at='')
    present(data, doc)
    return True
