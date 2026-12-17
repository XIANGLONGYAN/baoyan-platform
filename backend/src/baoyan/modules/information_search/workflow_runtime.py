"""Interpret -> verified queries -> body assessment -> cited composition."""
import asyncio
from calendar import monthrange
from contextlib import nullcontext
from datetime import date, datetime, timezone, timedelta
from hashlib import sha256
import json
import re
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import HTTPException

from baoyan.modules.xiaohongshu.note_url import canonical_note_url
from baoyan.modules.zhihu.experience import routing_scope

from . import direct_wechat, mentor_answer, wechat_leads, workflow_diandian, workflow_synthesis_sources, workflow_fallback
from . import workflow_model as model
from .workflow_models import (Assessment, Assessments, Card, Composition, Goal, Interpretation,
    Question, Query, QueryPlan, TurnRequest, TurnView, Value)
from .workflow_store import WorkflowStore
from .public_terms import public_terms

FIELDS = set(Goal.model_fields)-{'goal_id'}
PUBLIC = ('official','wechat','xiaohongshu','zhihu')
_OPEN_FIELDS = {
    'department': ('学院', '院系', '学部'),
    'direction': ('方向', '研究方向', '专业'),
    'time_range': ('年份', '年度', '时间', '时间范围'),
}
_OPEN_TERMS = {key: {word for noun in nouns for word in ('不限' + noun, noun + '不限')}
               for key, nouns in _OPEN_FIELDS.items()}
_OPEN_KEYWORDS = set().union(*_OPEN_TERMS.values())


def _explicit_open_questions(goal, question, questions, turn):
    """Respect a stated open scope even when the interpreter asks to confirm it again."""
    if not goal['school'].get('value') or not goal['content'].get('value'):
        return questions
    parts = set(re.split(r'[\s，,。！？?!、；;]+', question))
    answered = set()
    for key, terms in _OPEN_TERMS.items():
        if not parts.intersection(terms) or goal[key]['status'] not in ('missing', 'unrestricted'):
            continue
        goal[key] = Value(status='unrestricted', source='turn:' + turn).model_dump()
        answered.add(f"goals.{goal['goal_id']}.{key}")
    return [q for q in questions if q.field not in answered or not q.can_skip or q.source_url]


def remember_wechat_challenges(data, query, response, *, question='', goal=None):
    from .api import verification_article_url
    from .topic import identity

    pending = data.setdefault('wechat_challenges', [])
    known = {identity('wechat', item['url']) for item in pending}
    sources = [source for block in response.blocks for source in block.sources
               if source.platform == 'wechat' and source.read_status == 'verification_required']
    if goal and not query.source_url:
        sources = wechat_leads.verification_sources(sources, question, goal)
    urls = [source.url for source in sources]
    # A direct original can raise before constructing a Source. A keyword
    # query without an article never authorizes a guessed verification link.
    if not urls and query.source_url:
        urls.append(query.source_url)
    for candidate in urls:
        url = verification_article_url(candidate)
        if url and len(pending) < 6 and identity('wechat', url) not in known:
            pending.append(dict(goal_id=query.goal_id, url=url, token=uuid4().hex))
            known.add(identity('wechat', url))


def xhs_note_id(url):
    try:
        parsed = urlsplit(url)
        if parsed.port not in (None, 443):
            return ''
    except ValueError:
        return ''
    note_id = parsed.path.rstrip('/').rsplit('/', 1)[-1]
    if re.fullmatch(r'[0-9a-fA-F]{24}', note_id) and canonical_note_url(note_id, url):
        return note_id
    return ''


def missing_requested_sources(question, platforms, approved):
    """Fill explicitly requested sources without repeating a sufficient source."""
    from .api import source_plan
    if (not re.search(r'搜|检索|查|结合|综合|参考|对照|对比|比较|分别找', question)
            or re.search(r'(?:仅|只)(?:根据|整理|用|看)(?:已有|原有|上轮|之前|前面|给定|现有|缓存)|已有|只整理|'
                         r'(?:(?<!分)别|禁止|避免|不要|不用|无需|不必|不再|不)(?:再|重新)?(?:联网|上网|搜|查|检索)', question)):
        return ()
    named = set(source_plan(question, defaults=())) & set(platforms)
    if len(named) < 2:
        return ()
    covered = {doc['platform'] for doc, _ in approved}
    return tuple(p for p in platforms if p in named and p not in covered)


def combine_keyword_queries(queries, verified_links, diandian):
    """Fit complementary model-proposed keywords in one call per goal and source."""
    result, indices = [], {}
    for query in queries:
        # Some planners put "不限学院" into the keyword list. Only strip complete
        # qualifier tokens, never part of a name, a URL or an otherwise empty query.
        if not query.source_url and query.query not in verified_links and '://' not in query.query:
            terms = query.query.split()
            kept = [t for t in terms if t not in _OPEN_KEYWORDS]
            if kept and len(kept) < len(terms):
                query = query.model_copy(update={'query': ' '.join(kept)})
        key = (query.goal_id, query.platform)
        if query.source_url or query.query in verified_links or (diandian and query.platform == 'xiaohongshu'):
            result.append(query)
        elif key not in indices:
            indices[key] = len(result)
            result.append(query)
        else:
            index = indices[key]
            previous = result[index]
            if previous.post_filters != query.post_filters:
                raise ValueError('Use one query per goal and platform with consistent post_filters')
            left, right = previous.query.split(), query.query.split()
            common = 0
            while common < min(len(left), len(right)) and left[common] == right[common]:
                common += 1
            combined = ' '.join(left + right[common:])
            result[index] = Query(**{**previous.model_dump(), 'query': combined})
    return result


def explicit_official_links(question):
    from baoyan.web_sources import official_url
    from .official import URL_PATTERN

    return list(dict.fromkeys(url for url in URL_PATTERN.findall(question) if official_url(url)))


def discovered_official_links(documents):
    """Collect article links without turning campus sign-in routes into reading tasks."""
    from baoyan.web_sources import official_url
    from .official import URL_PATTERN

    links = set()
    for doc in documents:
        for raw in URL_PATTERN.findall(doc['body']):
            url = raw.rstrip('）】：》」』”’')
            if not official_url(url):
                continue
            path = urlsplit(url).path
            if re.search(r'/(?:sign[-_]?in|log[-_]?in)(?:\.(?:aspx?|php|jsp|html?|do|action))?/?$', path, re.I):
                continue
            links.add(url)
    return links


def explicit_public_links(question, platforms):
    from baoyan.modules.message_sources.wechat_search import candidate_url
    from .official import URL_PATTERN

    links = {}
    if 'official' in platforms:
        links['official'] = explicit_official_links(question)
    if 'wechat' in platforms:
        links['wechat'] = list(dict.fromkeys(link for url in URL_PATTERN.findall(question) if (link := candidate_url(url))))
    return {platform: urls for platform, urls in links.items() if urls}


def direct_official_interpretation(question, turn):
    from baoyan.web_sources import official_url
    from .experience_sessions import experience_platforms
    from .official import URL_PATTERN

    urls = list(dict.fromkeys(URL_PATTERN.findall(question)))
    if len(urls) != 1 or not official_url(urls[0]) or experience_platforms(question) != ('official',):
        return None
    instruction = question.replace(urls[0], ' ').strip(' ，。！？；')
    if instruction and not re.search(r'阅读|查看|打开|读取|核对|概括|提取|读', instruction):
        return None
    return Interpretation(action='ready', scope_patch={
        'goals.g1.platforms': Value(value=['official'], status='explicit', source='turn:' + turn),
    })


def same_topic_followup(question):
    from .api import explicit_source_restriction

    return bool(re.search(r'^(?:请)?(?:继续|接着)(?:刚才|上一轮|同一主题)', question)
                and explicit_source_restriction(question)
                and not re.search(r'换[到成]|改[查为成]|另外|别的学校', question))


def _asks_for_official_evidence(question):
    return re.fullmatch(
        r'(?:请问)?(?:其中|上面|这些)?哪些(?:材料|内容|要求|说法)?(?:有官网(?:原文)?依据|是官网(?:明确)?要求的)[?？。]?',
        re.sub(r'\s+', '', question))


def restrict_to_displayed_people(question):
    """A request to filter the displayed people must not replace them with a new list."""
    return bool(re.search(r'(?:这些|这几位|上面(?:的)?|上述|刚才(?:的)?|前面(?:的)?)(?:老师|导师|教授|人)(?:里|中|当中)|'
                          r'(?:他们中|她们中)有?(?:哪些|哪位|谁|哪几位)|其中有?(?:哪位|谁|哪几位|哪些(?=老师|导师|教授|人|(?:还|也)?(?:做|研究|从事|招收|招生|带学生)|是(?:老师|导师|教授)))', question)
                and not re.search(r'另外|除此之外|以外|其他|再找|补充|扩大|不限于|新学校|还有谁|换成|改查', question))


def requests_fresh_search(question):
    """An explicit live rerun may reuse the task scope, but not an old answer."""
    for clause in re.split(r'[，。！？,!?；;\n]', question):
        text = re.sub(r'\s+', '', clause)
        if re.search(r'不(?:要|想|希望)?(?:再)?(?:使用|用|走|读)缓存|跳过缓存', text):
            return True
        if re.search(r'(?<!分)别(?=重|再|联网|刷)|不(?:要|用|必|需要|想|再|能|希望|重)|无需|避免|禁止|取消|仅根据|只根据', text):
            continue
        if re.search(r'重新(?:联网|上网)?(?:检索|搜|查|找)|(?<!查)(?:重搜|重查)|'
                     r'再(?:帮我)?(?:搜索|检索|搜|查|找)(?:一遍|一次|一下)|刷新搜索结果', text):
            return True
    return False


def narrow_mentor_scope(scope, question, turn):
    """Keep a short, explicit research intersection for a subsequent 'find more'."""
    from .official import joint_direction
    from .workflow_fallback import term

    if len(scope['goals']) != 1:
        return
    goal = scope['goals'][0]
    pair = joint_direction(question)
    if not pair or not re.match(r'^\s*(?:请问|那|还)?\s*(?:有没有|有无|有没|有)\s*(?:做)?\s*'
                                + re.escape(pair[0]) + r'\s*(?:[+＋]|加)', question):
        return
    if (re.search(r'不要|不是|不看|排除|其他|或|改成|对比|比较|还是|除外|(?:[+＋].*){2}', question)
            or term(goal, 'exclusions') or not re.search('导师|老师|教授|师资|教师', term(goal, 'content'))
            or term(goal, 'direction').casefold() not in ('', 'ai', 'ai for science', 'ai4s', '人工智能',
                                                          '科学智能', pair[0].casefold())):
        return
    goal['direction'] = Value(value=' + '.join(pair), status='explicit', source='turn:'+turn).model_dump()


def retain_application_topic(scope, previous, question):
    """In a same-goal eligibility follow-up, keep the event that '报名' refers to."""
    if len(previous) != 1 or len(scope['goals']) != 1:
        return
    goal = scope['goals'][0]
    prior = previous.get(goal['goal_id'])
    term = workflow_fallback.term
    if not prior or any(term(goal, key) != term(prior, key) for key in ('school', 'department', 'stage')):
        return
    eligibility = r'(?:报名|申请)(?:条件|要求|对象|人群|资格)'
    subject = r'(?:哪[类些种](?:同学|学生|人|考生)|谁)(?:有资格|可以|能|可)?(?:报名|申请)'
    if (not re.fullmatch(r'(?:请问|那)?(?:' + subject + '|' + eligibility + r'(?:是什么|有哪些|呢)?)[？?，,。 ]*'
                         r'(?:(?:请)?(?:给出|提供|附上)?(?:官网|官方)?原文[。！!]?)?', question.strip())
            or not re.fullmatch(r'(?:推免|保研)?' + eligibility, term(goal, 'content'))
            or not term(prior, 'content')
            or goal['content']['status'] != 'explicit'
            or not model.receiving_interview('', prior)):
        return
    # Keep provenance. The current question still specifies the requested detail.
    goal['content'] = prior['content'].copy()


def _replacement_school(question):
    """Only a single, fully named university. Leave comparisons and other edits to the model."""
    from .official import SCHOOL_DOMAINS

    match = re.fullmatch(
        r'(?:(?:换成|换到|改看|改成|那)(?P<changed>[\u3400-\u9fff]{2,15}大学)(?:呢)?|'
        r'(?P<bare>[\u3400-\u9fff]{2,15}大学)呢)[?？。，,]?(?:只[看查]官网[。]?)?',
        re.sub(r'\s+', '', question))
    if not match:
        return ''
    school = match['changed'] or match['bare']
    if match['bare'] and school not in SCHOOL_DOMAINS:
        return ''
    if re.search(r'大学|学院|学校|对比|比较|[和与或及换查搜看问我你这那]|其他|哪个|别的|另一|除了|'
                 r'还是|不要|排除|不含|不想|只要|改成|改为|比如|刚才', school[:-2]):
        return ''
    return school


def displayed_registration_question(question):
    match = re.fullmatch(r'(?:请)?只(?:看|根据|依据|参考)(?:前面|刚才|上一轮|上面|刚刚)的?(?:官网|官方)?'
                         r'(?:通知|细则|原文|公告)[，,。]?(.*)', re.sub(r'\s+', '', question))
    return bool(match and workflow_fallback.application_topic(match[1]) == '报名截止时间')


def displayed_receiving_policy(previous, shown, first, goal):
    """Keep the side of a displayed admission answer when the first question was neutral."""
    if re.search('对比|比较|校内|遴选|推荐名额|推荐工作|推免细则|加分', first):
        return False
    blocks = [b for b in previous.get('answer_blocks', []) if b.get('goal_id') == goal['goal_id']]
    cited = {(c['doc_id'], c['url']) for b in blocks for c in b.get('citations', [])}
    if len(cited) != 1 or not any('接收推免' in b['text'] for b in blocks):
        return False
    doc_id, url = next(iter(cited))
    if doc_id not in shown:
        return False
    school = workflow_fallback.term(goal, 'school')
    for card in previous.get('cards', []):
        if (card['doc_id'] != doc_id or card['url'] != url or card['platform'] != 'official'
                or card['goal_id'] != goal['goal_id'] or school not in card['title']
                or not re.search('研究生招生(?:章程|简章)|接收推免', card['title'])):
            continue
        match = re.search('接收推免生?', re.sub(r'\s+', '', card.get('read_text') or ''))
        if match and model.receiving_interview(first + ' ' + match[0], goal):
            return True
    return False


def application_followup(scope, question, turn):
    """Change just the topic or just the school in a displayed admissions search."""
    term = workflow_fallback.term
    topic = '报名截止时间' if displayed_registration_question(question) else workflow_fallback.application_topic(question)
    if not topic and re.fullmatch(r'(?:那)?(?:最迟哪天提交|最晚什么时候交|材料什么时候截止|材料最晚哪天交|'
                                  r'(?:材料)?(?:什么时候|何时)(?:提交|交)|'
                                  r'(?:提交材料|材料提交)(?:最晚|最迟)(?:是)?(?:什么时候|哪天|何时))(?:呢)?[？?。]?',
                                  re.sub(r'\s+', '', question)):
        topic = '材料提交截止时间'
    replacement = '' if topic else _replacement_school(question)
    if not (topic or replacement) or len(scope['goals']) != 1:
        return None
    goal = scope['goals'][0]
    if (term(goal, 'platforms') != 'official' or not term(goal, 'school')
            or term(goal, 'focus') or term(goal, 'exclusions')
            or term(goal, 'stage') not in ('', '推免', '推免（保研）', '推荐免试')):
        return None
    content = workflow_fallback.policy_subject(goal)
    year = workflow_fallback.policy_period(goal)
    patch = {}
    if direction := term(goal, 'direction'):
        # Only a standalone policy term can be moved out of the direction
        # field. Leave actual research areas and explicit limits intact.
        if (not topic or content or goal['direction'].get('status') != 'explicit'
                or goal.get('content', {}).get('status', 'missing') != 'missing'
                or not re.fullmatch(r'接收(?:推免生?|推荐免试研究生)的?(?:(?:申请|报名)?条件|申请资格|报名材料)', direction)):
            return None
        content = direction
        patch[f"goals.{goal['goal_id']}.direction"] = Value(source='turn:' + turn)
    if topic:
        # A single explicit intake can be embedded in the prior subject instead
        # of its time field. Preserve it when replacing that subject, without
        # treating a skipped or conflicting date as missing.
        content = content.removeprefix(term(goal, 'school'))
        embedded = re.match(r'^(20\d{2}年)(?=接收|推免|推荐免试)', content)
        if embedded and not year:
            if (goal.get('time_range', {}).get('status', 'missing') != 'missing'
                    or goal['content'].get('status') != 'explicit'):
                return None
            year = embedded[1]
            patch[f"goals.{goal['goal_id']}.time_range"] = Value(
                value=year, status='explicit', source='turn:' + turn)
    if re.fullmatch(r'20\d{2}年?', year):
        content = re.sub(r'^' + year[:4] + r'年?', '', content)
    if topic:
        content = re.sub(r'^(接收(?:推免生?|推荐免试研究生))(?:需要具备的|需要满足的|的)?条件(?=$|[，,及和、])',
                         r'\1申请条件', content)
        content = re.sub(r'^(接收(?:推免生?|推荐免试研究生)的?)申请条件[，,及和、]((?:报名|申请)材料)$',
                         r'\1\2', content)
    if topic == '材料提交截止时间':
        if not re.fullmatch(r'(?:接收)?(?:推免生?|推荐免试研究生)?的?(?:报名|申请)(?:需要提交的|所需)?材料(?:清单)?', content):
            return None
        if not re.search('推免|推荐免试', term(goal, 'stage') + content):
            return None
    elif (not re.search('推免|推荐免试', term(goal, 'stage') + content)
            or not re.fullmatch(r'(?:(?:接收)?(?:推免生?|推荐免试研究生)?(?:的)?'
                                r'(?:申请条件|申请资格|报名条件|申请材料|报名材料|报名截止时间|申请截止时间)[及和与、；;]?)+', content)):
        return None
    if replacement:
        if (term(goal, 'department') or replacement == term(goal, 'school')
                or (year and not re.fullmatch(r'20\d{2}年?', year))
                or len(re.findall(r'条件|资格|材料|截止时间', content)) != 1):
            return None
        return Interpretation(action='ready', scope_patch={
            f"goals.{goal['goal_id']}.school": Value(value=replacement, status='explicit', source='turn:' + turn)})
    patch[f"goals.{goal['goal_id']}.content"] = Value(value='推免' + topic, status='explicit', source='turn:' + turn)
    return Interpretation(action='ready', scope_patch=patch)


def previous_application_answer(previous, shown, goal, data, *, authority_only=False):
    """Carry one unambiguous, cited original forward. Other cases still go to assessment."""
    from .admission_documents import safe_publication_text
    from .admission_evidence import (checklist_timing, masters_materials, registration_authority, registration_clause,
                                     submission_clause, submission_stage)
    school = workflow_fallback.term(goal, 'school')
    prior = previous.get('scope', {}).get('goals', [])
    if len(prior) != 1 or prior[0]['goal_id'] != goal['goal_id'] or any(
        workflow_fallback.term(prior[0], key) != workflow_fallback.term(goal, key)
        for key in ('school', 'department', 'stage', 'time_range', 'platforms')
    ):
        return False
    cited = {(c['doc_id'], c['url']) for block in previous.get('answer_blocks', [])
             if block['goal_id'] == goal['goal_id'] for c in block['citations'] if c['doc_id'] in shown}
    cards = {card['doc_id']: card for card in previous.get('cards', [])}
    selected = []
    timing_by_source = {}
    for doc in previous.get('documents', []):
        card = cards.get(doc['doc_id'])
        if (not card or (doc['doc_id'], doc['url']) not in cited or doc.get('school_reference')
                or doc['goal_id'] != goal['goal_id'] or doc['platform'] != 'official'
                or any(doc.get(k) != card.get(k) for k in ('url', 'title', 'platform', 'goal_id'))
                or card.get('read_text') != doc['body'] or doc.get('text_truncated') or card.get('text_truncated')
                or doc.get('retrieval_method') not in ('browser', 'official_reader')):
            continue
        heading = re.sub(r'\s+', '', doc['title'] + doc['body'][:900])
        period = notice_period(goal)
        intakes = set(re.findall(r'(20\d{2})[年级](?:接收|招收|推免|推荐免试)', re.sub(r'\s+', '', doc['title'])))
        if (school not in heading or not re.search('推免|推荐免试|免试攻读', heading)
                or (period and (not re.fullmatch(r'20\d{2}', period) or period not in heading))
                or (period and intakes and intakes != {period})
                or re.search('夏令营|撤销|作废|勘误|更正|延期|补录', heading)):
            continue
        instructions = ()
        if (not authority_only and data.get('application_topic') == '材料提交截止时间'
                and not workflow_fallback.term(goal, 'department')
                and period and intakes == {period} and school and doc['title'].removeprefix('关于').startswith(school)
                and not re.search('名单|公示|结果|拟录取|更正|撤销|作废', doc['title'])
                and set(re.findall(r'20\d{2}', doc['title'])) == {period}
                and not any(x['url'] == doc['url'] and x['body'] != doc['body']
                            for x in data.get('documents', []))):
            from .official import institution_domain
            if steps := checklist_timing(doc['body'], school):
                timing_by_source[(doc['doc_id'], doc['url'])] = (institution_domain(doc['url']), steps)
                if (re.match(r'(?:关于)?' + re.escape(school) + r'(?:关于)?' + period + r'年(?:招收|接收)', doc['title'])
                        and not re.search('学院|学部|中心|研究所', doc['title'])):
                    instructions = steps
        # A charter may explain who reviews a future roster. Never reuse an actual roster.
        if '拟录取名单' in heading and not (
                (authority_only or instructions) and data.get('application_topic') == '材料提交截止时间'
                and '章程' in doc['title'] and not re.search('名单|公示|结果|拟录取', doc['title'])
                and safe_publication_text(doc['body'])):
            continue
        if instructions:
            section = instructions[0]
        elif authority_only and data.get('application_topic') == '材料提交截止时间':
            section = submission_stage(doc['body'])
            if not section or any(x['url'] == doc['url'] and (
                    x['title'] != doc['title'] or x.get('text_truncated') or not safe_publication_text(x['body'])
                    or submission_stage(x['body']) != section
            ) for x in data.get('documents', [])):
                continue
        elif authority_only:
            if (len(cited) != 1 or workflow_fallback.term(goal, 'department')
                    or any(x['url'] == doc['url'] and x['body'] != doc['body'] for x in data.get('documents', []))):
                continue
            section = registration_authority(doc['body'])
        elif data['application_topic'] == '报名材料':
            section = _application_section(doc['body']) or masters_materials(doc['body'])
        elif data['application_topic'] == '材料提交截止时间':
            section = submission_clause(doc['body']) if len(cited) == 1 else None
        else:
            section = registration_clause(doc['body'])
        if section and section in doc['body'] and safe_publication_text(section):
            selected.append((doc, section, instructions))
    if len(selected) != 1:
        return False
    doc, section, instructions = selected[0]
    # Departments may repeat a campus charter. Use the school-wide rule
    # only if every cited page gives the same steps on the same campus.
    if instructions and (timing_by_source.keys() != cited or len(set(timing_by_source.values())) != 1):
        return False
    # A PDF page counter cannot identify the source. Use its opening heading
    # only when the issuing school and admission track are both visible.
    if re.fullmatch(r'[-—–]\s*1\s*[-—–]', doc['title'].strip()):
        lines = [line.strip() for line in doc['body'][:300].splitlines() if line.strip()][:3]
        title = ''.join(lines)
        if (title.startswith(school) and len(title) <= 100 and re.search('推免|免试', title)
                and title.endswith(('方案', '细则', '办法', '通知', '章程')) and not re.search('[。；<>@]', title)):
            doc = dict(doc, title=title)
    # Preserve the publisher or program for scoped dates; PDFs often have
    # only a page number as their title. The source quote remains verbatim.
    label = next((line.strip() for line in (doc['title'], *doc['body'][:900].splitlines())
                  if line.strip().startswith(school) and 3 < len(line.strip()) <= 76
                  and re.search(r'学院|推免|免试', line) and not re.search(r'http|[<>@]', line)
                  and safe_publication_text(line)), '')
    if data['application_topic'] == '材料提交截止时间':
        title = doc['title'].strip()
        if (school not in title or not safe_publication_text(title) or len(title) > 110
                or re.search(r'http|[<>@]', title) or not re.search(r'推免|免试', title)):
            return False
        label = title
        if instructions:
            label = re.split(r'[|｜]|[-—]研究生院$', title, maxsplit=1)[0]
    if (len(cited) > 1 and not label) or not _show_application_quote(data, goal, doc, section, instructions=instructions):
        return False
    if label:
        data['answer_blocks'][0]['text'] = label + '\n' + data['answer_blocks'][0]['text']
    data['documents'] = [doc]
    data['platform_status']['official'] = 'reused'
    return True


def can_reuse_followup_scope(question):
    text = question.strip()
    if text == '再找一些':
        return True
    return bool(same_topic_followup(text)
                and re.search(r'核对|明确写|原文明确|原词|明确提到', text)
                and not re.search(r'https?://|大学|学院|学部|研究院|(?:19|20)\d{2}|换|改|不限|新增', text))


def confirmed_interview_followup(question, goal, history):
    """Recover a failed planner using only public terms from this task's confirmed scope."""
    previous = history[-1].get('scope', {}).get('goals', []) if history else []
    if len(previous) != 1 or goal['goal_id'] != previous[0]['goal_id']:
        return ''
    term = workflow_fallback.term
    selected = goal.get('platforms', {})
    if (selected.get('status') not in ('explicit', 'confirmed') or not selected.get('value')
            or term(goal, 'exclusions') or term(goal, 'direction') or term(goal, 'focus')
            or re.search(r'https?://|第.{1,3}篇|大学|学院|学部|研究院|(?<!\d)(?:19|20)\d{2}(?!\d)|换|改|不限|不要|排除|只看|仅看|比较|对比', question)
            or not re.search('复试|面试|考核', term(goal, 'content'))):
        return ''
    for key in ('school', 'department', 'stage', 'time_range'):
        if term(goal, key) != term(previous[0], key):
            return ''
    school, department = term(goal, 'school'), term(goal, 'department')
    prior_question = history[-1].get('raw_question') or ''
    if (school not in prior_question or department not in prior_question
            or any(goal.get(field, {}).get('status') not in ('explicit', 'official_verified')
                   for field in ('school', 'department'))):
        return ''
    previous_platforms = previous[0].get('platforms', {}).get('value')
    if not isinstance(previous_platforms, list) or not set(selected['value']) <= set(previous_platforms):
        return ''
    if not (re.fullmatch(r'[㐀-鿿·]{2,32}(?:大学|学院|研究所)', school)
            and re.fullmatch(r'[㐀-鿿·]{1,32}(?:学院|学部|系)', department)):
        return ''
    stage = term(goal, 'stage')
    if (not re.search('推免|保研|推荐免试', prior_question) or not re.search('推免|保研|推荐免试', stage)
            or re.search('考研|统考|博士|夏令营', stage + question)):
        return ''
    focus = list(dict.fromkeys(re.findall('英语|英文|外语|口语|科研项目|科研经历|项目经历|项目|笔试|面试|复试|考核|追问|自我介绍', question)))
    if not focus:
        return ''
    year = term(goal, 'time_range')
    if year and not re.fullmatch(r'近[一二两三四五六七八九十0-9]{1,2}年|20[0-9]{2}[年届]?', year):
        return ''
    keyword = ' '.join(filter(None, (school, department, year, '推免', '复试', *[f for f in focus if f != '复试'])))
    return keyword if len(keyword) <= 90 else ''


def recover_first_official_scope(question, turn):
    """Recover an explicit public scope without forwarding the raw question as a query."""
    from baoyan.web_sources import official_url
    from .api import question_without_platform_terms, source_plan
    from .experience_sessions import experience_platforms
    from .official import query_scope, URL_PATTERN
    from .workflow_fallback import official_topic_terms

    if 'official' not in experience_platforms(question):
        return None
    links = list(dict.fromkeys(url for url in URL_PATTERN.findall(question) if official_url(url)))
    school, department, _, remainder = query_scope(question_without_platform_terms(question))
    topics = official_topic_terms(question)
    if school and department and not topics and re.search(r'研究方向|研发方向|教师主页|个人主页|研究领域', remainder):
        topics = ['导师', '研究方向']
    if not links and not (school and topics):
        return None
    direction_match = re.search(
        r'(?:从事|做)\s*([㐀-鿿A-Za-z0-9 +/·-]{2,32}?)\s*的(?:导师|老师|教授)', question)
    direction = direction_match[1].strip() if direction_match else ''
    if not direction and school and department:
        subject = re.fullmatch(r'\s*(.{2,36}?)\s*(?:相关(?:的)?|方向(?:的)?)(?:导师|老师|教授)(?:推荐)?[？?。]?\s*', remainder)
        if subject:
            direction = subject[1].strip()
    bounded_query = ' '.join(part for part in (school, department, direction, *topics) if part)[:90]
    explicitly_selected = source_plan(question, defaults=())
    platforms = list(explicitly_selected) if school and topics and len(explicitly_selected) > 1 else ['official']
    values = {'school': school, 'department': department, 'direction': direction,
              'content': ' '.join(topics), 'platforms': platforms}
    interpretation = Interpretation(action='ready', scope_patch={
        f'goals.g1.{key}': Value(value=value, status='explicit', source='turn:' + turn)
        for key, value in values.items() if value
    })
    return interpretation, bounded_query


def direct_department_search(goal, question):
    school, department = goal['school'], goal['department']
    if any(field['status'] != 'explicit' or not isinstance(field['value'], str) or not field['value']
           for field in (school, department)):
        return False
    if not re.search(r'(?:^|[，,。！？!?；;])\s*(?:请)?直接搜索[。！!\s]*$', question):
        return False
    from .official import DEPARTMENT, INSTITUTION, URL_PATTERN
    if URL_PATTERN.search(question) or re.search(r'排除|不要|不看|除了|其他院|跨院|或者|不是|对比|比较', question):
        return False
    parts = re.split(re.escape(school['value']) + r'\s*的?\s*' + re.escape(department['value']), question)
    return len(parts) == 2 and not any(INSTITUTION.search(p) or DEPARTMENT.search(p) for p in parts)


def preserve_named_department(goal, question, turn):
    """Skipping a clarification keeps the one department literally named by the user."""
    from .official import DEPARTMENT, INSTITUTION, LEADING, URL_PATTERN
    if (goal['department']['status'] not in ('missing', 'skipped', 'explicit')
            or goal['school']['status'] not in ('explicit', 'confirmed', 'official_verified')
            or URL_PATTERN.search(question)
            or re.search(r'排除|不要|不看|不限定?|全校|校级|除了|除去|其他院|其它院|跨院|或是|并非|不是|对比|比较', question)):
        return
    raw = recover_first_official_scope(question, turn)
    if not raw:
        return
    fields = raw[0].scope_patch
    school, unit = fields.get('goals.g1.school'), fields.get('goals.g1.department')
    if not school or not unit or school.value != goal['school']['value']:
        return
    plain = LEADING.sub('', question.strip())
    match = re.match(re.escape(school.value) + r'\s*(?:的\s*)?' + re.escape(unit.value), plain)
    if (not match or re.search(r'以及|不要|除了|各个|所有|排除|大学|院系', unit.value)
            or INSTITUTION.search(plain[match.end():]) or DEPARTMENT.search(plain[match.end():])):
        return
    if goal['department'].get('value'):
        return goal['department']['status'] == 'explicit' and goal['department']['value'] == unit.value
    goal['department'] = unit.model_dump()
    direction = fields.get('goals.g1.direction')
    if direction and goal['direction']['status'] in ('missing', 'skipped') and not goal['direction'].get('value'):
        goal['direction'] = direction.model_dump()
    return True


def clarification_field(field):
    # The interpreter sometimes attaches a vocabulary clarification to the active goal.
    # Vocabulary answers use term.*; they are not Goal attributes.
    match = re.fullmatch(r'goals\.g[0-9]+\.(term\..{1,80})', field)
    return match[1] if match else field


def field_path(field):
    match = re.fullmatch(r'goals\.(g[0-9]+)\.([a-z_]+)',field)
    if not match or match[2] not in FIELDS:
        raise HTTPException(502,detail={'code':'SEARCH_SCOPE_PATCH_INVALID'})
    return match[1],match[2]


def platform_selection(value):
    from .api import source_plan
    if not isinstance(value, str):
        return value
    text = value.strip()
    if text in ('全部', '都可以', '全部渠道', '全部平台', '不限', '不限平台', '不限渠道'):
        return list(PUBLIC)
    for key, label in zip(PUBLIC, ('官网', '微信公众号', '小红书', '知乎')):
        text = re.sub(r'\b' + key + r'\b', label, text, flags=re.I)
    return list(source_plan(text, defaults=())) or value


def apply_patch(scope, patch, turn, confirmations, official):
    goals = {g['goal_id']:Goal.model_validate(g) for g in scope.get('goals',[])}
    for path, value in sorted(patch.items(),key=lambda item:not item[0].endswith('.school')):
        goal_id, key = field_path(path)
        if value.source not in {f'turn:{turn}',*(f'confirmation:{c["id"]}' for c in confirmations)}:
            if value.status != 'official_verified' or path not in official:
                raise HTTPException(502,detail={'code':'SEARCH_PATCH_SOURCE_INVALID'})
        if value.status == 'official_verified' and path not in official:
            raise HTTPException(502,detail={'code':'SEARCH_OFFICIAL_EVIDENCE_REQUIRED'})
        if key=='platforms':
            value = value.model_copy(update={'value': platform_selection(value.value)})
        if value.status=='confirmed' and not any(c['field']==path and not c['skipped']
                and (platform_selection(c['value']) if key=='platforms' else c['value']) == value.value
                and value.source=='confirmation:'+c['id'] for c in confirmations):
            raise HTTPException(502,detail={'code':'SEARCH_CONFIRMATION_EVIDENCE_REQUIRED'})
        if value.status=='official_verified' and (key not in ('school','department') or value.value!=official[path].get(key)):
            raise HTTPException(502,detail={'code':'SEARCH_OFFICIAL_VALUE_MISMATCH'})
        if (key in _OPEN_TERMS and value.status in ('explicit', 'confirmed', 'unrestricted')
                and isinstance(value.value, str) and value.value.strip() in _OPEN_TERMS[key]):
            value = Value(status='unrestricted', source=value.source)
        goal = goals.setdefault(goal_id,Goal(goal_id=goal_id))
        if key=='school' and goal.school.value != value.value and goal.department.value:
            goal.department = Value(value=goal.department.value,status='needs_recheck',source=f'turn:{turn}')
        if key=='department' and value.status not in ('missing','skipped','unrestricted') and goal.department.status=='needs_recheck' and value.status not in ('official_verified','confirmed'):
            value = Value(value=value.value,status='needs_recheck',source=value.source)
        setattr(goal,key,value)
    if not goals:
        goals['g1'] = Goal(goal_id='g1')
    return {'goals':[goal.model_dump() for goal in goals.values()]}


def time_bounds(value, today=None):
    text = str(value or '')
    today = today or datetime.now(timezone(timedelta(hours=8))).date()
    if '级' in text or not text or '不限' in text:
        return None
    if match:=re.fullmatch(r'近(两|2|五|5)年',text):
        year=today.year-(2 if match[1] in ('两','2') else 5)
        return (date(year,today.month,min(today.day,monthrange(year,today.month)[1])),today)
    iso = re.findall(r'20\d{2}-\d{2}-\d{2}',text)
    if iso:
        return date.fromisoformat(iso[0]),date.fromisoformat(iso[-1])
    years = re.findall(r'(?<!\d)20\d{2}(?!\d)',text)
    if years:
        return date(int(years[0]),1,1),date(int(years[-1]),12,31)
    return None


def _notice_question_excerpt(doc, question):
    if (doc.get('platform') != 'official' or doc.get('text_truncated')
            or doc.get('retrieval_method') not in ('browser', 'official_reader')
            or '通知' not in doc.get('title', '')
            or not re.fullmatch(r'(?:该|这份|本)通知正文(?:有(?:没有)?|是否)(?:列出|公布|给出)[\u4e00-\u9fff]{0,24}(?:面试题|面试问题)吗?[？?]?', question.strip())):
        return ''
    body = doc.get('body', '')
    if len(body) > 1000 or re.search(r'试题|真题|题目|提问|问答|考题|举例|例如|[？?]', body):
        return ''
    part = re.search(r'具体安排(?:详见|见)[^。\n]{1,90}复试方案(?=[（(。])', body)
    if not part or '复试资格审核' not in body:
        return ''
    return part[0]


def _other_intake_directory(doc, goal, question):
    """An annual selector lists historical years even when showing a newer intake."""
    if doc['platform'] != 'official':
        return False
    heading = re.search(
        r'(?m)^\s*(20\d{2})年[^\n]{0,40}(?:推免|推荐免试)[^\n]{0,32}复试方案\s*年度[：:]\s*(20\d{2})(?!\d)',
        doc.get('body', '')[:500])
    if not heading:
        return False
    period = goal.get('time_range') or {}
    if period.get('status') in ('unrestricted', 'skipped') or re.search('不限年份|历年|对比|比较', question):
        return False
    years = set(re.findall(r'(?<!\d)(20\d{2})(?!\d)', str(period.get('value') or '')))
    if not years:
        years = set(re.findall(r'(?<!\d)(20\d{2})年', question))
    return len(years) == 1 and heading[1] not in years


def _application_section(text):
    """Keep a short numbered list and its submission instructions in one original passage."""
    sections = list(re.finditer(r'(?m)^[ \t　]*[一二三四五六七八九十]+、[ \t　]*申请材料(?:清单)?[：:]?[ \t　]*\r?$', text))
    if len(sections) != 1:
        return
    start = sections[0].start()
    if sections[0][0].strip() in text[:start]:
        return
    following = re.search(r'(?m)^[ \t　]*[一二三四五六七八九十]+、\S', text[sections[0].end():])
    if not following:
        return
    passage = text[start:sections[0].end() + following.start()].strip()
    if len(passage) > 720:
        return
    lines = [line.strip() for line in passage.splitlines() if line.strip()][1:]
    if lines and re.search('电子版|纸质版|提交|准备|上传|合并为|整理成', lines[0]) and not re.match(r'\d', lines[0]):
        count = re.search(r'(?:共|(?<!\d)1\s*[-—至~～]\s*)(\d{1,3})\s*项', lines[0])
        if count and int(count[1]) != len(lines) - 1:
            return
        lines = lines[1:]
    if len(lines) >= 2 and all(re.match(rf'^{n}[.．、](?!\d)\s*\S', line)
                               for n, line in enumerate(lines, 1)):
        return passage


def _restore_application_section(data, goal, question):
    """Recover one complete, year-specific departmental checklist already read this turn."""
    from .official import SCHOOL_DOMAINS, institution_domain
    from .workflow_fallback import term

    school, department = term(goal, 'school'), term(goal, 'department')
    years = set(re.findall(r'(?<!\d)(20\d{2})年', question))
    if (not school or school not in question or not department or department not in question
            or len(years) != 1 or not model.receiving_interview(question, goal)
            or not re.search('哪些材料|材料清单|准备.{0,5}材料', question)
            or term(goal, 'exclusions') or re.search('夏令营|直博|仅|不要|排除|比较|对比|https?://', question)):
        return False
    year = years.pop()
    if term(goal, 'time_range') not in ('', year, year + '年'):
        return False
    matches = []
    for doc in data.get('documents', []):
        if (doc['platform'] != 'official' or doc['goal_id'] != goal['goal_id'] or doc.get('text_truncated')
                or doc.get('retrieval_method') not in ('browser', 'official_reader')
                or institution_domain(doc['url']) != SCHOOL_DOMAINS.get(school)
                or not re.fullmatch(r'(?:【推免招生】)?(?:' + re.escape(school) + ')?' + re.escape(department)
                                    + year + r'年接收推荐免试研究生预推免办法', doc['title'])):
            continue
        if section := _application_section(doc['body']):
            matches.append((doc, section))
    if len(matches) != 1:
        return False
    doc, section = matches[0]
    return _show_application_quote(data, goal, doc, section)


def _show_application_quote(data, goal, doc, section, *, instructions=()):
    text = '\n'.join(line.strip() for line in section.splitlines() if line.strip())
    if instructions:
        if any(quote not in doc['body'] for quote in instructions):
            return False
        text = section.rstrip('：:').replace('以下材料', '通知所列材料') + '。' + ''.join(instructions[1:])
    # The clickable original stays on the card; avoid printing raw CMS paths.
    text = re.sub(r'\[点击下载(?:参考)?模板\]\(https?://[^)\s]+\)', '模板见原文', text)
    text = re.sub(r'\[([^\]\n]+)\]\(https?://[^)\s]+\)', r'\1', text)
    text = re.sub(r'（([^（）\n]{1,45})，网址[：:]\s*https?://[^)）\s，。]+[)）]', r'（\1）', text)
    if data.get('application_topic') == '材料提交截止时间':
        text = re.sub(r'系统[：:]?\s*[（(]https?://[a-zA-Z0-9./_-]+[）)]', '系统', text)
    text = re.sub(r'(\d{1,2}\s*日(?:上午|中午|下午|晚上|晚)?)\n(?=\d{1,2}[:：]\d{2})', r'\1 ', text)
    try:
        visible_text(text)
    except ValueError:
        return False
    did = doc['doc_id']
    evidence = [dict(evidence_id='application_section' if i == 0 else f'application_section_{i}', quote=quote)
                for i, quote in enumerate(instructions or (section,))]
    refs = [dict(doc_id=did, evidence_id=e['evidence_id'], url=doc['url'], label=doc['title']) for e in evidence]
    card = Card(doc_id=did, goal_id=goal['goal_id'], platform='official', title=doc['title'], url=doc['url'],
                summary=text, read_text=doc['body'], retrieval_method=doc['retrieval_method'], text_truncated=False)
    data.update(cards=[card.model_dump()], displayed_doc_ids=[did], exposed_doc_ids=[did], can_continue=True,
                answer_blocks=[dict(goal_id=goal['goal_id'], text=text, citations=refs)])
    data.setdefault('synthesis_materials', {})[did] = dict(
        doc_id=did, goal_id=goal['goal_id'], platform='official', url=doc['url'], title=doc['title'],
        evidence=evidence, contributions=[dict(text=text, evidence_ids=[e['evidence_id'] for e in evidence])])
    data.setdefault('platform_status', {})['official'] = 'partial'
    data.get('platform_reasons', {}).pop('official', None)
    return True


def _reuse_application_section(previous, goal, did, data):
    from .workflow_fallback import term

    cards = previous.get('cards', [])
    prior = previous.get('scope', {}).get('goals', [])
    question = previous.get('raw_question', '')
    if (len(cards) != 1 or len(prior) != 1 or cards[0]['doc_id'] != did
            or not re.search('哪些材料|材料清单|申请材料|准备.{0,5}材料', question)
            or not model.receiving_interview(question, goal)
            or any(term(prior[0], key) != term(goal, key) for key in
                   ('school', 'department', 'stage', 'content', 'time_range', 'exclusions'))):
        return False
    card = cards[0]
    doc = next((d for d in previous.get('documents', []) if d['doc_id'] == did), None)
    if (not doc or doc['goal_id'] != goal['goal_id'] or doc['platform'] != 'official'
            or doc.get('retrieval_method') not in ('browser', 'official_reader')
            or doc.get('text_truncated') or card.get('read_text') != doc['body']
            or card['url'] != doc['url'] or card['title'] != doc['title']
            or model.unrelated_nomination_notice(doc['title'], doc['body'], question, goal)):
        return False
    section = _application_section(doc['body'])
    if not section or not any(c['doc_id'] == did and c['url'] == doc['url']
                              for b in previous.get('answer_blocks', []) if b['goal_id'] == doc['goal_id']
                              for c in b['citations']):
        return False
    text = '\n'.join(line.strip() for line in section.splitlines() if line.strip())
    try:
        visible_text(text)
    except ValueError:
        return False
    ref = dict(doc_id=did, evidence_id='application_section', url=doc['url'], label=doc['title'])
    answer = dict(goal_id=doc['goal_id'], text=text, citations=[ref])
    data.update(cards=[dict(card, summary=text)], documents=[doc], answer_blocks=[answer],
                displayed_doc_ids=[did], exposed_doc_ids=[did], can_continue=True,
                platform_status={'official': 'reused'})
    return True


def _preserve_application_followup(question, previous, approved, blocks):
    """Only replace a summary when it already cites the full verified checklist."""
    confirm = ('材料' in previous.get('raw_question', '') and
               re.fullmatch(r'(?:其中|这些)(?:材料)?哪些(?:材料)?是官网(?:明确)?要求的[?？]?', question.strip()))
    if not blocks or not (confirm or workflow_fallback.asks_for_materials(question)):
        return
    if len(approved) != 1:
        # Browser and direct reads may cite the same list with different line endings.
        cited = {ref['doc_id'] for b in blocks for ref in b['citations']}
        sources = [(d, a) for d, a in approved if d['doc_id'] in cited]
        if (confirm or len(sources) != len(cited) or not sources
                or any(d['platform'] != 'official' or d.get('text_truncated') for d, _ in sources)
                or len({(d['url'], d.get('goal_id')) for d, _ in sources}) != 1):
            return
        lists = {_application_section(d['body']) or '' for d, _ in sources}
        if '' in lists or len({' '.join(section.split()) for section in lists}) != 1:
            return
        for source in sources:
            _preserve_application_followup(question, previous, [source], blocks)
        return
    doc, assessment = approved[0]
    if (doc['platform'] != 'official' or doc.get('text_truncated')
            or not any(card.get('url') == doc['url'] and card.get('platform') == 'official'
                       for card in previous.get('cards', []))):
        return
    section = _application_section(doc.get('body', ''))
    if not section:
        return
    ids = {e.evidence_id for e in assessment.evidence if e.quote == section}
    for block in blocks:
        for ref in block['citations']:
            if ref['doc_id'] == doc['doc_id'] and ref['evidence_id'] in ids:
                text = '\n'.join(line.strip() for line in section.splitlines() if line.strip())
                visible_text(text)
                blocks[:] = [dict(goal_id=block['goal_id'], text=text, citations=[ref])]
                return


def paragraphs(text):
    parts = []
    checklist = 0
    from .admission_evidence import assessment_checklist
    section = _application_section(text) or assessment_checklist(text)
    section_lines = [line.strip() for line in section.splitlines() if line.strip()] if section else []
    # A dated delivery rule in a list of complete clauses needs its own
    # citation. Keep short lists and shared introductory conditions intact.
    if section_lines and all(re.fullmatch(r'\d+[.．、].*。', line) for line in section_lines[1:]):
        from .admission_evidence import delivery_date
        if any(delivery_date(line) for line in section_lines[1:]):
            section_lines = []
    skip = 0
    for i, raw in enumerate(re.split(r'\n\s*\n|\n', text)):
        line = raw.strip()
        if not line:
            continue
        if skip:
            skip -= 1
            continue
        if section_lines and line == section_lines[0]:
            parts.append({'paragraph_id': f'p{i+1}', 'text': section})
            skip = len(section_lines) - 1
            checklist = 0
            continue
        # A numbered attachment is normally one short source passage. Spending
        # one of the twelve evidence slots on every item drops other deadlines.
        # Keep literal newlines and original paragraph IDs for source lookup.
        if checklist and re.match(rf'^{checklist}[.．、](?!\d)', line):
            checklist += 1
            joined = parts[-1]['text'] + '\n' + line
            if len(joined) <= 720 and joined in text:
                parts[-1]['text'] = joined
                continue
        else:
            checklist = 1 if line.endswith('申请材料清单') else 0
        parts.append({'paragraph_id': f'p{i+1}', 'text': line})
    return parts


def reading_view(doc, selected=None, requested=()):
    """Use temporary window IDs; never renumber persisted source paragraph IDs."""
    parts=[]
    for paragraph in doc['paragraphs']:
        text=paragraph['text'];original=paragraph['paragraph_id']
        for start in range(0,len(text),800):
            identifier=original if len(text)<=800 else f'{original}~{start}'
            parts.append({'paragraph_id':identifier,'source_paragraph_id':original,'text':text[start:start+800]})
    selected=list(selected or [])
    selected_ids={part['paragraph_id'] for part in selected}
    remaining=[part for part in parts if part['paragraph_id'] not in selected_ids]
    priority=set(requested)
    candidates=sorted(remaining,key=lambda part:part['paragraph_id'] not in priority) if priority else remaining
    # A directory table can put hundreds of short cells in 8,000 characters.
    # Include the cost of identifiers in the window and reserve room for a
    # subsequent requested segment. Keep the source snapshot and IDs intact.
    wire_limit = 27000 if selected else 21500
    encoded = len(json.dumps(selected, ensure_ascii=False))
    dense = len(parts) > 180 and len(json.dumps(parts, ensure_ascii=False)) > wire_limit
    if dense and doc.get('platform') == 'official':
        relevant = re.compile('报名|条件|申请|资格|材料|提交|截止|时间|推免|免试|复试|面试')
        first_ids = {part['paragraph_id'] for part in parts[:6]}
        def rank(part):
            if part['paragraph_id'] in priority:
                return 0
            if part['paragraph_id'] in first_ids or relevant.search(part['text']):
                return 1
            return 2 if len(part['text']) >= 26 else 3
        candidates.sort(key=rank)
    used=sum(len(part['text']) for part in selected);added=0
    for part in candidates:
        cost=len(part['text'])
        wire_cost=len(json.dumps(part,ensure_ascii=False))+2
        if encoded+wire_cost>wire_limit:break
        if used+cost>20000 or added+cost>8000:break
        encoded+=wire_cost
        selected.append(part);selected_ids.add(part['paragraph_id']);used+=cost;added+=cost
    if dense:
        selected=[part for part in parts if part['paragraph_id'] in selected_ids]
    unread=[part for part in parts if part['paragraph_id'] not in selected_ids]
    return {**{key:value for key,value in doc.items() if key!='body'},'paragraphs':selected,
            'has_unread':bool(unread),
            'unread_segments':[{'paragraph_id':part['paragraph_id'],'heading':part['text'][:60]} for part in unread[:128]]}


def retain_leads(data):
    # Link-only results already passed platform URL checks. Never synthesize
    # claims from them when assessment fails.
    found = False
    for platform in ('zhihu', 'xiaohongshu', 'wechat'):
        if data.get(platform + '_candidates'):
            found = True
            data['can_continue'] = True
            if data.get('platform_status', {}).get(platform) == 'completed':
                data['platform_status'][platform] = 'partial'
    return found


def visible_text(text):
    if re.search(r'未读全|局部正文|读取覆盖|截断|scope_version|budget|每页\d|候选\d|后台筛选',text,re.I):
        raise ValueError('Internal implementation text in visible result')
    return text


def _wechat_department_matches(item, doc, goal, evidence):
    """Reject explicit same-school conflicts, not unrelated co-author credits."""
    if doc.get('platform') != 'wechat':
        return True
    values = []
    for field in ('school', 'department'):
        setting = goal.get(field, {})
        name = setting.get('value')
        if (setting.get('status') in ('missing', 'unrestricted', 'skipped')
                or not isinstance(name, str) or not name.strip()):
            return True
        values.append(re.sub(r'\s+', '', name))
    school, department = values
    department = department.removeprefix(school)
    if not department.endswith('学院') or len(department) < 4:
        return True
    affiliation = re.compile(re.escape(school) + r'[·｜|的]*([\u3400-\u9fff]{2,20}?学院)')
    standalone = re.compile(r'(?:^|[，。；：、（,;:(])' + re.escape(department))

    def matches(text, claim=''):
        text = re.sub(r'\s+', '', text)
        result = set()
        named = set()
        for m in affiliation.finditer(text):
            before = text[max(0, m.start() - 12):m.start()]
            if re.search(r'(?:转自|转载自|来源|供稿|原载于|转载来源)[：:]?$', before):
                continue
            result.add(m[1] == department)
            # Two authors can share one paragraph. Prefer the attribution
            # directly attached to the person the claim actually names.
            if claim:
                after = text[m.end():m.end() + 12]
                person = re.match(r'([\u3400-\u9fff·]{2,4}?)(?:副?教授|研究员|老师|讲师|团队)', after)
                if not person and re.match(r'(?:副?教授|研究员|老师|讲师)', after):
                    person = re.search(r'([\u3400-\u9fff·]{2,4})[，,：:]$', before)
                if person and person[1] in claim:
                    named.add(m[1] == department)
        if standalone.search(text):
            result.add(True)
        return named or result

    # A short research excerpt may name only the university. The author's
    # affiliation can appear in a separate bio later in the same document.
    scope = set().union(*(matches(p['text']) for p in doc['paragraphs']))
    if False not in scope:
        return True
    if True not in scope:
        return False
    # Mixed articles can still support one or more claims for the requested
    # department. Exclude a claim citing only another department's passage.
    kept = []
    for claim in item.contributions:
        cited = set().union(*(matches(evidence[eid], claim.text) for eid in claim.evidence_ids))
        if cited != {False} and matches(claim.text) != {False}:
            kept.append(claim)
    if not kept:
        return False
    if len(kept) != len(item.contributions):
        item.contributions = kept
        used = {eid for claim in kept for eid in claim.evidence_ids}
        item.evidence = [e for e in item.evidence if e.evidence_id in used]
        item.satisfies_goal = False
    return True


def resolve_relative_year(question, previous, prior_period=''):
    match = re.search(r'(?:^|[，,。！？!?；;])\s*(?:请)?(?:换成|改成|改查|换到)(上一年|下一年)(?=[，,。！？!?；;\s]|$)', question)
    if not match or re.search(r'20\d{2}|对比|比较|去年|今年|明年|前年|近几年', question):
        return question
    if len(re.findall(r'[上下]一年', question)) != 1:
        return question
    years = set(re.findall(r'(?<!\d)(20\d{2})年', previous))
    if (not years and re.fullmatch(r'20\d{2}年?', prior_period)
            and re.search(r'(?:换成|改成|改查|换到)[上下]一年', previous)
            and not re.search(r'20\d{2}|对比|比较|去年|今年|明年|前年', previous)):
        years.add(prior_period[:4])
    if len(years) != 1 or re.search(r'20\d{2}\s*[-至到]|年级|近[一二三四五两\d]年', previous):
        return question
    target = int(years.pop()) + (-1 if match[1] == '上一年' else 1)
    return question[:match.start(1)] + str(target) + '年' + question[match.end(1):]


def notice_period(goal):
    period = workflow_fallback.policy_period(goal)
    return re.sub(r'^(20\d{2})年$', r'\1', period)


def prior_official_reference(previous, goal, shown):
    cards = [card for card in previous.get('cards', []) if card['platform'] == 'official'
             and (not shown or card['doc_id'] in shown)]
    if len(cards) != 1 or cards[0]['goal_id'] != goal['goal_id']:
        return None
    doc = next((d for d in previous.get('documents', []) if d['doc_id'] == cards[0]['doc_id']
                and d['platform'] == 'official' and d['goal_id'] == goal['goal_id']
                and d['url'] == cards[0]['url']), None)
    if not doc or doc.get('school_reference'):
        return None
    prior = next((g for g in previous.get('scope', {}).get('goals', []) if g['goal_id'] == goal['goal_id']), {})
    for key in ('school', 'department'):
        before = workflow_fallback.term(prior, key)
        current = workflow_fallback.term(goal, key)
        if before != current:
            return None
    if notice_period(prior) != notice_period(goal):
        return None
    return doc


def _recover_material_question(previous, goal, request, data):
    """Only quote a previously cited notice confirmed unchanged in the current turn."""
    if not workflow_fallback.asks_for_materials(request.question):
        return False
    if not workflow_fallback.term(goal, 'school') or not re.fullmatch(r'20\d{2}', notice_period(goal)):
        return False
    doc = prior_official_reference(previous, goal, request.displayed_doc_ids)
    if (not doc or doc.get('text_truncated') or doc.get('retrieval_method') not in ('browser', 'official_reader')
            or not any(c['doc_id'] == doc['doc_id'] and c['url'] == doc['url']
                       for block in previous.get('answer_blocks', []) for c in block['citations'])
            or not any(all(d.get(k) == doc[k] for k in ('doc_id', 'goal_id', 'platform', 'url', 'body', 'title'))
                       and not d.get('text_truncated') for d in data['documents'])):
        return False
    body = doc['body']
    if notice_period(goal) not in doc['title'] + body or not re.search('推免|推荐免试', doc['title'] + body):
        return False
    section = _application_section(body)
    if not section:
        lines = [s.strip() for s in body.splitlines() if 10 <= len(s.strip()) <= 420
                 and re.match(r'(?:学生|申请人|考生)?(?:需|须)?提交的?材料(?:包含|包括|如下)|'
                              r'(?:符合条件的)?(?:申请人|考生)(?:须|需|应)?按(?:照)?(?:报考|招生)?'
                              r'(?:学院|院系|单位)要求(?:向(?:学院|院系|单位))?提交申请材料', s.strip())
                 and s.strip().endswith('。')]
        if len(lines) != 1:
            return False
        section = lines[0]
    return _show_application_quote(data, goal, doc, section)


def preserve_exam_requirements(question, doc, material, blocks):
    if (doc['platform'] != 'official' or not blocks or len(blocks) >= 16
            or not re.search(r'复试(?:考核)?(?:内容|形式|方式|考什么)', question)
            or re.search(r'不要|排除|不问|不看', question)):
        return
    lines = {line.strip() for line in doc['body'].splitlines()}
    seen = ''.join(b['text'] for b in blocks if b['goal_id'] == doc['goal_id'])
    seen = re.sub(r'复试(?:采用|采取|为)(线上|线下)形式', r'\1复试', seen)
    refs, phrases = [], []
    for evidence in material['evidence']:
        quote = evidence['quote'].strip()
        if quote not in lines or len(quote) > 130 or not quote.endswith(('。', '；')):
            continue
        if not any(term in quote and term not in seen for term in ('线上复试', '线下复试', '综合素质测试')):
            continue
        if not re.search(r'安排|均须|采用|采取', quote) or re.search(r'小时|逾期|截止', quote):
            continue
        phrases.append(re.sub(r'^[（(]\d+[）)]', '', quote).rstrip('；。') + '。')
        refs.append(dict(doc_id=doc['doc_id'], evidence_id=evidence['evidence_id'],
                         url=doc['url'], label=doc['title']))
        seen += quote
        if len(refs) == 2:
            break
    if refs:
        blocks.insert(0, dict(goal_id=doc['goal_id'], text=visible_text(''.join(phrases)), citations=refs))


def official_exam_scope(goal, question):
    content = goal.get('content', {}).get('value')
    if isinstance(content, list) and len(content) == 2 and all(isinstance(v, str) for v in content):
        content = '和'.join(content)
    if not isinstance(content, str):
        return None
    match = re.fullmatch(r'(.{0,45}复试(?:考核)?(?:内容|方式|形式))(?:和|及|与|、)(?:面试|复试)经验', content)
    if (not match or not re.search(r'复试(?:考核)?(?:内容|方式|形式)', question)
            or not re.search(r'(?:面试|复试)经验', question)
            or re.search('不要|不看|不问|排除|只要经验', question)):
        return None
    return {**goal, 'content': {**goal['content'], 'value': match[1]}}


def official_event_year(doc, item):
    from .workflow_models import Evidence
    if (doc.get('platform') != 'official' or item.decision != 'keep' or item.time_basis != 'event'
            or not item.evidence or len(item.evidence) >= 12 or not doc.get('paragraphs')):
        return item
    year = re.match(r'^(20\d{2})(?:年?$|年(?:推免|推荐免试|招收|接收))', item.time_value)
    if not year or any(year[1] in e.quote for e in item.evidence):
        return item
    intro = doc['paragraphs'][0]
    if (len(doc['paragraphs']) > 1
            and re.fullmatch(r'发布时间\s*[:：]\s*20\d{2}-\d{1,2}-\d{1,2}', intro['text'].strip())):
        intro = doc['paragraphs'][1]
    title = doc.get('title', '')
    if not intro['text'] or len(intro['text']) > 600:
        return item
    for text in (title, intro['text']):
        if (set(re.findall(r'(?<!\d)20\d{2}(?!\d)', text)) != {year[1]}
                or not re.search(year[1] + r'年(?:度)?(?:招收|接收|推荐免试|推免)', text)):
            return item
    used = {e.evidence_id for e in item.evidence}
    key = next(f'e{i}' for i in range(1, 13) if f'e{i}' not in used)
    anchor = Evidence(evidence_id=key, paragraph_id=intro['paragraph_id'], quote=intro['text'])
    return item.model_copy(update={'evidence': [*item.evidence, anchor]})


def exemption_terms(question, doc, item):
    from .workflow_models import Contribution, Evidence
    overview = re.search(r'复试(?:考核)?(?:内容|形式|方式|考什么)', question)
    exemption = re.search(r'无需参加复试|不用参加复试|免复试', question) and '综合素质测试' in question
    if (doc.get('platform') != 'official' or item.decision != 'keep'
            or not (overview or exemption) or re.search(r'不要|排除|不问|不看', question)):
        return item
    parts = doc['paragraphs']
    pairs = [(a, b) for a, b in zip(parts, parts[1:])
             if '无需参加复试' in a['text'] and '均须参加综合素质测试' in b['text']
             and max(len(a['text']), len(b['text'])) <= 150]
    if len(pairs) != 1 or not any(e.paragraph_id in {p['paragraph_id'] for p in pairs[0]} for e in item.evidence):
        return item
    evidence, claims = list(item.evidence), list(item.contributions)
    for p in pairs[0]:
        if any(e.paragraph_id == p['paragraph_id'] and e.quote == p['text'].strip() for e in evidence):
            continue
        if max(len(evidence), len(claims)) >= 12:
            return item
        used = {e.evidence_id for e in evidence}
        key = next(f'e{i}' for i in range(1, 13) if f'e{i}' not in used)
        evidence.append(Evidence(evidence_id=key, paragraph_id=p['paragraph_id'], quote=p['text'].strip()))
        claims.append(Contribution(text=p['text'].strip(), evidence_ids=[key]))
    return item.model_copy(update=dict(evidence=evidence, contributions=claims))


def confirmation_terms(question, doc, item):
    """Pair interview acceptance clauses with their own registration sections."""
    from .workflow_models import Contribution, Evidence
    if (doc.get('platform') != 'official' or item.decision != 'keep'
            or not all(word in question for word in ('复试', '确认'))
            or not re.search('多久|几小时|时限|逾期|多长时间', question)
            or re.search('拟录取|预接收', question)):
        return item
    section = None
    pairs = {}
    for part in doc['paragraphs']:
        text = part['text'].strip()
        heading = re.fullmatch(r'(?:\d+[.、．]\s*)?((?:学校|全国|国家)推免(?:管理)?服务系统)报名', text)
        if heading:
            section = (heading[1], part)
        elif re.match(r'^(?:\d+[.、．]|[一二三四五六七八九十]+、)', text):
            section = None
        elif (section and len(text) <= 600 and not re.search('预接收|拟录取', text)
              and re.search(r'复试通知[^。；]*?\d+小时内确认[^。；]*放弃', text)):
            if section[0] in pairs:
                return item
            pairs[section[0]] = section[1], part
    if len(pairs) != 2 or not any(name.startswith('学校') for name in pairs):
        return item
    national = bool(re.search('(?:全国|国家)(?:推免|系统)', question))
    local = bool(re.search('(?:学校|校内)(?:推免|系统)', question))
    if national != local:
        pairs = {name: pair for name, pair in pairs.items() if name.startswith('学校') == local}
    evidence, claims = [], []
    for name, (heading, clause) in pairs.items():
        for part in (heading, clause):
            evidence.append(Evidence(evidence_id=f'e{len(evidence)+1}',
                                     paragraph_id=part['paragraph_id'], quote=part['text'].strip()))
        claims.append(Contribution(text=name+'，'+re.sub(r'^[（(]\d+[）)]', '', clause['text'].strip()),
                                   evidence_ids=[e.evidence_id for e in evidence[-2:]]))
    if item.time_basis == 'event':
        year = re.search(r'(?<!\d)20\d{2}(?!\d)', item.time_value or '')
        if year:
            anchor = next((e for e in item.evidence if year[0] in e.quote), None)
            if anchor:
                evidence.append(anchor.model_copy(update={'evidence_id': f'e{len(evidence)+1}'}))
    return item.model_copy(update=dict(evidence=evidence, contributions=claims))


def _cited_admissions_cohort(item, doc, goal, year):
    """An intake can date eligibility rules, never an interview or a submission."""
    term = workflow_fallback.term
    school = term(goal, 'school')
    if (doc.get('platform') != 'official' or item.source_type != 'official'
            or doc.get('retrieval_method') not in ('official_reader', 'browser')
            or doc.get('text_truncated') or item.hard_match.get('time') != 'match'
            or item.time_value not in (year, year + '级') or notice_period(goal) != year
            or not school or term(goal, 'focus') or term(goal, 'exclusions')
            or term(goal, 'stage') not in ('', '推免', '推免（保研）', '推荐免试')):
        return False
    content = re.sub(r'\s+', '', term(goal, 'content'))
    if not re.fullmatch(r'(?:' + year + r'[年级]?)?(?:接收)?(?:推免生?|推荐免试研究生)(?:的)?'
                        r'(?:申请条件|申请资格|报名条件|接收条件)', content):
        return False
    title = re.sub(r'\s+', '', doc.get('title', ''))
    if (school not in title or set(re.findall(r'20\d{2}', title)) != {year}
            or not re.search(r'(?:接收' + year + r'级|' + year + r'级接收)(?:推免生|推荐免试)', title)
            or re.search('夏令营|学分|加分|更正|撤销|作废|名单|补录', title)):
        return False
    marker = year + r'级(?:接收)?(?:推荐免试|推免生)'
    return any(re.search(marker, re.sub(r'\s+', '', e.quote)) for e in item.evidence)


def validate_assessment(item, doc, goal):
    if item.doc_id != doc['doc_id'] or item.goal_id != goal['goal_id']:
        raise ValueError('Assessment identity mismatch')
    if doc.get('text_truncated') and item.coverage != 'truncated':
        raise ValueError('Truncated source snapshot must retain truncated coverage')
    refs = {p['paragraph_id']:p['text'] for p in doc['paragraphs']}
    evidence = {}
    for e in item.evidence:
        if e.evidence_id in evidence: raise ValueError('Duplicate evidence identity')
        if not e.quote:
            if e.paragraph_id not in refs:raise ValueError('Unknown evidence paragraph')
            e.quote=refs[e.paragraph_id]
        if e.quote not in refs.get(e.paragraph_id,''):
            exact=[pid for pid,text in refs.items() if e.quote and e.quote in text]
            if not exact: raise ValueError('Fabricated evidence')
            e.paragraph_id=exact[0]  # Resolve only an exact quote in this same fetched document.
        evidence[e.evidence_id] = e.quote
    for c in item.contributions:
        if not set(c.evidence_ids) <= set(evidence):
            raise ValueError('Unknown contribution evidence')
    if item.decision != 'keep':
        if item.decision=='discard' and item.contributions:
            raise ValueError('Discarded material has claims')
        return False
    if not evidence or not item.contributions or 'conflict' in item.hard_match.values():
        return False
    for dimension in ('school','department','stage','content'):
        field=goal.get(dimension,{})
        if field.get('value') and field.get('status') not in ('skipped','unrestricted','missing'):
            if dimension not in item.hard_match:
                raise ValueError(f'Missing required hard match: {dimension}')
            if item.hard_match[dimension] != 'match':
                return False
    if not _wechat_department_matches(item, doc, goal, evidence):
        return False
    bounds=time_bounds(goal.get('time_range',{}).get('value')) if goal.get('time_range',{}).get('status') not in ('skipped','unrestricted','missing') else None
    if bounds:
        if item.time_basis=='unknown':
            return False
        value = item.time_value if item.time_basis=='event' else doc.get('created_at','')
        years = re.findall(r'(?<!\d)20\d{2}(?!\d)',value or '')
        quotes=' '.join(evidence.values())
        if not years or (item.time_basis=='event' and not re.search(re.escape(years[0])+r'(?!\d|\s*级)',quotes)
                         and not _cited_admissions_cohort(item, doc, goal, years[0])):
            return False
        if int(years[0]) < bounds[0].year or int(years[0]) > bounds[1].year:
            return False
        if item.time_basis == 'event' and doc.get('platform') == 'official':
            value = re.sub(r'[（(]\s*(?:细则|公告|通知)?发布(?:时间|日期|于)?\s*[:：]?\s*'
                           r'20\d{2}-\d{2}-\d{2}\s*[）)]$', '', value)
        if match:=re.search(r'20\d{2}-\d{2}-\d{2}',value):
            if not bounds[0] <= date.fromisoformat(match[0]) <= bounds[1]:
                return False
    return True


def validate_batch(result,documents,goal):
    lookup={d['doc_id']:d for d in documents}
    if len(result.items)!=len(lookup) or {a.doc_id for a in result.items}!=set(lookup):
        raise ValueError('Assessment must return each provided doc_id exactly once')
    for a in result.items:validate_assessment(a,lookup[a.doc_id],goal)


class Workflow:
    def __init__(self,path,execute,*,runner=None,verify=None,tasks=None,cached_plan=None,preference_reader=None,feedback_reader=None,library=None):
        self.store=WorkflowStore(path)
        self.execute=execute
        self.runner=runner
        self.fallback_search=None
        self.verify=verify
        self.tasks=tasks
        self.cached_plan=cached_plan
        self.preference_reader=preference_reader
        self.feedback_reader=feedback_reader
        self.library=library

    def view(self,row,offset=0):
        data=json.loads(row['data'])
        if row['state'] == 'completed' and data.get('diandian_reports'):
            workflow_diandian.prepare_display(data, json.loads(row['request'])['question'])
            # A completed upstream answer does not imply that its sources were merged.
            if (data.get('platform_reasons', {}).get('model') and not data.get('answer_blocks')
                    and data.get('platform_status', {}).get('xiaohongshu') == 'completed'):
                data['platform_status']['xiaohongshu'] = 'partial'
                data['platform_reasons']['xiaohongshu'] = 'assessment_unavailable'
        # Only modify this decoded projection. The owner-scoped original is used for retries.
        if row['state'] in ('cancelled', 'failed'):
            data.pop('diandian_reports', None)
        for report in data.get('diandian_reports', []):
            if (row['state'] != 'completed' or data.get('platform_reasons', {}).get('xiaohongshu') == 'assessment_unavailable'
                    or re.search('点点|diandian', report.get('answer',''), re.I)):
                report['answer'] = ''
        all_cards=data.get('cards',[])
        checked_links = {}
        active = row['state'] in ('planning', 'searching', 'reading', 'assessing', 'composing')
        prior_links = data.get('prior_checked_links', [])
        empty_result = row['state'] == 'completed' and not (all_cards or data.get('answer_blocks'))
        links = [*all_cards, *prior_links] if active else prior_links if row['state'] == 'failed' or empty_result else []
        unassessed = data.get('unassessed_wechat_links', []) if row['state'] == 'completed' else []
        for item in [*unassessed, *data.get('school_plan_links', []), *links]:
            checked_links.setdefault(item['url'], {
                'title': item['title'], 'url': item['url'], 'retrieval_method': item.get('retrieval_method'),
            })
            if len(checked_links) == 10:
                break
        pending = data.get('wechat_challenges')
        challenge = None
        if pending and row['state'] == 'completed':
            challenge = {key: pending[0][key] for key in ('url', 'token')}
        if row['state'] == 'completed':
            # A recovered school answer may finish outside the normal search
            # path. Keep link-only channels consistent on reload and pagination.
            statuses = data.setdefault('platform_status', {})
            for channel in ('wechat', 'zhihu'):
                if (data.get(channel + '_candidates') and statuses.get(channel) in ('completed', 'unavailable')
                        and not any(c.get('platform') == channel and c.get('read_text') for c in all_cards)):
                    statuses[channel] = 'partial'
        return TurnView(initial_question=self.store.initial_question(row['owner'],row['task']),
            checked_source_links=list(checked_links.values()), wechat_verification=challenge,
            wechat_candidates=data.get('wechat_candidates',[]) if row['state']=='completed' else [],
            xiaohongshu_candidates=data.get('xiaohongshu_candidates',[]) if row['state']=='completed' else [],
            zhihu_candidates=data.get('zhihu_candidates',[]) if row['state']=='completed' else [],task_id=row['task'],turn_id=row['id'],scope_version=data.get('scope_version',json.loads(row['request'])['expected_scope_version']),
            state=row['state'],questions=data.get('questions',[]),cards=all_cards[offset:offset+10] if row['state']=='completed' else [],
            answer_blocks=data.get('answer_blocks',[]) if row['state']=='completed' else [],platform_status=data.get('platform_status',{}),
            xhs_search_mode=data.get("xhs_search_mode","notes"),diandian_reports=data.get("diandian_reports",[]),
            platform_reasons=data.get("platform_reasons",{}),
            diandian_available=any(report.get('status') == 'ready' for report in data.get('diandian_reports', [])),
            has_more=offset+10<len(all_cards),can_continue=data.get('can_continue',False),recovery_tasks=data.get('recovery_tasks',[]))

    async def start(self,owner,payload):
        from .experience_sessions import experience_platforms
        experience_platforms(payload.question)  # Reject retired-only sources before any paid call.
        if not payload.expected_scope_version and (url := direct_wechat.requested(payload.question)):
            # Keep only the canonical public article in this direct-read request.
            payload = payload.model_copy(update={'question': url})
        row,new = self.store.start(owner,payload)
        if not new:
            return self.view(row)
        return await self._process(owner,row)

    async def confirm(self,owner,task,turn,payload):
        row=self.store.turn(owner,task,turn)
        data=json.loads(row['data'])
        fingerprint=sha256(payload.model_dump_json().encode()).hexdigest()
        if row['state'] in ('completed','failed') and data.get('confirmation_fingerprint')==fingerprint:
            return self.view(row)
        asked={q['field'] for q in data.get('questions',[])}
        if len({c.field for c in payload.confirmations}) != len(payload.confirmations) or not {c.field for c in payload.confirmations} <= asked:
            raise HTTPException(422,detail={'code':'SEARCH_CONFIRMATION_INVALID'})
        if {c.field for c in payload.confirmations} != asked:
            raise HTTPException(422,detail={'code':'SEARCH_CONFIRMATION_INCOMPLETE'})
        row=self.store.claim_confirmation(owner,task,turn)
        data['confirmations']=[dict(id=uuid4().hex,**c.model_dump()) for c in payload.confirmations]
        data['confirmation_fingerprint']=fingerprint
        self.store.write(owner,task,turn,row['claim'],'interpreting',data)
        return await self._process(owner,self.store.turn(owner,task,turn))

    async def _process(self,owner,row):
        request=TurnRequest.model_validate_json(row['request'])
        task,turn,claim=row['task'],row['id'],row['claim']
        data=json.loads(row['data'])
        data.setdefault('xhs_search_mode',workflow_diandian.configured_mode())
        pending_reports = {}
        def check_claim():
            current = self.store.turn(owner, task, turn)
            if current['claim'] != claim or current['state'] in ('completed', 'failed', 'cancelled'):
                raise HTTPException(409, detail={'code': 'SEARCH_TURN_REPLACED'})
        budget=model.Budget(data.get('budget'), before_call=check_claim)
        def save(state):
            data['budget']=budget.record()
            self.store.write(owner,task,turn,claim,state,data)
        try:
            version,scope=self.store.scope(owner,task)
            prior_period = notice_period(scope['goals'][0]) if len(scope['goals']) == 1 else ''
            confirmations=data.get('confirmations',[])
            if 'draft_scope' in data:
                scope=data['draft_scope']
            official=data.get('official_evidence',{})
            recent=self.store.recent(owner,task)
            original_question = request.question
            if (recent and len(scope['goals']) == 1 and not data.get('steering_context')
                    and (not request.displayed_turn_id or str(request.displayed_turn_id) == recent[-1]['turn_id'])):
                resolved = resolve_relative_year(request.question, recent[-1]['question'], prior_period)
                if resolved != request.question:
                    request = request.model_copy(update={'question': resolved})
            preferences=await asyncio.to_thread(self.preference_reader,owner) if self.preference_reader else {}
            # Task-local conditions, never cross-task history, are the model's authority.
            for c in confirmations:
                if clarification_field(c['field']).startswith('goals.'):
                    gid,key=field_path(c['field'])
                    scope=apply_patch(scope,{c['field']:Value(value=c['value'],status='skipped' if c['skipped'] else 'confirmed',source='confirmation:'+c['id'])},turn,confirmations,official)
            def validate_interpretation(result):
                try:
                    apply_patch(scope, result.scope_patch, turn, confirmations, official)
                    if result.action == 'verify_official':
                        checks = [check.field for check in result.official_checks]
                        if not checks or len(set(checks)) != len(checks) or any(
                            field in official or not field.endswith('.department') for field in checks
                        ):
                            raise ValueError('Verify only an unverified department. Supply a nonempty, unique list of department checks, or choose ready or ask_user.')
                    fields = set()
                    for question in result.questions:
                        question.field = clarification_field(question.field)
                        if question.field.startswith('goals.'):
                            field_path(question.field)
                        if question.field in fields:
                            raise ValueError('Use one clarification question per field.')
                        fields.add(question.field)
                except HTTPException as error:
                    raise ValueError(error.detail['code'] + ': omit unchanged inherited fields. Use source_turn_ref for new explicit conditions and only actual confirmation IDs.') from error

            fresh_scope = not (version or confirmations or scope['goals'] or data.get('steering_context'))
            if fresh_scope and (url := direct_wechat.requested(request.question)):
                await direct_wechat.read(self, row, url, data, budget, save)
                return self.view(self.store.turn(owner, task, turn))
            interpretation = direct_official_interpretation(request.question, turn) if fresh_scope else None
            can_continue_scope = version and recent and scope['goals'] and not confirmations and not data.get('steering_context')
            evidence_check = version and _asks_for_official_evidence(request.question)
            if can_continue_scope and request.displayed_turn_id and request.displayed_doc_ids:
                focused = application_followup(scope, request.question, turn)
                if focused:
                    prior = self.store.turn(owner, task, request.displayed_turn_id)
                    previous = json.loads(prior['data'])
                    if (prior['state'] == 'completed' and previous.get('scope_version') == version
                            and set(request.displayed_doc_ids) <= set(previous.get('exposed_doc_ids', []))):
                        interpretation = focused
                        if field := focused.scope_patch.get(f"goals.{scope['goals'][0]['goal_id']}.content"):
                            data['application_topic'] = field.value.removeprefix('推免')
                            # Keep the receiving side across consecutive short follow-ups.
                            # Otherwise a home-school nomination deadline can replace an application date.
                            goal = scope['goals'][0]
                            first = self.store.initial_question(owner, task)
                            if workflow_fallback.term(goal, 'school') in first and (
                                (re.search(r'接收(?:推免生?|推荐免试)', first) and model.receiving_interview(first, goal))
                                or displayed_receiving_policy(previous, request.displayed_doc_ids, first, goal)
                            ):
                                field.value = '接收推免生' + data['application_topic']
                            if displayed_registration_question(request.question):
                                data['displayed_notices_only'] = True
                        else:
                            data['changed_application_school'] = True
            if can_continue_scope and (evidence_check or can_reuse_followup_scope(request.question)):
                interpretation = Interpretation(action='ready')
                data['reuse_confirmed_scope'] = True
            if interpretation is None:
                try:
                    interpretation=await model.call('interpret',dict(mode='followup' if version or data.get('steering_context') else 'new',
                        **({'steering_context': data['steering_context']} if 'steering_context' in data else {}),question=request.question,source_turn_ref='turn:'+turn,
                        turn_id=turn,scope_state=scope,recent_relevant_turns=recent,
                        term_memories=self.store.memories(owner,request.question),preference_candidates=preferences,confirmation_events=confirmations,
                        official_evidence=official,skipped_fields=[c['field'] for c in confirmations if c['skipped']]),request.model_choice,Interpretation,budget,self.runner,validate_interpretation)
                except HTTPException as error:
                    if not model.is_response_invalid(error) or confirmations or data.get('steering_context'):
                        raise
                    text = request.question.strip()
                    if can_continue_scope and (text == '再找一些' or same_topic_followup(text)):
                        interpretation = Interpretation(action='ready')
                    elif not version and not scope['goals']:
                        fallback = recover_first_official_scope(request.question, turn)
                        if fallback is None:
                            raise
                        interpretation, data['official_recovery_query'] = fallback
                    else:
                        raise
            for question in interpretation.questions:
                question.source_url=''  # Only the verified reader below may label an official source.
            if interpretation.action=='verify_official':
                save('verifying')
                from .institution_check import resolve_institution
                verify=self.verify or resolve_institution
                questions=[]
                for check in interpretation.official_checks:
                    expression = public_terms(check.expression)
                    candidate = (await budget.wait(verify(expression,request.model_choice),timeout=45)
                                 if expression else None)
                    if candidate is None:
                        questions.append(Question(field=check.field,question='暂未核实这个院系，请补充名称或跳过。'))
                        continue
                    evidence=candidate.model_dump() if hasattr(candidate,'model_dump') else candidate
                    school = interpretation.scope_patch.get(check.field.rsplit('.', 1)[0] + '.school')
                    if (school and isinstance(school.value, str) and school.value.endswith('大学')
                            and school.value in request.question and school.value != evidence['school']):
                        questions.append(Question(field=check.field, question='暂未核实这个院系，请补充名称或跳过。'))
                        continue
                    official[check.field]=evidence
                    canonical=evidence['school']+' '+evidence['department']
                    if re.sub(r'\s','',check.expression)==re.sub(r'\s','',canonical):
                        interpretation.scope_patch[check.field]=Value(value=evidence['department'],status='official_verified',source='official:'+check.field)
                    else:
                        questions.append(Question(field=check.field,question='官网查到的是“'+canonical+'”，这是你要找的院系吗？',options=[evidence['department']],source_url=evidence['source_url']))
                interpretation.action='ask_user' if questions else 'ready'
                interpretation.questions=questions
            prior_goals = {goal['goal_id']: goal for goal in scope['goals']}
            scope=apply_patch(scope,interpretation.scope_patch,turn,confirmations,official)
            if 'official_recovery_query' not in data and (evidence_check or (
                    re.search(r'只(?:看|查|搜)|仅|不要|排除|不(?:看|查|搜)', request.question)
                    and re.search(r'知乎|小红书|公众号|微信|官网|官方|QQ', request.question, re.I))):
                from .experience_sessions import experience_platforms
                for goal in scope['goals']:
                    prior = prior_goals.get(goal['goal_id'], {}).get('platforms', {}).get('value')
                    prior_platforms = platform_selection(prior)
                    defaults = tuple(p for p in prior_platforms if p in PUBLIC) if isinstance(prior_platforms, list) else ()
                    routing = experience_platforms(request.question, defaults=defaults or PUBLIC)
                    goal['platforms'] = Value(value=list(routing), status='explicit', source='turn:'+turn).model_dump()
            # Skipped/confirmed questions cannot be generated repeatedly by the model.
            answered={clarification_field(c['field']) for c in confirmations}
            skipped = {c['field']: c['id'] for c in confirmations if c['skipped']}
            for goal in scope['goals']:
                field = f"goals.{goal['goal_id']}.department"
                if field in skipped and goal['department']['status'] == 'needs_recheck':
                    goal['department'] = Value(status='skipped', source='confirmation:' + skipped[field]).model_dump()
            questions=[q for q in interpretation.questions if q.field not in answered]
            if len(scope['goals']) == 1:
                first = scope['goals'][0]
                if not version and not confirmations:
                    questions = _explicit_open_questions(first, request.question, questions, turn)
                if questions and direct_department_search(first, request.question):
                    field = f"goals.{first['goal_id']}.department"
                    repeated = (original_question != request.question and recent
                                and first['school']['value'] + first['department']['value'] in recent[-1]['question'])
                    questions = [q for q in questions if q.field != field or not q.can_skip or q.source_url
                                 or (version and q.options and not repeated)]
                if not version and first['department']['status'] == 'explicit' and preserve_named_department(first, request.question, turn):
                    field = f"goals.{first['goal_id']}.department"
                    questions = [q for q in questions if q.field != field or q.source_url or not q.can_skip
                                 or any(option != first['department']['value'] for option in q.options)]
                    from .registration_notice import explicit_deadline
                    if questions and explicit_deadline(first, request.question):
                        questions = [q for q in questions if q.field != f"goals.{first['goal_id']}.content"
                                     or q.options or q.source_url or not q.can_skip]
            # "Search as asked" skips the optional round, including fresh optional
            # questions the interpreter may propose on the confirmation call.
            if confirmations and all(c['skipped'] for c in confirmations):
                questions = [q for q in questions if not q.can_skip]
            if interpretation.action=='ask_user' and not questions:
                interpretation.action='ready'
            if any(g['department']['status']=='needs_recheck' for g in scope['goals']) and not questions:
                questions=[Question(field=f"goals.{g['goal_id']}.department",question='学校已变更，请确认该校院系，或跳过。') for g in scope['goals'] if g['department']['status']=='needs_recheck']
            if questions:
                data.update(draft_scope=scope,questions=[q.model_dump() for q in questions],official_evidence=official)
                save('awaiting_user')
                return self.view(self.store.turn(owner,task,turn))
            if not version and len(scope['goals']) == 1:
                preserve_named_department(scope['goals'][0], request.question, turn)
            if can_continue_scope:
                narrow_mentor_scope(scope, request.question, turn)
                retain_application_topic(scope, prior_goals, request.question)
            memories=[]
            for c in confirmations:
                if c['remember_term'] and not c['skipped'] and c['field']=='term.'+c['remember_term'] and c['value'].strip():
                    memories.append(c)
            data['scope_version']=self.store.commit_confirmed_scope(owner,task,turn,claim,request.expected_scope_version,scope,memories)
            data.update(scope=scope,questions=[],official_evidence=official,raw_question=original_question)
            save('planning')
            planning_failure = None
            try:
                await self._search(owner,row,request,scope,data,budget,save,pending_reports)
            except HTTPException as exc:
                code = exc.detail.get('code') if isinstance(exc.detail, dict) else None
                if code != 'SEARCH_MODEL_RESPONSE_INVALID':
                    raise
                planning_failure = exc
            # A social answer cannot replace a missing official source. Start
            # the bounded school lookup while the independent search finishes
            # so that both are available for the same final composition.
            if (not data.get('cards') and not data.get('answer_blocks')
                    and 'official_recovery_query' not in data and not data.get('displayed_people_only')
                    and not data.get('displayed_notices_only')):
                recovered = (len(scope['goals']) == 1 and 'official' in data.get('selected_platforms', [])
                             and _restore_application_section(data, scope['goals'][0], request.question))
                if not recovered:
                    recovered = await workflow_fallback.supplement(self,owner,row,request,scope,data,save,
                        'SEARCH_MODEL_RESPONSE_INVALID' if planning_failure else None, budget=budget)
                if planning_failure and not recovered and not retain_leads(data) and not pending_reports:
                    raise planning_failure
            if (data.get('application_topic') in ('报名截止时间', '材料提交截止时间')
                    and not data.get('answer_blocks') and not data.get('synthesis_materials')
                    and len(scope['goals']) == 1):
                prior = self.store.turn(owner, task, request.displayed_turn_id)
                previous_application_answer(json.loads(prior['data']), request.displayed_doc_ids,
                                            scope['goals'][0], data, authority_only=True)
                if len(prior_goals) == 1:
                    from .admission_checklists import restore_submission_step
                    restore_submission_step(data, scope['goals'][0], next(iter(prior_goals.values())))
            if (can_continue_scope and len(prior_goals) == len(scope['goals']) == 1
                    and data.get('cards') and not data.get('answer_blocks')
                    and workflow_fallback.asks_for_materials(request.question)):
                from . import admission_checklists
                admission_checklists.restore(data, scope['goals'][0], next(iter(prior_goals.values())), request.question)
            if data.get('application_topic') == '报名材料' and len(scope['goals']) == 1:
                from . import admission_checklists
                if checklist := admission_checklists.cited_list(data):
                    _show_application_quote(data, scope['goals'][0], *checklist)
            if len(scope['goals']) == 1 and data.get('web_fallback_attempts') and not data.get('answer_blocks'):
                from .admission_checklists import material_referral
                if referral := material_referral(data, scope['goals'][0], request.question):
                    _show_application_quote(data, scope['goals'][0], *referral)
            if len(scope['goals']) == 1 and data.get('answer_blocks'):
                from .admission_checklists import restore_cited_details
                restore_cited_details(data, scope['goals'][0], request.question)
            if pending_reports:
                if any(not pending.done() for pending in pending_reports.values()) and data.get('cards'):
                    save('composing')
                await asyncio.gather(*pending_reports.values())
                workflow_diandian.set_status(data)
            await workflow_diandian.integrate(self,request,data,before_call=check_claim)
            save('completed')
            return self.view(self.store.turn(owner,task,turn))
        except BaseException as error:
            from . import workflow_source_recovery
            data['failure_stage']=self.store.turn(owner,task,turn)['state']
            data['error_code']=error.detail.get('code') if isinstance(error,HTTPException) and isinstance(error.detail,dict) else type(error).__name__
            # Record the failing code location only, never exception text,
            # frame locals, a full filesystem path or provider responses.
            trace = error.__traceback__
            while trace:
                module = trace.tb_frame.f_globals.get('__name__', '')
                if module.startswith('baoyan.modules.information_search.'):
                    data['_failure_location'] = [module.rsplit('.', 1)[-1],
                                                 trace.tb_frame.f_code.co_name, trace.tb_lineno]
                trace = trace.tb_next
            if problem := workflow_source_recovery.provider_problem(error):
                data.setdefault('platform_reasons', {})['model'] = problem
                try:
                    check_claim()
                    retained = await workflow_source_recovery.retain(self, owner, row, request, data, budget, save)
                    # The pending collectors are cancelled below. A terminal turn cannot
                    # advertise an ongoing read or lose an already-issued login challenge.
                    for platform, state in data.get('platform_status', {}).items():
                        if state == 'searching':
                            data['platform_status'][platform] = 'unavailable'
                            data['platform_reasons'].setdefault(platform, 'interrupted')
                    if retain_leads(data) or retained or data.get('wechat_challenges') or data.get('diandian_reports'):
                        data.pop('read_documents_for_links', None)
                        data.pop('owner_for_links', None)
                        save('completed')
                        return self.view(self.store.turn(owner, task, turn))
                except (HTTPException, ValueError, OSError, TimeoutError) as recovery_error:
                    data['source_recovery_error'] = type(recovery_error).__name__
            try: save('failed')
            except HTTPException: pass  # Cancellation changed the claim; it must not be overwritten.
            if isinstance(error,asyncio.CancelledError): raise
            return self.view(self.store.turn(owner,task,turn))

        finally:
            for pending in pending_reports.values():
                if not pending.done():
                    pending.cancel()
            if pending_reports:
                await asyncio.gather(*pending_reports.values(), return_exceptions=True)

    async def _assess_documents(self,request,goal,documents,budget,save=None,accepted=None):
        same = [doc for doc in documents if not _other_intake_directory(doc, goal, request.question) and not (
            doc['platform'] == 'official' and model.unrelated_nomination_notice(
                doc['title'], doc['body'], request.question, goal))]
        approved=[]
        # Each assessment sees a bounded body window; acquired snapshots stay intact.
        while same:
            chunk=[];views=[];size=0
            while same:
                view=reading_view(same[0])
                cost=len(json.dumps(view,ensure_ascii=False))
                if chunk and size+cost>26000:break
                doc=same.pop(0);chunk.append(doc);views.append(view);size+=cost
            def payload_for(window):
                # Fit the entire serialized input, including indexes and goal metadata.
                windows=[{**view,'unread_segments':list(view['unread_segments'])} for view in window]
                payload=dict(question=request.question,goal=goal,documents_with_paragraph_ids=windows,
                    body_read_status={view['doc_id']:'truncated' if view.get('text_truncated') else 'partial' if view['has_unread'] else 'readable' for view in windows})
                while len(json.dumps(payload,ensure_ascii=False))>model.context_limit('assess',budget):
                    largest=max(windows,key=lambda view:len(view['unread_segments']))
                    if not largest['unread_segments']:break
                    largest['unread_segments'].pop()
                return payload
            async def assess(payload):
                if save:save('reading')
                return await model.call('assess',payload,request.model_choice,Assessments,budget,self.runner,
                    validator=lambda result:validate_batch(result,payload['documents_with_paragraph_ids'],goal))
            payload=payload_for(views)
            interrupted = None
            try:
                assessed=await assess(payload)
            except HTTPException as error:
                if approved and model.is_budget_stop(error):break
                # The generic invalid-response code also represents timeouts.
                # Only retry a confirmed malformed assessment, never a transport
                # failure, an invented citation, or a user-provided URL (which
                # already has its own recovery path).
                cause = error.__context__
                malformed = isinstance(cause, (json.JSONDecodeError, model.ValidationError)) or (
                    isinstance(cause, ValueError) and str(cause).startswith('Missing required hard match:'))
                if (not model.is_response_invalid(error) or not malformed or budget.retries != 1
                        or len(views) < 2 or explicit_public_links(request.question, PUBLIC)):
                    raise
                groups = {}
                for view in views:
                    key = view['doc_id'] if len(views) <= 3 else view['platform']
                    groups.setdefault(key, []).append(view)
                if not 2 <= len(groups) <= len(PUBLIC) or budget.remaining() < 5 * len(groups):
                    raise
                parts = [payload_for(group) for group in groups.values()]
                if sum(len(json.dumps(part, ensure_ascii=False)) for part in parts) > model.context_limit('assess', budget):
                    raise
                # Spend the final retry as a single, non-recursive split. Each
                # call still consumes the original character and wall budgets.
                budget.retries += 1
                recovered = []
                for part in parts:
                    if budget.remaining() < 5:
                        break
                    try:
                        recovered.extend((await assess(part)).items)
                    except HTTPException as part_error:
                        if model.is_budget_stop(part_error):
                            break
                        if not model.is_response_invalid(part_error):
                            raise
                        if isinstance(part_error.__context__, TimeoutError):
                            break
                    except Exception as exc:
                        from .workflow_source_recovery import provider_problem
                        if not recovered or not provider_problem(exc):
                            raise
                        # Finish validating earlier parts, without further calls.
                        interrupted = exc
                        break
                if not recovered:
                    raise
                by_id = {item.doc_id: item for item in recovered}
                assessed = Assessments(items=[by_id[doc['doc_id']] for doc in chunk if doc['doc_id'] in by_id])
            lookup={doc['doc_id']:doc for doc in chunk}
            windows={view['doc_id']:view for view in payload['documents_with_paragraph_ids']}
            for assessment in assessed.items:
                doc=lookup[assessment.doc_id]
                view=windows[assessment.doc_id]
                # Only valuable unfinished material can consume another body window.
                # Sufficient or unavailable sources never cause an additional read.
                while (interrupted is None and assessment.decision!='discard' and assessment.read_priority=='high' and not assessment.satisfies_goal
                       and assessment.coverage in ('partial','truncated') and assessment.next_read_segments
                       and view['unread_segments'] and budget.remaining()>=5):
                    allowed={part['paragraph_id'] for part in view['unread_segments']}
                    requested=[pid for pid in assessment.next_read_segments if pid in allowed]
                    if not requested:break
                    expanded=reading_view(doc,view['paragraphs'],requested)
                    if len(expanded['paragraphs'])==len(view['paragraphs']):break
                    payload=payload_for([expanded])
                    if len(json.dumps(payload,ensure_ascii=False))>model.context_limit('assess',budget):break
                    try:
                        revised=await assess(payload)
                    except HTTPException as error:
                        if model.is_budget_stop(error):
                            break  # Retain this document's last validated window and the rest of the assessed batch.
                        raise
                    except Exception as exc:
                        from .workflow_source_recovery import provider_problem
                        if not provider_problem(exc):
                            raise
                        interrupted = exc
                        break
                    assessment=revised.items[0];view=payload['documents_with_paragraph_ids'][0]
                original_ids={part['paragraph_id']:part['source_paragraph_id'] for part in view['paragraphs']}
                for evidence in assessment.evidence:evidence.paragraph_id=original_ids[evidence.paragraph_id]
                assessment = official_event_year(doc, assessment)
                if validate_assessment(assessment,doc,goal):
                    enriched = confirmation_terms(request.question, doc, assessment)
                    if enriched is assessment:
                        enriched = exemption_terms(request.question, doc, assessment)
                    if enriched is not assessment and validate_assessment(enriched, doc, goal):
                        assessment = enriched
                    approved.append((doc,assessment))
                    if accepted:
                        accepted(doc,assessment)
            if interrupted is not None:
                raise interrupted
        return approved

    async def _search(self,owner,row,request,scope,data,budget,save,pending_reports):
        from .api import InformationQuery
        from .experience_sessions import experience_platforms
        from baoyan.modules.zhihu.connector import canonical_content_url
        from .official import joint_direction, unsupported_browser_title
        from . import registration_notice
        from .topic import identity

        def browser_warning_snapshot(doc):
            return doc.get('retrieval_method') == 'official_index' and unsupported_browser_title(doc['title'])

        platforms=experience_platforms('',[r['question'] for r in self.store.recent(owner,row['task'])]+[request.question])
        goals=scope['goals']
        for goal in goals:
            selection = goal.get('platforms', {})
            if isinstance(selection.get('value'), str):
                selection['value'] = platform_selection(selection['value'])
        ids={g['goal_id'] for g in goals}
        constrained=[p for g in goals for p in (g.get('platforms',{}).get('value') or []) if p in PUBLIC]
        if constrained and all(g.get('platforms',{}).get('value') for g in goals): platforms=tuple(dict.fromkeys(constrained))
        data['selected_platforms'] = list(platforms)
        queries=[];seen=set();documents=[];approved=[];status={};recoveries=[];recovery_contexts={}
        verified_clause = None
        reference=None
        evidence_check = _asks_for_official_evidence(request.question)
        if (len(goals) == 1 and 'official' in platforms and request.displayed_turn_id
                and len(request.displayed_doc_ids or []) == 1 and (evidence_check or '通知正文' in request.question)):
            prior = self.store.turn(owner, row['task'], request.displayed_turn_id)
            prior_data = json.loads(prior['data'])
            did = request.displayed_doc_ids[0]
            if evidence_check and prior['state'] == 'completed' and prior_data.get('scope_version') == request.expected_scope_version:
                from . import school_interview
                if school_interview.reuse_notice(prior_data, goals[0], did, data):
                    return
                if _reuse_application_section(prior_data, goals[0], did, data):
                    return
            card = next((c for c in prior_data.get('cards', []) if c['doc_id'] == did), None)
            doc = next((d for d in prior_data.get('documents', []) if d['doc_id'] == did), None)
            if (prior['state'] == 'completed' and doc and card and doc['goal_id'] in ids
                    and card['url'] == doc['url'] and card.get('read_text') == doc.get('body')
                    and (quote := _notice_question_excerpt(doc, request.question))):
                citation = dict(doc_id=did, evidence_id='notice_scope', url=doc['url'], label=doc['title'])
                answer = dict(goal_id=doc['goal_id'], text=f'这份通知将具体安排指向院系复试方案。原文写明“{quote}”。仅凭这段说明无法确认具体面试题。',
                              citations=[citation])
                data.update(cards=[dict(card, summary=quote)], documents=[doc], answer_blocks=[answer],
                            displayed_doc_ids=[did], exposed_doc_ids=[did], can_continue=True,
                            platform_status={'official': 'reused'})
                return
        if match:=re.search(r'第([一二三四五六七八九十]|\d+)篇',request.question):
            index=int(match[1])-1 if match[1].isdigit() else '一二三四五六七八九十'.index(match[1])
            if request.displayed_turn_id and request.displayed_doc_ids:
                prior=self.store.turn(owner,row['task'],request.displayed_turn_id)
                prior_data=json.loads(prior['data'])
                allowed={c['doc_id'] for c in prior_data.get('cards',[])}
                if not set(request.displayed_doc_ids)<=allowed or index>=len(request.displayed_doc_ids):
                    raise HTTPException(422,detail={'code':'SEARCH_REFERENCE_NOT_FOUND'})
                reference=next((d for d in prior_data.get('documents',[]) if d['doc_id']==request.displayed_doc_ids[index]),None)
            else:
                reference=self.store.reference(owner,row['task'],index)
            if reference is None or browser_warning_snapshot(reference):
                raise HTTPException(422, detail={'code':'SEARCH_REFERENCE_NOT_FOUND'})
        if reference and reference.get('school_reference'):
            # An explicit "first article" can reopen the original for this
            # school, without sending a university policy to the assessor.
            from . import school_interview
            if ('official' not in platforms or len(goals) != 1 or reference['goal_id'] not in ids
                    or workflow_fallback.term(goals[0], 'school') != reference['school_reference']):
                raise HTTPException(422, detail={'code':'SEARCH_REFERENCE_SCOPE_CHANGED'})
            school_interview.present(data, reference)
            data.setdefault('platform_status', {})['official'] = 'reused'
            return
        cached_batch=[]
        diandian_mode = data.get('xhs_search_mode') == 'diandian'
        if diandian_mode and reference and reference['platform'] == 'xiaohongshu':
            reference = None
        history=self.store.completed(owner,row['task'])

        continuing=request.question.strip()=='再找一些'
        # A newly requested original must be tried before cached evidence can satisfy this turn.
        original_links = explicit_public_links(request.question, platforms)
        if (history and not reference and not original_links and len(goals) == 1 and 'official' in platforms
                and not re.search('知乎|小红书|微信|公众号', request.question)
                and re.match(r'^\s*(?:请)?只(?:根据|看|依据|参考)(?:刚才|上面|上一轮|刚刚)的?(?:官网|官方)(?:细则|通知|原文|公告)', request.question)):
            previous = history[-1]
            if request.displayed_turn_id:
                prior = self.store.turn(owner, row['task'], request.displayed_turn_id)
                previous = json.loads(prior['data']) if prior['state'] == 'completed' else {}
            reference = prior_official_reference(previous, goals[0], request.displayed_doc_ids)
            if reference and browser_warning_snapshot(reference):
                reference = None
            if reference:
                platforms = ('official',)
                data['selected_platforms'] = list(platforms)
        original_keys = {(platform, identity(platform, url)) for platform, urls in original_links.items() for url in urls}
        must_read_original = bool(original_keys)
        retained_originals = {}
        pair = joint_direction(request.question) if len(goals) == 1 and not must_read_original else ()
        if continuing and len(goals) == 1:
            pair = joint_direction(workflow_fallback.term(goals[0], 'direction'))
        refresh_scope = False
        if history and not (reference or continuing or must_read_original):
            previous = history[-1]
            past = {g['goal_id']:g for g in previous.get('scope', {}).get('goals', [])}
            refresh_scope = any(
                g.get(key, {}).get('value') != past.get(g['goal_id'], {}).get(key, {}).get('value')
                for g in goals for key in ('school', 'department', 'direction')
            ) or any(
                notice_period(g) != notice_period(past.get(g['goal_id'], {})) for g in goals
            ) or bool(pair and pair != joint_direction(previous.get('raw_question', '')))

        def is_requested_original(document):
            return (document['platform'], identity(document['platform'], document['url'])) in original_keys
        if (history and request.displayed_turn_id and request.displayed_doc_ids
                and not reference and not must_read_original and restrict_to_displayed_people(request.question)):
            # Use the actual displayed turn, including after an interrupted retry.
            prior = self.store.turn(owner,row['task'],request.displayed_turn_id)
            previous = json.loads(prior['data'])
            shown = set(request.displayed_doc_ids)
            allowed = {card['doc_id'] for card in previous.get('cards', [])}
            if prior['state'] != 'completed' or not shown <= allowed:
                raise HTTPException(422,detail={'code':'SEARCH_REFERENCE_NOT_FOUND'})
            old_goals = {goal['goal_id']:goal for goal in previous.get('scope',{}).get('goals',[])}
            visible_goals = {g['goal_id']:g.get('platforms',{}).get('value') or platforms
                             for g in goals if g['goal_id'] in old_goals and all(
                workflow_fallback.term(g, k) == workflow_fallback.term(old_goals[g['goal_id']], k)
                for k in ('school', 'department'))}
            cached_batch = [doc for doc in previous.get('documents', [])
                            if not doc.get('school_reference') and doc['doc_id'] in shown and doc['platform'] in visible_goals.get(doc['goal_id'], ())
                            and doc['platform'] in platforms and not browser_warning_snapshot(doc)
                            and not (diandian_mode and doc['platform'] == 'xiaohongshu')]
            if cached_batch:
                data['displayed_people_only'] = True
                refresh_scope = True  # skip unrelated history and the general document cache
                data['prior_checked_links'] = [
                    {key:doc.get(key) for key in ('title','url','retrieval_method')} for doc in cached_batch]
        if history and data.get('reuse_confirmed_scope') and not continuing and not reference and not refresh_scope:
            previous = history[-1]
            previous_goals = {goal['goal_id']: goal for goal in previous.get('scope', {}).get('goals', [])}
            matching_goals = {
                goal['goal_id']: goal.get('platforms', {}).get('value') or platforms
                for goal in goals if goal['goal_id'] in previous_goals and all(
                    goal.get(key, {}).get('value') == previous_goals[goal['goal_id']].get(key, {}).get('value')
                    for key in ('school', 'department')
                )
            }
            data['prior_checked_links'] = [
                {'title': card['title'], 'url': card['url'], 'retrieval_method': card.get('retrieval_method')}
                for card in previous.get('cards', []) if card['platform'] in matching_goals.get(card['goal_id'], ())
                and not browser_warning_snapshot(card)
            ][:10]
        reuse_cache = not (continuing or reference or must_read_original or refresh_scope
                           or requests_fresh_search(request.question))

        def matching_goals_for(old, *, strict=False):
            # The same goal ID can survive a new school, department or direction.
            # Repeating a narrowed question must not revive that earlier scope.
            prior = {g['goal_id']: g for g in old.get('scope', {}).get('goals', [])}
            fields = ('school', 'department', 'direction')
            if strict:
                fields += ('content', 'focus', 'stage', 'time_range', 'exclusions')
            term = workflow_fallback.term
            return {g['goal_id']: g for g in goals if g['goal_id'] in prior and all(
                term(g, k) == term(prior[g['goal_id']], k) for k in fields)}

        if history and reuse_cache:
            for old in history:
                matching = matching_goals_for(old)
                for doc in old.get('documents',[]):
                    if browser_warning_snapshot(doc) or (diandian_mode and doc['platform']=='xiaohongshu'): continue
                    goal = matching.get(doc['goal_id'])
                    if goal and doc['platform'] in platforms and doc['platform'] in (goal.get('platforms',{}).get('value') or platforms):
                        cached_batch.append(doc)
            cached_batch=list({d['doc_id']:d for d in cached_batch}.values())
        previous_leads = set()
        if continuing:
            exposed={identifier for old in history for identifier in old.get('exposed_doc_ids',old.get('displayed_doc_ids',[]))}
            # A goal ID survives changes of school or field. Reuse unseen
            # material only from the same scope, while still excluding originals
            # already shown in any previous round, including fallback URLs.
            for old in history:
                matching = matching_goals_for(old, strict=True)
                # Candidates were visible too. Restrict suppression to the
                # same goal and a repeat excerpt, never a newly read body.
                owners = old.get('candidate_goals', {})
                for item in old.get('wechat_candidates', []):
                    if (gid := owners.get(item['url'])) in matching:
                        previous_leads.add((gid, identity('wechat', item['url'])))
                for item in old.get('zhihu_candidates', []):
                    if (gid := owners.get(item['url'])) in matching:
                        previous_leads.add((gid, item['url']))
                for item in old.get('xiaohongshu_candidates', []):
                    key = 'note:' + xhs_note_id(item['url'])
                    gid = owners.get(key)
                    if gid is None and len(old.get('scope', {}).get('goals', [])) == 1 and matching:
                        gid = next(iter(matching))
                    if gid in matching:
                        previous_leads.add((gid, key))
                if diandian_mode and 'xiaohongshu' in platforms:
                    workflow_diandian.remember_shown(data, old, matching)
                queries.extend(q for q in old.get('queries',[]) if q['goal_id'] in matching and q not in queries)
                eligible = {c['doc_id'] for c in old.get('cards', [])}
                for doc in old.get('documents',[]):
                    if browser_warning_snapshot(doc) or (diandian_mode and doc['platform']=='xiaohongshu'): continue
                    key = (doc['goal_id'], identity(doc['platform'], doc['url']))
                    if doc['doc_id'] in exposed:
                        if doc['goal_id'] in matching:
                            if doc['platform'] == 'zhihu':
                                previous_leads.add((doc['goal_id'], canonical_content_url(doc['url'])))
                            elif doc['platform'] == 'xiaohongshu':
                                previous_leads.add((doc['goal_id'], 'note:' + xhs_note_id(doc['url'])))
                        seen.add(key)
                        continue
                    goal = matching.get(doc['goal_id'])
                    if goal and doc['doc_id'] in eligible and doc['platform'] in (goal.get('platforms',{}).get('value') or platforms):
                        cached_batch.append(doc)
            cached_batch = [d for d in cached_batch if (d['goal_id'],identity(d['platform'],d['url'])) not in seen]
            seen.update((d['goal_id'],identity(d['platform'],d['url'])) for d in cached_batch)
            cached_batch=list({d['doc_id']:d for d in cached_batch}.values())
        if self.cached_plan and reuse_cache and not data.get('displayed_notices_only'):
            save('reading')
            cache_platforms = [p for p in platforms if p!='xiaohongshu' or not diandian_mode]
            plan = (await asyncio.to_thread(self.cached_plan,InformationQuery(query=request.question,sources=cache_platforms),owner)) if cache_platforms else None
            for hit in (plan.cached if plan else []):
                s=hit.source
                if (diandian_mode and s.platform == 'xiaohongshu'
                        or s.retrieval_method == 'official_index' and unsupported_browser_title(s.title)):
                    continue
                if hit.user_supplied_text or s.read_status!='readable' or not s.read_text.strip() or s.platform not in platforms: continue
                for goal in goals:
                    if goal.get('platforms',{}).get('value') and s.platform not in goal['platforms']['value']: continue
                    did='d'+sha256((goal['goal_id']+str(identity(s.platform,s.url))).encode()).hexdigest()[:20]
                    cached_batch.append(dict(doc_id=did,goal_id=goal['goal_id'],title=s.title,url=s.url,platform=s.platform,publisher=s.publisher,retrieval_method=s.retrieval_method,invitation=s.invitation.model_dump() if s.invitation else None,wechat_invitation=s.wechat_invitation.model_dump() if s.wechat_invitation else None,body=s.read_text,text_truncated=s.text_truncated,paragraphs=paragraphs(s.read_text),created_at=s.created_at))
        # Reference cards can be bookmarked. Their bodies can then reappear
        # in either turn history or the personal library cache.
        if cached_batch:
            reference_keys = {identity('official', doc['url']) for old in history
                              for doc in old.get('documents', ()) if doc.get('school_reference')}
            cached_batch = [doc for doc in cached_batch if doc['platform'] != 'official'
                            or identity('official', doc['url']) not in reference_keys]
        # A previously sufficient profile about a different teacher must not
        # short-circuit a new named follow-up before a live query is attempted.
        from . import workflow_displayed
        data.pop('named_followup', None)
        person = ''
        if len(goals) == 1 and not must_read_original:
            if history and request.displayed_turn_id and not reference and not continuing:
                person = workflow_displayed.mentioned_profile(
                    request.question, goals[0], history[-1], set(request.displayed_doc_ids or []))
                if person:
                    data['named_followup'] = person
            person = person or workflow_fallback.named_mentor(goals[0], request.question)
        if person:
            cached_batch = [doc for doc in cached_batch if (
                workflow_displayed.matches_person(person, goals[0], doc['title'], doc['body'])
                if doc['platform'] == 'official' else person in doc['title'] or person in doc['body'])]
        cached_snapshots = {
            (doc['goal_id'], identity(doc['platform'], doc['url']), doc['body']): doc
            for doc in cached_batch
        }
        cached_batch = list(cached_snapshots.values())
        if data.get('displayed_notices_only'):
            prior = self.store.turn(owner, row['task'], request.displayed_turn_id)
            previous = json.loads(prior['data'])
            cards = {c['doc_id']: c for c in previous.get('cards', []) if c['doc_id'] in request.displayed_doc_ids}
            cached_batch = [d for d in previous.get('documents', []) if d['doc_id'] in cards
                            and d['platform'] == 'official' and d['goal_id'] == goals[0]['goal_id']
                            and not d.get('school_reference') and not browser_warning_snapshot(d)
                            and cards[d['doc_id']]['url'] == d['url'] and cards[d['doc_id']].get('read_text') == d['body']]
        if data.get('application_topic') and reuse_cache and cached_batch:
            prior = self.store.turn(owner, row['task'], request.displayed_turn_id)
            previous = json.loads(prior['data'])
            if previous_application_answer(previous, request.displayed_doc_ids, goals[0], data):
                return
            if data['application_topic'] == '报名材料':
                # An intake policy and a separate pre-registration notice often
                # appear together. Assess the actual list before generic rules.
                prior_ids = {d['doc_id'] for d in previous.get('documents', [])}
                lists = [d for d in cached_batch if d['doc_id'] in prior_ids and d['platform'] == 'official' and re.search(
                    r'(?m)^\s*(?:[一二三四五六七八九十]+、|（[一二三四五六七八九十]+）)?'
                    r'(?:申请|报名|提交)材料(?:清单)?[。:：]?\s*$', d['body'])]
                if lists:
                    cached_batch = lists
        xhs_candidates = {}
        rounds=range(1) if reference else ([-1,0,1] if cached_batch else [0,1])
        if data.get('displayed_notices_only'):
            rounds = [-1] if cached_batch else []
        displayed_queries = {}
        if data.get('displayed_people_only'):
            if len(goals) == 1 and tuple(platforms) == ('official',):
                displayed_queries = workflow_displayed.bounded_queries(request.question, goals[0], cached_batch)
            rounds = [-1, 0] if displayed_queries else [-1]
        profile_lock=asyncio.Lock()
        progress = data.setdefault("platform_status", {})
        failed_sources, available_sources = set(), set()
        recovered_plan = False
        fill_sources = ()
        for expansion in rounds:
            if reference:
                planned=[]
                if reference['goal_id'] not in ids: raise HTTPException(422,detail={'code':'SEARCH_REFERENCE_SCOPE_CHANGED'})
                batch=[reference]
            elif expansion==-1:
                planned=[]
                batch=cached_batch
            elif displayed_queries:
                if budget.remaining() < 5:
                    break
                # Only a named, same-institution check is permitted, never a new roster.
                planned = [Query(goal_id=goals[0]['goal_id'], platform='official', query=text)
                           for text in displayed_queries]
                batch = []
            else:
                batch=[]
                data['owner_for_links']=owner
                data['read_documents_for_links']=documents
                try:
                    planned=await self._plan(request,goals,platforms,data,queries,status,expansion,budget)
                except HTTPException as error:
                    if approved and (model.is_budget_stop(error) or model.is_response_invalid(error)):
                        break
                    if not model.is_response_invalid(error) or expansion != 0 or len(goals) != 1 or data.get('confirmations'):
                        raise
                    if request.expected_scope_version:
                        if (refresh_scope or must_read_original or continuing or data.get('displayed_people_only')
                                or budget.remaining() < 5
                                or not isinstance(error.__context__, (model.ValidationError, json.JSONDecodeError))):
                            raise
                        bounded_query = confirmed_interview_followup(request.question, goals[0], history)
                        if not bounded_query:
                            raise
                        requested = goals[0]['platforms']['value']
                        data['recovered_interview_query'] = bounded_query
                    else:
                        fallback = recover_first_official_scope(request.question, row['id'])
                        if fallback is None:
                            raise
                        recovered_scope, bounded_query = fallback
                        requested = recovered_scope.scope_patch['goals.g1.platforms'].value
                        school = recovered_scope.scope_patch.get('goals.g1.school')
                        department = recovered_scope.scope_patch.get('goals.g1.department')
                        if any(actual and inferred and actual != inferred.value for actual, inferred in (
                            (goals[0].get('school', {}).get('value'), school),
                            (goals[0].get('department', {}).get('value'), department),
                        )):
                            raise
                    planned = [Query(goal_id=goals[0]['goal_id'], platform=platform, query=bounded_query)
                               for platform in platforms if platform in requested]
                    if not planned:
                        raise
                    recovered_plan = True
            if pair and expansion == 0 and not reference and not displayed_queries and 'official' in platforms:
                from .workflow_fallback import term
                # The interpreter can preserve the general field while the latest
                # question explicitly narrows it. Keep both terms in the live query.
                official_queries = [q for q in planned if q.platform == 'official']
                for q in official_queries:
                    if not q.source_url and not q.query.startswith(('https://', 'http://')):
                        missing = [t for t in pair if t.casefold() not in q.query.casefold()]
                        if missing:
                            suffix = ' ' + ' '.join(missing)
                            q.query = q.query[:90-len(suffix)] + suffix
                if continuing:
                    planned = [q for q in planned if q.model_dump() not in queries]
                if not any(q.platform == 'official' for q in planned) and term(goals[0], 'school'):
                    # Re-expanding a broad query can yield the exact same
                    # search as before. Try one scoped variant at most.
                    words = (term(goals[0], 'school'), term(goals[0], 'department'), *pair, '导师 研究方向')
                    variant = Query(goal_id=goals[0]['goal_id'], platform='official',
                                    query=' '.join(filter(None, words))[:90])
                    if variant.model_dump() not in queries:
                        planned.append(variant)
            if data.get('named_followup') and not displayed_queries:
                for q in planned:
                    if (q.platform == 'official' and not q.source_url and person not in q.query
                            and not q.query.startswith(('https://', 'http://'))):
                        q.query = f'{person} {q.query}'[:90]
            if diandian_mode:
                done_goals = set(pending_reports) | {r['goal_id'] for r in data.get('diandian_reports',[])}
                planned = [q for q in planned if q.platform != 'xiaohongshu' or q.goal_id not in done_goals]
                if 'xiaohongshu' in platforms and expansion == 0 and not reference:
                    xhs_goals = {q.goal_id for q in planned if q.platform=='xiaohongshu'} | done_goals
                    for goal in goals:
                        selected = goal.get('platforms',{}).get('value') or platforms
                        if 'xiaohongshu' in selected and goal['goal_id'] not in xhs_goals:
                            planned.append(Query(goal_id=goal['goal_id'],platform='xiaohongshu',query='请依据本轮已确认条件检索并给出引用。'))
            if data.get('wechat_challenges') or data.get('platform_reasons', {}).get('wechat') == 'verification_required':
                planned = [q for q in planned if q.platform != 'wechat']
            if not planned and not batch: break
            queries.extend(q.model_dump() for q in planned)
            remaining = {}
            for query in planned:
                remaining[query.platform] = remaining.get(query.platform, 0) + 1
                progress[query.platform] = 'searching'
            save('searching' if planned else 'reading')
            async def search(q):
                if diandian_mode and q.platform == 'xiaohongshu':
                    goal = next(g for g in goals if g['goal_id']==q.goal_id)
                    alternatives = data.get('diandian_query_variants',{}).get(q.goal_id,[])
                    # On a failed planner, never forward steering history, raw
                    # follow-ups, profile preferences or failed model variants.
                    question = (q.query + '。请给出实际使用的来源链接。' if data.get('recovered_interview_query')
                                else workflow_diandian.question_for(request,goal,'；'.join(dict.fromkeys([q.query,*alternatives])),data))
                    async def ask(remaining=remaining):
                        try:
                            async with asyncio.timeout(budget.remaining()):
                                async with profile_lock:
                                    await workflow_diandian.collect(self,row,owner,q.goal_id,question,data)
                        except TimeoutError:
                            workflow_diandian.record_report(data, q.goal_id, question,
                                {'status': 'unavailable', 'reason': 'DIANDIAN_TIMEOUT'})
                        remaining['xiaohongshu'] -= 1
                        if not remaining['xiaohongshu']:
                            workflow_diandian.set_status(data)
                        # A slow channel can complete while other sources are being composed.
                        current = self.store.turn(owner, row['task'], row['id'])
                        if current['claim'] == row['claim'] and current['state'] not in ('completed', 'failed', 'cancelled'):
                            save(current['state'])
                    if q.goal_id not in pending_reports:
                        pending_reports[q.goal_id] = asyncio.create_task(ask())
                    return q,None
                from .official import FACULTY_SCOPE, WORKFLOW_READ_ALL, faculty_direction, institution_domain
                goal = next(g for g in goals if g['goal_id'] == q.goal_id)
                direction = ' + '.join(pair) if pair else faculty_direction(goal)
                faculty_scope = (goal.get('school', {}).get('value'), goal.get('department', {}).get('value'), direction)
                confirmed_domains = set()
                use_directory = q.platform == 'official' and all(isinstance(x, str) and x.strip() for x in faculty_scope)
                if use_directory:
                    for old in history:
                        old_ids = {g['goal_id'] for g in old.get('scope', {}).get('goals', [])
                                   if g.get('school', {}).get('value') == faculty_scope[0]
                                   and g.get('department', {}).get('value') == faculty_scope[1]}
                        confirmed_domains.update(institution_domain(c['url']) for c in old.get('cards', [])
                                                 if c.get('platform') == 'official' and c.get('goal_id') in old_ids)
                direction_token = FACULTY_SCOPE.set((*faculty_scope, confirmed_domains) if use_directory else None)
                token=WORKFLOW_READ_ALL.set(True)
                try:
                    route = nullcontext()
                    if q.platform == 'zhihu':
                        from .zhihu_body import interview_retry
                        retry = None
                        if (expansion == 0 and len(goals) == 1 and not reference and not displayed_queries
                                and not q.source_url and sum(x.platform == 'zhihu' for x in planned) == 1
                                and budget.remaining() >= 12):
                            retry = interview_retry(request.question, goal)
                        route = routing_scope(request.question, [] if refresh_scope or reference else history,
                                              interview_retry=retry)
                    with route:
                        query_text = q.source_url or (q.query if q.platform == 'official' and re.fullmatch(r'https?://\S+', q.query)
                                                      else public_terms(q.query))
                        timeout = 12 if displayed_queries else 45
                        if len(remaining) > 1 or (expansion > 0 and approved):
                            # Don't let a single stalled source use all the time left for
                            # checking its peers or composing facts approved before a
                            # final single-source expansion. Keep 45s on fresh turns.
                            left = budget.remaining()
                            timeout = min(timeout, left - min(18, left / 3))
                        response = await budget.wait(self.execute(
                            InformationQuery(query=query_text, sources=[q.platform]), owner, authoritative=True),
                            timeout=timeout)
                except Exception as error:
                    status[q.platform] = 'unavailable'
                    response = None
                    reason = 'timeout' if isinstance(error, TimeoutError) else 'upstream_unavailable'
                else:
                    reason = next((block.unavailable_reasons[q.platform] for block in response.blocks
                                   if q.platform in block.unavailable_reasons), None)
                    if q.platform == 'wechat' and reason == 'verification_required':
                        remember_wechat_challenges(data, q, response, question=request.question, goal=goal)
                finally:
                    FACULTY_SCOPE.reset(direction_token)
                    WORKFLOW_READ_ALL.reset(token)
                blocked = response is None or any(
                    q.platform in [*block.blocked_sources, *block.busy_sources] for block in response.blocks
                )
                if blocked:
                    failed_sources.add(q.platform)
                    reason = reason or 'upstream_unavailable'
                if reason:
                    reasons = data.setdefault('platform_reasons', {})
                    if reason in ('login_required', 'verification_required'):
                        reasons[q.platform] = reason
                    else:
                        reasons.setdefault(q.platform, reason)
                if response and any(
                    source.platform == q.platform and (
                        source.read_status == 'readable' and source.read_text.strip()
                        or source.read_status == 'excerpt_only' and source.title.strip()
                    )
                    for block in response.blocks for source in block.sources
                ):
                    available_sources.add(q.platform)
                remaining[q.platform] -= 1
                if not remaining[q.platform]:
                    progress[q.platform] = ('completed' if q.platform not in failed_sources else
                                            'partial' if q.platform in available_sources else 'unavailable')
                    save('searching')
                return q,response
            results=await asyncio.gather(*(search(q) for q in planned))
            save('reading')
            for q,response in results:
                if response is None: continue
                for block in response.blocks:
                    for p in [*block.blocked_sources,*block.busy_sources]: status[p]='unavailable'
                    if block.xhs_recovery_task_id:
                        recoveries.append(block.xhs_recovery_task_id)
                        from .api import active_query, normalize
                        # Check against the public keyword sent to the queue, not the
                        # model draft, which may contain private or platform-specific text.
                        keyword = active_query(normalize(public_terms(q.query)))
                        recovery_contexts[block.xhs_recovery_task_id] = {**q.model_dump(), 'query': keyword}
                    for source in block.sources:
                        if displayed_queries and not workflow_displayed.matches(source, displayed_queries[q.query]):
                            continue
                        if q.platform == source.platform == 'wechat' and source.read_status != 'readable':
                            if not q.source_url and not person:
                                candidate_goal = next(g for g in goals if g['goal_id'] == q.goal_id)
                                wechat_leads.remember(data, source, request.question, candidate_goal, previous_leads)
                            continue
                        if source.platform == 'zhihu' and source.read_status == 'excerpt_only':
                            from .zhihu_body import remember_candidate
                            if (q.goal_id, canonical_content_url(source.url)) in previous_leads:
                                continue
                            candidate_goal = next(g for g in goals if g['goal_id'] == q.goal_id)
                            remember_candidate(data, source, request.question, candidate_goal)
                            continue
                        if source.platform == 'xiaohongshu' and source.read_status == 'excerpt_only' and not diandian_mode:
                            note_id = xhs_note_id(source.url)
                            title = source.title.strip()
                            if note_id and title and (q.goal_id, 'note:' + note_id) not in previous_leads:
                                data.setdefault('candidate_goals', {}).setdefault('note:' + note_id, q.goal_id)
                                xhs_candidates.setdefault(note_id, {'title': title[:500],
                                    'url': canonical_note_url(note_id, source.url), 'read_status': 'excerpt_only'})
                            continue
                        if source.read_status!='readable' or not source.read_text.strip(): continue
                        if (person and source.platform == 'official'
                                and not workflow_displayed.matches_person(person, goals[0], source.title, source.read_text)):
                            continue
                        key=(q.goal_id,identity(source.platform,source.url))
                        if key in seen or (*key, source.read_text) in cached_snapshots: continue
                        seen.add(key)
                        doc_id='d'+sha256((q.goal_id+str(key[1])).encode()).hexdigest()[:20]
                        doc=dict(doc_id=doc_id,goal_id=q.goal_id,title=source.title,url=source.url,platform=source.platform,
                            publisher=source.publisher,retrieval_method=source.retrieval_method,invitation=source.invitation.model_dump() if source.invitation else None,wechat_invitation=source.wechat_invitation.model_dump() if source.wechat_invitation else None,body=source.read_text,text_truncated=source.text_truncated,paragraphs=paragraphs(source.read_text),created_at=source.created_at)
                        batch.append(doc)
            if (expansion >= 0 and batch and len(goals) == 1 and 'official' in platforms and not reference
                    and '报名' in request.question and any(doc['platform'] == 'official' for doc in batch)
                    and not must_read_original and not displayed_queries and budget.remaining() > 5):
                try:
                    notice = await asyncio.wait_for(self._read_recovery(
                        row, lambda: registration_notice.related_notice(batch, goals[0], request.question)),
                        timeout=min(8, budget.remaining() - 4))
                except (TimeoutError, OSError):
                    notice = None
                if notice:
                    gid = goals[0]['goal_id']
                    key = (gid, identity('official', notice['url']))
                    if key not in seen and all(doc['url'] != notice['url'] for doc in documents + batch):
                        seen.add(key)
                        batch.insert(0, dict(doc_id='d'+sha256((gid+str(key[1])).encode()).hexdigest()[:20],
                                             goal_id=gid, title=notice['title'], url=notice['url'], platform='official',
                                             publisher='', retrieval_method='official_reader', body=notice['read_text'],
                                             text_truncated=False, paragraphs=paragraphs(notice['read_text']), created_at=''))
            if displayed_queries and expansion == 0:
                # A refreshed profile at the same URL must replace the stale body.
                updated = {doc['doc_id'] for doc in batch}
                documents = [doc for doc in documents if doc['doc_id'] not in updated]
            documents.extend(batch)
            if xhs_candidates:
                read_ids = {xhs_note_id(d['url']) for d in documents if d['platform'] == 'xiaohongshu'}
                data['xiaohongshu_candidates'] = [c for key, c in xhs_candidates.items() if key not in read_ids][:12]
            if must_read_original and len(goals) == 1:
                # The list can be replaced during de-duplication. Keep the
                # already-read bodies available if the next model call stops.
                data['read_documents_for_links'] = documents
            save('assessing')
            for goal in goals:
                same=[d for d in batch if d['goal_id']==goal['goal_id']]
                if (len(goals) == 1 and not reference and not must_read_original
                        and (match := registration_notice.verified_passage(same, goal, request.question))):
                    doc, part = match
                    exact = registration_notice.literal_assessment(doc, part)
                    if exact and validate_assessment(exact, doc, registration_notice.assessment_scope(goal, request.question, doc)):
                        verified_clause = exact
                        approved.append((doc, exact))
                        workflow_synthesis_sources.capture(data, [(doc, exact)])
                        same = [d for d in same if d['platform'] != 'official']
                originals = [doc for doc in same if is_requested_original(doc)]
                # A page the user explicitly asked to inspect is still a useful original
                # when the assessment cannot verify a particular affiliation. Keep its
                # body separate from the claims approved for synthesis. Never assign an
                # unverified page to one of several different goals.
                if len(goals) == 1:
                    retained_originals.update((doc['doc_id'], doc) for doc in originals)
                try:
                    approved.extend(await self._assess_documents(request,goal,same,budget,save,
                        accepted=lambda doc,assessment: workflow_synthesis_sources.capture(data,[(doc,assessment)])))
                except HTTPException as error:
                    if originals and (model.is_response_invalid(error) or model.is_budget_stop(error)):
                        if model.is_budget_stop(error):
                            data['synthesis_budget_stopped'] = True
                            break
                        data['primary_error_code'] = 'SEARCH_MODEL_RESPONSE_INVALID'
                        # The bodies were read successfully. A malformed batch assessment can
                        # leave their original links usable while excluding unchecked claims.
                        retained_originals.update((doc['doc_id'], doc) for doc in originals)
                        for doc in originals[:2]:
                            if budget.remaining() < 5:
                                break
                            try:
                                approved.extend(await self._assess_documents(request,goal,[doc],budget,save,
                                    accepted=lambda document,assessment: workflow_synthesis_sources.capture(data,[(document,assessment)])))
                            except HTTPException as retry_error:
                                if not model.is_response_invalid(retry_error) and not model.is_budget_stop(retry_error):
                                    raise
                    elif approved and model.is_budget_stop(error):
                        break
                    elif (fill_sources or displayed_queries) and approved and model.is_response_invalid(error):
                        data['primary_error_code'] = 'SEARCH_MODEL_RESPONSE_INVALID'
                        break
                    else:
                        raise
            if (not approved and len(goals) == 1 and len(retained_originals) == 1
                    and not data.get('official_exam_rechecked') and not data.get('primary_error_code')
                    and budget.remaining() >= 10 and 'zhihu' in platforms):
                original = next(iter(retained_originals.values()))
                focused = official_exam_scope(goals[0], request.question)
                if focused and original['platform'] == 'official' and not original.get('text_truncated'):
                    data['official_exam_rechecked'] = True
                    try:
                        approved.extend(await self._assess_documents(
                            request, focused, [original], budget, save,
                            accepted=lambda d, a: workflow_synthesis_sources.capture(data, [(d, a)])))
                    except HTTPException as error:
                        if not (model.is_response_invalid(error) or model.is_budget_stop(error)):
                            raise
            if expansion == -1:
                checked = batch if data.get('displayed_people_only') else [doc for doc, _ in approved]
                for doc in checked:
                    progress.setdefault(doc['platform'], 'reused')
                if displayed_queries:
                    # One matching teacher can satisfy the shared goal while other
                    # profiles still need checking. Never widen the displayed list.
                    covered = workflow_displayed.bounded_queries(
                        request.question, goals[0], [doc for doc, _ in approved])
                    displayed_queries = {q: meta for q, meta in displayed_queries.items() if q not in covered}
                    if not displayed_queries or budget.remaining() < 5:
                        break
                    if approved:
                        available_sources.add('official')
                    save('planning')
                    continue
            sufficient={doc['goal_id'] for doc,a in approved if a.satisfies_goal}
            failed_channels=bool(planned) and all(status.get(q.platform)=='unavailable' for q in planned)
            if (expansion == -1 and sufficient == ids and len(goals) == 1
                    and not data.get('displayed_people_only') and budget.remaining() >= 5):
                fill_sources = missing_requested_sources(request.question, platforms, approved)
                if fill_sources:
                    # Limit extra work to one live round. Preserve approved cache
                    # evidence even if the other adapters have no usable material.
                    platforms = fill_sources
                    save('planning')
                    continue
            if recovered_plan or (not batch and failed_channels) or sufficient==ids or budget.remaining()<5:
                break
            save('planning')
        def rank(pair):
            year=re.search(r'20\d{2}',pair[1].time_value)
            return (not is_requested_original(pair[0]),pair[1].read_priority!='high',pair[1].time_basis=='unknown',
                    -int(year[0]) if year else 0,pair[0]['doc_id'])
        approved=list({doc['doc_id']:(doc,a) for doc,a in approved}.values())
        approved.sort(key=rank)
        if any(doc['platform'] == 'zhihu' for doc, _ in approved):
            from .zhihu_body import order_equal_zhihu
            order_equal_zhihu(approved, documents, rank)
        by_id={doc['doc_id']:doc for doc,_ in approved}
        # Bookmarks and follow-ups need the same revision as the visible card.
        # A live read may supersede a cached copy or fail the assessment.
        snapshots = {doc['doc_id']: doc for doc in documents}
        snapshots.update(retained_originals)
        snapshots.update(by_id)
        documents = list(snapshots.values())
        requested_ids = [doc['doc_id'] for doc, _ in approved if is_requested_original(doc)]
        if requested_ids:
            data['requested_original_ids'] = requested_ids

        def verify_composition(composed):
            for block in composed.answer_blocks:
                if block.goal_id not in ids or any(
                    citation.evidence_id not in evidence_ids.get(citation.doc_id, set())
                    or by_id[citation.doc_id]['goal_id'] != block.goal_id
                    for citation in block.citations
                ):
                    raise ValueError('Cite only a provided evidence_id, doc_id and goal_id combination.')
                mentor_answer.check_profile_names(block.text, [by_id[c.doc_id] for c in block.citations])
                visible_text(block.text)

        cards=[Card(doc_id=doc['doc_id'],goal_id=doc['goal_id'],title=doc['title'],url=doc['url'],platform=doc['platform'],publisher=doc['publisher'],retrieval_method=doc.get('retrieval_method'),invitation=doc.get('invitation'),wechat_invitation=doc.get('wechat_invitation'),
                    summary=' '.join(c.text for c in assessment.contributions)[:800],read_text=doc['body'],text_truncated=bool(doc.get('text_truncated'))).model_dump() for doc,assessment in approved]
        for doc_id, doc in retained_originals.items():
            if doc_id not in by_id:
                cards.append(Card(doc_id=doc_id,goal_id=doc['goal_id'],title=doc['title'],url=doc['url'],
                                  platform=doc['platform'],publisher=doc['publisher'],summary='',read_text=doc['body'],
                                  retrieval_method=doc.get('retrieval_method'),text_truncated=bool(doc.get('text_truncated'))).model_dump())
        if retained_originals:
            original_ids = {*retained_originals, *(d['doc_id'] for d,_ in approved if is_requested_original(d))}
            cards.sort(key=lambda card: card['doc_id'] not in original_ids)
        blocks=[]
        if approved:
            save('composing')
            try:
                payload=dict(question=request.question,goals=goals,approved_materials=[dict(doc_id=d['doc_id'],goal_id=d['goal_id'],title=d['title'],platform=d['platform'],evidence=a.model_dump()['evidence'],contributions=a.model_dump()['contributions']) for d,a in approved],
                    coverage_summary={'instructions':'综合各来源有依据的信息并附原文。'+workflow_synthesis_sources.original_instructions(requested_ids)+mentor_answer.instructions(request.question)+registration_notice.date_instructions(request.question)},platform_status={},budget_status={})
                payload['coverage_summary']['instructions'] += workflow_synthesis_sources.candidate_instructions(data)
                payload=workflow_synthesis_sources.fit_composition(payload,model.context_limit('compose',budget),requested_ids)
                evidence_ids={m['doc_id']:{e['evidence_id'] for e in m['evidence']} for m in payload['approved_materials']}
                composed=await model.call('compose',payload,'deepseek-flash' if mentor_answer.instructions(request.question) or len({d['platform'] for d,_ in approved})>1 else request.model_choice,Composition,budget,self.runner,verify_composition)
                if len(approved) == 1 and approved[0][1] is verified_clause:
                    composed = registration_notice.preserve_deadline(request.question, verified_clause, composed)
            except HTTPException as error:
                if model.is_budget_stop(error):
                    data['synthesis_budget_stopped']=True
                elif model.is_response_invalid(error):
                    data['primary_error_code']='SEARCH_MODEL_RESPONSE_INVALID'
                else:
                    raise
                composed=None
            for block in (composed.answer_blocks if composed else []):
                resolved=block.model_dump()
                for citation in resolved['citations']:
                    source=by_id[citation['doc_id']]
                    citation.update(url=source['url'],label=source['title'])
                blocks.append(resolved)
            if composed and len(approved) == 1 and len(payload['approved_materials']) == 1:
                preserve_exam_requirements(request.question, approved[0][0], payload['approved_materials'][0], blocks)
        if not history and len(goals) == 1 and approved and blocks and not requested_ids:
            from .admission_checklist_answer import preserve
            preserve(request.question, goals[0], approved, blocks, data)
        if history and approved and blocks and (
                workflow_fallback.asks_for_materials(request.question) or
                (request.displayed_turn_id and '官网' in request.question)):
            previous = history[-1]
            if request.displayed_turn_id:
                prior = self.store.turn(owner, row['task'], request.displayed_turn_id)
                previous = json.loads(prior['data']) if prior['state'] == 'completed' else {}
            cited_ids = {ref['doc_id'] for b in blocks for ref in b['citations']}
            if not request.displayed_doc_ids or cited_ids.issubset(request.displayed_doc_ids):
                _preserve_application_followup(request.question, previous, approved, blocks)
        for card in cards:
            visible_text(card['summary'])
        data.pop('read_documents_for_links',None)
        data.pop('owner_for_links',None)
        if data.get('wechat_candidates'):
            for doc in documents:
                if doc['platform'] == 'wechat':
                    wechat_leads.remove(data, doc['url'])
            if data.get('wechat_candidates'):
                progress['wechat'] = 'partial'
        if (progress.get('zhihu') == 'completed' and data.get('zhihu_candidates')
                and not any(card['platform'] == 'zhihu' and card.get('read_text') for card in cards)):
            progress['zhihu'] = 'partial'
        data.update(cards=cards,answer_blocks=blocks,displayed_doc_ids=[c['doc_id'] for c in cards[:10]],
            exposed_doc_ids=[c['doc_id'] for c in cards[:10]],queries=queries,assessments=[a.model_dump() for _,a in approved],documents=documents,
            platform_status={**status, **progress},recovery_tasks=recoveries,recovery_contexts=recovery_contexts,can_continue=bool(cards))

        if (not cards and not blocks and history and len(goals) == 1 and set(platforms) == {'official'}
                and not reference and not must_read_original):
            prior_notice = history[-1]
            if request.displayed_turn_id:
                shown_turn = self.store.turn(owner, row['task'], request.displayed_turn_id)
                prior_notice = json.loads(shown_turn['data']) if shown_turn['state'] == 'completed' else {}
            _recover_material_question(prior_notice, goals[0], request, data)

    async def _read_recovery(self, row, read):
        """Stop an in-flight source read when its owner cancels or replaces the claim."""
        def check():
            current = self.store.turn(row['owner'], row['task'], row['id'])
            if current['claim'] != row['claim'] or current['state'] in ('completed', 'failed', 'cancelled'):
                raise HTTPException(409, detail={'code': 'SEARCH_TURN_REPLACED'})

        check()
        pending = asyncio.create_task(read())
        try:
            while not pending.done():
                await asyncio.wait({pending}, timeout=.1)
                check()
            return pending.result()
        finally:
            if not pending.done():
                pending.cancel()
            await asyncio.gather(pending, return_exceptions=True)

    async def retry_wechat(self, owner, task, turn, token):
        """Re-read only the public original from this owner's completed turn."""
        from .api import InformationQuery, verification_article_url
        from .official import WORKFLOW_READ_ALL

        original = self.store.turn(owner, task, turn)
        data = json.loads(original['data'])
        if token in data.get('wechat_retried', []):
            return self.view(original)
        pending = data.get('wechat_challenges', [])
        if not pending or token != pending[0]['token']:
            raise HTTPException(404, detail={'code': 'SEARCH_RECOVERY_NOT_FOUND'})
        version, scope = self.store.scope(owner, task)
        if version != data.get('scope_version'):
            raise HTTPException(409, detail={'code': 'SEARCH_SCOPE_CHANGED'})
        challenge = pending[0]
        url = verification_article_url(challenge['url'])
        goal = next((g for g in scope['goals'] if g['goal_id'] == challenge['goal_id']), None)
        if not url or not goal:
            raise HTTPException(409, detail={'code': 'SEARCH_RECOVERY_NOT_READY'})

        row = self.store.claim_current_recovery(owner, task, turn, original)
        try:
            request = TurnRequest.model_validate_json(row['request'])
            budget = model.Budget(active_seconds=42)
            read_token = WORKFLOW_READ_ALL.set(True)
            try:
                result = await budget.wait(self._read_recovery(row, lambda: self.execute(
                    InformationQuery(query=url, sources=['wechat']), owner, authoritative=True,
                )), timeout=15)
                blocks = result.blocks
            except (TimeoutError, OSError):
                if len(pending) == 1:
                    raise
                blocks = []
            finally:
                WORKFLOW_READ_ALL.reset(read_token)
            source = next((s for block in blocks for s in block.sources
                           if s.platform == 'wechat' and s.read_status == 'readable'
                           and s.read_text.strip() and verification_article_url(s.url) == url
                           and s.read_text.strip() != s.title.strip()), None)
            status = data.setdefault('platform_status', {})
            reasons = data.setdefault('platform_reasons', {})
            if source is None:
                challenge['token'] = uuid4().hex
                if len(pending) > 1:
                    # Offer the next original without fetching it or discarding the failed challenge.
                    pending.append(pending.pop(0))
                    reasons['wechat'] = 'verification_required'
                else:
                    reasons['wechat'] = next((block.unavailable_reasons['wechat'] for block in blocks
                                              if 'wechat' in block.unavailable_reasons), 'upstream_unavailable')
            else:
                doc = direct_wechat.document(goal['goal_id'], url, source)
                did = doc['doc_id']
                if not any(card['doc_id'] == did for card in data.get('cards', [])):
                    from .workflow_source_recovery import provider_problem
                    accepted = []
                    problem = reasons.get('model')
                    if data.get('direct_wechat_url') == url:
                        direct_wechat.attach(data, doc)
                    elif problem not in ('quota_unavailable', 'not_configured'):
                        problem = None
                        try:
                            accepted = await self._assess_documents(request, goal, [doc], budget)
                        except Exception as exc:
                            if model.is_response_invalid(exc) or model.is_budget_stop(exc):
                                problem = 'assessment_unavailable'
                            elif problem := provider_problem(exc):
                                reasons['model'] = problem
                            else:
                                raise
                    if problem:
                        # The exact challenged article was read. Consume this token once
                        # and retain only its public link, never an unassessed answer.
                        data.setdefault('unassessed_wechat_links', []).insert(0, dict(url=url, title=source.title))
                    if accepted:
                        data['documents'] = [d for d in data.get('documents', []) if d['doc_id'] != did]
                        workflow_synthesis_sources.capture(data, accepted)
                        data.setdefault('assessments', []).extend(a.model_dump() for _, a in accepted)
                        data.setdefault('requested_original_ids', []).append(did)
                        await workflow_diandian.integrate(self, request, data)
                pending.pop(0)
                wechat_leads.remove(data, url)
                unassessed = data.get('unassessed_wechat_links')
                status['wechat'] = 'partial' if pending or unassessed or data.get('wechat_candidates') else 'completed'
                if pending:
                    reasons['wechat'] = 'verification_required'
                elif unassessed:
                    reasons['wechat'] = 'assessment_unavailable'
                else:
                    reasons.pop('wechat', None)
            data['wechat_retried'] = [*data.get('wechat_retried', [])[-23:], token]
            self._recovered_page(data)
            self.store.write(owner, task, turn, row['claim'], 'completed', data)
        except BaseException as error:
            self.store.rollback_recovery(row)
            if isinstance(error, (TimeoutError, OSError)):
                raise HTTPException(502, detail={'code': 'SEARCH_SOURCE_TIMEOUT'}) from None
            raise
        return self.view(self.store.turn(owner, task, turn))

    @staticmethod
    def _recovered_page(data):
        """The recovery response displays page one without an intervening page read."""
        displayed = [c['doc_id'] for c in data.get('cards', [])[:10]]
        previous = data.get('exposed_doc_ids', data.get('displayed_doc_ids', []))
        data.update(displayed_doc_ids=displayed, exposed_doc_ids=list(dict.fromkeys(previous + displayed)))
        if displayed:
            data['can_continue'] = True

    async def retry_diandian(self,owner,task,turn):
        row = self.store.turn(owner,task,turn)
        data = json.loads(row['data'])
        if data.get('xhs_search_mode') != 'diandian' or not data.get('diandian_reports') or row['state'] != 'completed':
            raise HTTPException(409,detail={'code':'DIANDIAN_TURN_NOT_ELIGIBLE'})
        pending = [r for r in data['diandian_reports'] if r['status']!='ready']
        if not pending:
            return self.view(row)
        row = self.store.claim_current_recovery(owner,task,turn,row)
        try:
            for report in pending:
                await workflow_diandian.collect(self,row,owner,report['goal_id'],public_terms(report['question']),data,retry=True)
            workflow_diandian.set_status(data)
            if data.get('platform_reasons', {}).get('model') not in ('quota_unavailable', 'not_configured'):
                await workflow_diandian.integrate(self, TurnRequest.model_validate_json(row['request']), data)
            elif data['platform_status'].get('xiaohongshu') == 'completed':
                data['platform_status']['xiaohongshu'] = 'partial'
                data['platform_reasons']['xiaohongshu'] = 'assessment_unavailable'
            self.store.write(owner,task,turn,row['claim'],'completed',data)
        except BaseException:
            self.store.rollback_recovery(row)
            raise
        return self.view(self.store.turn(owner,task,turn))

    async def recover(self,owner,task,turn,identifier):
        from .api import InformationQuery
        from .xhs_queue import evidence_records
        from .topic import identity
        original=self.store.turn(owner,task,turn)
        data=json.loads(original['data'])
        if identifier in data.get('recovered_tasks',[]): return self.view(original)
        context=data.get('recovery_contexts',{}).get(identifier)
        if not self.tasks or identifier not in data.get('recovery_tasks',[]) or not context:
            raise HTTPException(404,detail={'code':'SEARCH_RECOVERY_NOT_FOUND'})
        record=await asyncio.to_thread(self.tasks.get,identifier,owner)
        if not record or record.status not in ('succeeded','partial') or record.error or record.request.keywords != [context['query']]:
            raise HTTPException(409,detail={'code':'SEARCH_RECOVERY_NOT_READY'})
        request=TurnRequest.model_validate_json(original['request'])
        version,scope=self.store.scope(owner,task)
        if version != data.get('scope_version'):
            raise HTTPException(409,detail={'code':'SEARCH_SCOPE_CHANGED'})
        row=self.store.claim_current_recovery(owner,task,turn,original)
        budget=model.Budget(data.get('budget'))
        def save_recovery(state):
            data['budget']=budget.record()
            self.store.write(owner,task,turn,row['claim'],state,data)
        try:
            async def exact(identity_owner,query):
                return evidence_records(record) if identity_owner==owner and query==context['query'] else []
            from .official import WORKFLOW_READ_ALL
            token=WORKFLOW_READ_ALL.set(True)
            try:
                # Recheck the durable claim before launching any source work, and
                # cancel the in-flight reader promptly if the owner cancels it.
                save_recovery('reading')
                if budget.remaining()<=0:
                    raise HTTPException(422,detail={'code':'SEARCH_ACTIVE_BUDGET'})
                try:
                    result=await budget.wait(self._read_recovery(row, lambda: self.execute(
                        InformationQuery(query=context['query'],sources=['xiaohongshu']),
                        owner,authoritative=True,xhs_handler=exact,
                    )),timeout=budget.remaining())
                except TimeoutError:
                    if budget.remaining()<=0:
                        raise HTTPException(422,detail={'code':'SEARCH_ACTIVE_BUDGET'}) from None
                    raise HTTPException(502,detail={'code':'SEARCH_SOURCE_TIMEOUT'}) from None
            finally:WORKFLOW_READ_ALL.reset(token)
            goal=next(g for g in scope['goals'] if g['goal_id']==context['goal_id'])
            docs=[]
            for block in result.blocks:
                for s in block.sources:
                    if s.read_status=='readable' and s.read_text.strip():
                        did='d'+sha256((goal['goal_id']+str(identity(s.platform,s.url))).encode()).hexdigest()[:20]
                        docs.append(dict(doc_id=did,goal_id=goal['goal_id'],title=s.title,url=s.url,platform=s.platform,publisher=s.publisher,retrieval_method=s.retrieval_method,invitation=s.invitation.model_dump() if s.invitation else None,wechat_invitation=s.wechat_invitation.model_dump() if s.wechat_invitation else None,body=s.read_text,text_truncated=s.text_truncated,paragraphs=paragraphs(s.read_text),created_at=s.created_at))
            accepted=False
            if docs:
                accepted_docs=await self._assess_documents(request,goal,docs,budget,save_recovery)
                workflow_synthesis_sources.capture(data,accepted_docs)
                for d,a in accepted_docs:
                    accepted=True
                    card=Card(doc_id=d['doc_id'],goal_id=d['goal_id'],title=d['title'],url=d['url'],platform=d['platform'],publisher=d['publisher'],summary=visible_text(' '.join(c.text for c in a.contributions)),read_text=d['body'],text_truncated=bool(d.get('text_truncated'))).model_dump()
                    data['cards']=[c for c in data.get('cards',[]) if c['doc_id']!=d['doc_id']]+[card]
                    data['documents']=[old for old in data.get('documents',[]) if old['doc_id']!=d['doc_id']]+[d]
            read_note_ids = {xhs_note_id(doc['url']) for doc in docs if doc['platform'] == 'xiaohongshu'}
            if read_note_ids and data.get('xiaohongshu_candidates'):
                data['xiaohongshu_candidates'] = [
                    candidate for candidate in data['xiaohongshu_candidates']
                    if xhs_note_id(candidate['url']) not in read_note_ids
                ]
            data['recovery_tasks']=[i for i in data['recovery_tasks'] if i!=identifier]
            if accepted:
                await workflow_diandian.integrate(self,request,data)
            if accepted and not data['recovery_tasks']:data.get('platform_status',{}).pop('xiaohongshu',None)
            data.setdefault('recovered_tasks',[]).append(identifier)
            self._recovered_page(data)
            data['budget']=budget.record()
            self.store.write(owner,task,turn,row['claim'],'completed',data)
        except BaseException:
            self.store.rollback_recovery(row, budget=budget.record())
            raise
        return self.view(self.store.turn(owner,task,turn))

    async def _plan(self,request,goals,platforms,data,queries,status,expansion,budget):
            from baoyan.web_sources import official_url
            from .official import FACULTY_DIRECTORIES, URL_PATTERN, distinct_policy_query
            explicit_links = explicit_public_links(request.question, platforms)
            direct = [
                query for platform, urls in explicit_links.items()
                for goal in goals
                if not goal.get('platforms', {}).get('value') or platform in goal['platforms']['value']
                for url in urls
                if (query := Query(goal_id=goal['goal_id'], platform=platform,
                                   query='官网原文' if platform == 'official' else '公众号原文',
                                   source_url=url)).model_dump() not in queries
            ]
            planning_platforms = [platform for platform in platforms if platform not in explicit_links]
            if explicit_links and not planning_platforms:
                return direct
            if (data.get('changed_application_school') and expansion == 0
                    and len(goals) == 1 and planning_platforms == ['official']
                    and (policy := workflow_fallback.replacement_policy_queries(goals[0]))):
                return [Query(goal_id=goals[0]['goal_id'], platform='official', query=policy[0])]
            if 'official_recovery_query' in data:
                if expansion != 0:
                    return []
                fallback_queries = [Query(goal_id=goals[0]['goal_id'], platform=platform,
                                          query=data['official_recovery_query'])
                                    for platform in planning_platforms]
                return [*direct, *fallback_queries]
            user_text=request.question+' '+ ' '.join(r['question'] for r in self.store.recent(data['owner_for_links'],request.task_id))
            links={u for u in URL_PATTERN.findall(user_text) if official_url(u)}
            links |= discovered_official_links(data.get('read_documents_for_links', []))
            feedback=await asyncio.to_thread(self.feedback_reader,data['owner_for_links']) if self.feedback_reader and 'wechat' in platforms else {}
            # Keep private feedback out of every non-WeChat planning context, including expansion history.
            groups=([p for p in planning_platforms if p!='wechat'],['wechat']) if feedback else (planning_platforms,)
            plan=QueryPlan(queries=direct)
            for group in groups:
                if not group:continue
                group_goals=[g for g in goals if not g.get('platforms',{}).get('value') or set(g['platforms']['value']) & set(group)]
                if not group_goals:continue
                def validate_group(part):
                    if any(q.platform not in group or q.goal_id not in {g['goal_id'] for g in group_goals} for q in part.queries):
                        raise ValueError('Query crossed isolated source planning boundary')
                    if part.follow_link_candidates and 'official' not in group:
                        raise ValueError('Non-official plan proposed official link reads')
                    if any(url not in links for url in part.follow_link_candidates):
                        raise ValueError('Unverified directory link')
                    for query in part.queries:
                        goal=next(g for g in group_goals if g['goal_id']==query.goal_id)
                        if feedback and group==['wechat']:
                            from .workflow_scope import validate_feedback_query
                            validate_feedback_query(query,goal)
                        if goal.get('platforms',{}).get('value') and query.platform not in goal['platforms']['value']:
                            raise ValueError('Query expanded explicit goal source constraint')
                        if query.source_url and (query.platform!='official' or query.source_url not in links):
                            raise ValueError('Unverified source URL')
                    part.queries = combine_keyword_queries(part.queries, links, data.get('xhs_search_mode') == 'diandian')
                    if data.get('xhs_search_mode')=='diandian':
                        seen_diandian=set()
                        unique=[]
                        for q in part.queries:
                            if q.platform=='xiaohongshu':
                                if q.goal_id in seen_diandian:
                                    # Keep variants only after every check succeeds. A rejected
                                    # attempt must not influence a subsequent valid prompt.
                                    if q.query not in links:
                                        data.setdefault('diandian_query_variants',{}).setdefault(q.goal_id,[]).append(q.query)
                                    continue
                                seen_diandian.add(q.goal_id)
                            unique.append(q)
                        part.queries=unique
                try:
                    part=await model.call('queries',dict(original_question=request.question,goals=group_goals,
                        personal_wechat_feedback=feedback if group==['wechat'] else {},available_platforms=group,verified_directory_links=sorted(links) if 'official' in group else [],
                        platform_capabilities={p:({'interaction':'点点对话问题，请完整表达本轮关注点'} if p=='xiaohongshu' and data.get('xhs_search_mode')=='diandian' else {'boolean_syntax':False,'pagination':'adapter_defined'}) for p in group},
                        verified_aliases=data.get('official_evidence',{}),previous_queries=[q for q in queries if q['platform'] in group],
                        failure_summary={p:status[p] for p in group if p in status},
                        budget_remaining={'may_expand':expansion==0}),request.model_choice,QueryPlan,budget,self.runner,validator=validate_group)
                except HTTPException as error:
                    if direct and model.is_response_invalid(error):
                        status.update({platform: 'unavailable' for platform in group})
                        continue
                    if group!=['wechat'] or not feedback or not plan.queries:raise
                    # An optional feedback-enhanced plan must not discard healthy source plans.
                    status['wechat']='unavailable'
                    continue
                plan.queries.extend(part.queries)
                if 'official' in group:plan.follow_link_candidates.extend(part.follow_link_candidates)
            if direct and expansion == 0 and 'zhihu' in planning_platforms:
                from .workflow_fallback import refined
                existing_zhihu = {query.goal_id for query in plan.queries if query.platform == 'zhihu'}
                for goal in goals:
                    selection = goal.get('platforms', {})
                    if (goal['goal_id'] in existing_zhihu or selection.get('status') != 'explicit'
                            or 'zhihu' not in (selection.get('value') or ())):
                        continue
                    keyword = refined(goal, request.question)[:90]
                    if keyword:
                        plan.queries.append(Query(goal_id=goal['goal_id'], platform='zhihu', query=keyword))
                        # A planner failure does not establish that the actual source is unavailable.
                        status.pop('zhihu', None)
            if any(url not in links for url in plan.follow_link_candidates):
                raise ValueError('Unverified directory link')
            for url in plan.follow_link_candidates:
                for goal in goals:
                    if 'official' in platforms and (not goal.get('platforms',{}).get('value') or 'official' in goal['platforms']['value']):
                        plan.queries.append(Query(goal_id=goal['goal_id'],platform='official',query='官网原文',source_url=url))
            ids={g['goal_id'] for g in goals};pairs=set()
            scoped_queries = []
            for q in plan.queries:
                pair=(q.goal_id,q.platform)
                supplied_link = q.source_url in explicit_links.get(q.platform, ())
                verified_official = q.platform == 'official' and (q.source_url or q.query) in links
                if q.goal_id not in ids or q.platform not in platforms or (pair in pairs and not (supplied_link or verified_official)):
                    raise ValueError('Query routing violated scope')
                if q.source_url and not (supplied_link or verified_official):
                    raise ValueError('Unverified source URL')
                goal=next(g for g in goals if g['goal_id']==q.goal_id)
                if goal.get('platforms',{}).get('value') and q.platform not in goal['platforms']['value']:
                    raise ValueError('Query expanded an explicit per-goal source constraint')
                if verified_official and not supplied_link:
                    school = goal['school'].get('value')
                    department = goal['department'].get('value')
                    if isinstance(school, str) and isinstance(department, str):
                        directory = FACULTY_DIRECTORIES.get((school, department))
                        if directory and urlsplit(q.source_url or q.query).hostname != urlsplit(directory[0]).hostname:
                            continue
                if expansion and q.platform == 'official' and not verified_official and not q.post_filters:
                    prior = [old['query'] for old in queries
                             if (old['goal_id'], old['platform']) == pair
                             and not old.get('source_url') and not old.get('post_filters')]
                    q.query = distinct_policy_query(q.query, prior, workflow_fallback.term(goal, 'school'),
                                                    workflow_fallback.term(goal, 'department'))
                pairs.add(pair)
                scoped_queries.append(q)
            planned=[q for q in scoped_queries if q.model_dump() not in queries and status.get(q.platform)!='unavailable']
            return planned

    def save_card(self,owner,task,turn,identifier):
        from ..xiaohongshu.library.organization import LinkInput,link_data,with_public_body
        row=self.store.turn(owner,task,turn)
        data=json.loads(row['data'])
        if not self.library or not any(c['doc_id']==identifier for c in data.get('cards',[])):
            raise HTTPException(404,detail={'code':'SEARCH_CARD_NOT_FOUND'})
        document=next((d for d in data.get('documents',[]) if d['doc_id']==identifier),None)
        if not document or not document.get('body'):
            raise HTTPException(404,detail={'code':'SEARCH_CARD_BODY_NOT_FOUND'})
        snapshot=link_data(LinkInput(url=document['url'],title=document['title']))
        snapshot=with_public_body(snapshot,document['title'],document['body'],upstream_truncated=bool(document.get('text_truncated')))
        return self.library.capture(owner,snapshot)
