"""Read a university's registration notice explicitly named in a verified department rule."""
import asyncio
from datetime import datetime
import re
from urllib.parse import urljoin, urlsplit

from baoyan.modules.official_notices.discovery import Tree
from baoyan.web_sources import WebError, official_url
from .campus_admissions import registration_when
from .official import YEAR
from . import official_direct as direct

# Only directory roots. Never open URLs quoted by a PDF or re-use a previous result.
_PUBLISHER = '南京大学研究生招生网'
_COLUMN = 'https://yzb.nju.edu.cn/47865/list.htm'
_HOST = urlsplit(_COLUMN).netloc
_TITLE = re.compile(r'南京大学(20\d\d)年报考博士研究生（普通招考类）网上报名须知')
_REFERRAL = re.compile(
    r'普通招考类网上报名具体安排详见“南京大学研究生招生网”(工作通知中|后续公布的|公布的)?'
    r'《(' + _TITLE.pattern + r')》。')
_DATE = r'(20\d\d)年(\d\d?)月(\d\d?)日'
_WINDOW = re.compile(r'(?:\d{1,2}[.．])?时间[：:]网上报名时间为' + _DATE + r'至' + _DATE
                     + r'，截止时间为' + _DATE + r'（星期([一二三四五六日])）(\d\d?):([0-5]\d)。')


def _compact(text):
    return re.sub(r'\s+', '', text)


def department_instruction(title, text):
    if '博士研究生' not in _compact(title) or not _REFERRAL.search(_compact(text)):
        return None
    # The department's paperwork deadline is not the online cutoff. If the
    # university notice is unavailable, retain just the literal instruction.
    matches = [m[0].strip() for m in re.finditer(r'(?m)^普通招考类网上报名[^。]{10,180}。', text)
               if _REFERRAL.fullmatch(_compact(m[0]))]
    return matches[0] if len(matches) == 1 else ''


def referral(source, school, unit, question, query):
    """Do not apply a campus deadline to a different track or an unverified issuer."""
    if (not registration_when(question) or not unit or school != '南京大学'
            or (school, unit) not in direct._ADMISSIONS
            or source.get('platform') != 'official' or source.get('retrieval_method') != 'official_reader'
            or source.get('read_status') != 'readable' or source.get('text_truncated')
            or re.search(r'专项|硕博|直博|直接攻博|推免|寄送|邮寄|在读博士|补录|延期|分校|定向|复试|材料截止', query)):
        return
    origin = direct._ADMISSIONS[school, unit]
    url = official_url(source.get('url', ''))
    heading = _compact(source.get('title', ''))
    text = source.get('read_text', '')
    # A standalone PDF reader may use just the first line of a wrapped heading.
    if (url and urlsplit(url).path.lower().endswith('.pdf') and '招生' not in heading
            and '博士研究生' in heading and _compact(text).startswith(heading)):
        heading = _compact('\n'.join(text.strip().splitlines()[:2]))
    if not (url and url.startswith('https://' + urlsplit(origin).netloc + '/')
            and heading.startswith(school + unit) and '博士研究生' in heading and '招生' in heading
            and not re.search(r'专项|延期|更正|补充|撤回|名单|录取', heading)):
        return
    if not direct.safe_publication_text(text):
        return
    found = _REFERRAL.findall(_compact(text))
    if len(found) != 1:
        return
    _, exact, year = found[0]
    if set(YEAR.findall(heading)) == {year} and not set(YEAR.findall(query)) - {year}:
        return exact


def _tree(raw):
    parsed = Tree()
    parsed.feed(raw.decode('utf-8'))
    parsed.close()
    return parsed


def _class(node, key):
    return node is not None and key in node.attrs.get('class', '').split()


def _issued(tree):
    footers = [node for node in tree.nodes if node.tag == 'div' and node.attrs.get('id') == 'footer'
               and node.parent.tag == 'body']
    if len(footers) != 1:
        return False
    marks = [node for node in tree.nodes if node.tag == 'p' and _class(node, 'copyright')
             and re.search('©|版权所有', node.text())]
    if (len(marks) != 1 or not re.fullmatch('Copyright©20[0-9]{2}Allrightsreserved[.]' + _PUBLISHER + '版权所有',
                                           _compact(marks[0].text()))):
        return False
    mark = marks[0]
    if (not direct._visible(mark) or len(mark.children) != 1 or getattr(mark.children[0], 'tag', '') != 'span'
            or not direct._visible(mark.children[0])):
        return False
    while mark.parent and mark.parent.tag == 'div':
        mark = mark.parent
    return mark is footers[0]


def _link(item, title):
    if not item or not _TITLE.fullmatch(title):
        return
    page, raw = item
    if (page['url'] != _COLUMN or page.get('text_truncated') or page['title'] != '博士最新通知'
            or page.get('_discovery', {}).get('kind') != 'section'):
        return
    tree = _tree(raw)
    if not _issued(tree):
        return
    links = set()
    for node in tree.nodes:
        if node.tag != 'a' or _compact(node.text()) != title or not direct._visible(node):
            continue
        if (_compact(node.attrs.get('title', title)) != title or not _class(node.parent, 'news_title')
                or not _class(node.parent.parent, 'news') or not _class(node.parent.parent.parent, 'news_list')):
            continue
        url = official_url(urljoin(_COLUMN, node.attrs.get('href', '')))
        if url and re.fullmatch(r'https://yzb\.nju\.edu\.cn/[\da-f]+/[\da-f]+/c47865a\d+/page\.htm', url):
            links.add(url)
    if len(links) == 1:
        return links.pop()


def _document(item, url, title):
    if not item:
        return
    page, raw = item
    meta = page.get('_discovery', {})
    if (page['url'] != url or page.get('text_truncated') or _compact(page['title']) != title
            or not meta.get('publication_text') or meta.get('publication_conflict')
            or not direct.safe_publication_text(page['text'])):
        return
    tree = _tree(raw)
    headings = [node for node in tree.nodes if node.tag == 'h1']
    documents = [node for node in tree.nodes if node.attrs.get('pdfsrc')]
    if not _issued(tree) or len(headings) != 1 or len(documents) != 1:
        return
    heading, player = headings[0], documents[0]
    path = player.attrs['pdfsrc']
    if (not direct._visible(heading) or _compact(heading.text()) != title or not _class(heading.parent, 'article')
            or player.tag != 'span' or not _class(player, 'wp_pdf_player') or not direct._visible(player)
            or player.parent.tag != 'p' or not _class(player.parent.parent, 'wp_articlecontent')
            or not re.fullmatch(r'/_upload/article/files/[\w/-]+\.pdf', path)
            or '[PDF附件](' + path + ')' not in page['text']):
        return
    parent = player.parent.parent
    while parent.parent and parent is not heading.parent and parent.tag == 'div':
        parent = parent.parent
    if parent is not heading.parent:
        return
    return page, urljoin(url, path)


def timing(title, text):
    """The explicit deadline must repeat the end date and name the right weekday."""
    issue = _TITLE.fullmatch(_compact(title))
    if not issue:
        return None
    compact = _compact(text)
    # _rules_pdf prepends the article heading. The PDF must start with its
    # own heading too, not just cite this notice later in an unrelated file.
    document = compact.removeprefix(issue[0])
    if (not re.match(r'(?:第1页共\d+页){0,2}' + re.escape(issue[0]), document)
            or len(re.findall('网上报名时间为', compact)) != 1
            or re.search('延期|延长报名|暂停报名|作废|更正通知|另行报名',
                         compact.replace('历史报名信息将自动作废', ''))):
        return ''
    # Return the literal PDF slice with line breaks, never a reconstructed date.
    statements = list(re.finditer(r'(?m)^[ \t]*\d+[.．]\s*时间[：:][^。]{10,180}。', text))
    matches = [(m[0].strip(), dates) for m in statements if (dates := _WINDOW.fullmatch(_compact(m[0])))]
    if len(matches) != 1:
        return ''
    part, dates = matches[0]
    try:
        start = datetime(*map(int, dates.group(1, 2, 3)))
        end = datetime(*map(int, dates.group(4, 5, 6)))
        cutoff = datetime(*map(int, dates.group(7, 8, 9, 11, 12)))
    except ValueError:
        return ''
    if (not int(issue[1]) - 1 <= start.year <= end.year <= int(issue[1]) or start > end
            or end.date() != cutoff.date() or '一二三四五六日'[end.weekday()] != dates[10]):
        return ''
    return part


async def supplement(sources, school, unit, question, query):
    """One directory, one matching official post, one inline PDF. Keep the article URL."""
    wanted = {name for source in sources if (name := referral(source, school, unit, question, query))}
    if len(wanted) != 1:
        return
    title = wanted.pop()
    try:
        root = await asyncio.to_thread(direct._html, _COLUMN)
        if not (url := _link(root, title)):
            return
        item = await asyncio.to_thread(direct._html, url)
        if not (document := _document(item, url, title)):
            return
        record = await asyncio.to_thread(direct._rules_pdf, document[0], title, document[1])
        if not record or not (excerpt := timing(title, record['text'])):
            return
        return dict(platform='official', url=url, title=title, read_text=record['text'], excerpt=excerpt,
                    read_status='readable', retrieval_method='official_reader', text_truncated=False)
    except (WebError, ValueError, OSError, RecursionError):
        return


async def related_notice(batch, goal, question):
    from .workflow_fallback import term
    from .workflow_source_recovery import _reading_question

    ask = _reading_question(question)
    if not registration_when(ask) or re.search('只看原文|只看学院|仅看学院|仅依据|仅根据|不联网|不要联网', question):
        return
    school, unit = term(goal, 'school'), term(goal, 'department')
    if not school or not unit or term(goal, 'exclusions'):
        return
    query = ' '.join([question, *(term(goal, key) for key in ('stage', 'content', 'focus', 'time_range', 'direction'))])
    sources = [dict(doc, read_status='readable', read_text=doc['body']) for doc in batch
               if doc['platform'] == 'official' and doc.get('retrieval_method') == 'official_reader']
    if sources and not any(timing(s['title'], s['read_text']) for s in sources):
        return await supplement(sources, school, unit, ask, query)


def date_instructions(question):
    from .workflow_source_recovery import _reading_question

    if re.search('寄|快递', question) and re.search('时间|哪天|几号|截止|什么时候', question):
        return ('先引用纸质材料寄送期限原文，区分寄出和送达，写明判定依据。'
                '原文明确包含截止当天时，保留“含当日”或“含具体日期”，不得省略或自行推定。')
    if registration_when(_reading_question(question)):
        return '问报名时间时，优先引用相应批次网上报名须知的原文和截止时间，区分网报、证明与寄送期限。'
    return ''


def preserve_deadline(question, exact, composed):
    """Keep the verified mailing clause if a paraphrase dropped its inclusive date."""
    from .workflow_models import Composition
    from .workflow_source_recovery import _POSTAL

    if not _POSTAL.fullmatch(question.strip()):
        return composed
    part = exact.contributions[0].text
    inclusion = re.search(r'[（(]含(?:当日|当天|(?:20\d{2}年)?\d{1,2}月\d{1,2}日)[，,）)]', _compact(part))
    if not inclusion or any(inclusion[0][1:-1] in _compact(b.text) for b in composed.answer_blocks):
        return composed
    return Composition(answer_blocks=[dict(
        goal_id=exact.goal_id, text=''.join(part.splitlines()),
        citations=[dict(doc_id=exact.doc_id, evidence_id=e.evidence_id) for e in exact.evidence])])


def intake_year(goal, question):
    from .workflow_fallback import term
    text = _compact(question + term(goal, 'content') + term(goal, 'stage'))
    years = set(re.findall(r'(20\d\d)年?(?:学术学位|专业学位)?博士(?:研究生)?(?:招生|报考|报名|申请)', text))
    if len(years) != 1 or re.search('推免|推荐免试|直博|硕士|专项|复试|硕博连读|夏令营', text):
        return ''
    year = years.pop()
    return year if set(YEAR.findall(text + term(goal, 'time_range'))) == {year} else ''


def mismatched_title(title, year):
    heading = _compact(title)
    return bool(year and (set(YEAR.findall(heading)) - {year}
                          or re.search('推免|推荐免试|硕士招生|复试通知|专项|硕博连读|直接攻博', heading)))


def explicit_deadline(goal, question):
    from .workflow_fallback import term
    from .workflow_source_recovery import _reading_question

    year = intake_year(goal, question)
    if not year or goal['content']['status'] != 'explicit' or not registration_when(_reading_question(question)):
        return False
    return bool(re.search(year + r'年?博士(?:研究生)?招生[，,]?(?:网上)?(?:什么时候截止报名|报名截止时间|报名什么时候截止)[？?。]?$',
                          _compact(question))
                and re.fullmatch(year + r'年?博士(?:研究生)?招生(?:网上)?报名截止(?:日期|时间)',
                                 _compact(term(goal, 'content'))))


def assessment_scope(goal, question, doc):
    """An intake explicitly named in the verified title may open in the preceding year."""
    from .workflow_fallback import term
    year = intake_year(goal, question)
    if (year and re.fullmatch(year + r'年?(?:度?(?:学术学位|专业学位)?博士(?:研究生)?(?:招生|申请|报名))?',
                              _compact(term(goal, 'time_range')))
            and set(YEAR.findall(_compact(doc['title']))) == {year}
            and not re.search('发布|公布|期间|仅限|自然年|发生|年内|年中|年初|年底', question)):
        return dict(goal, time_range={})
    return goal


def verified_passage(batch, goal, question):
    """Bind an exact clause to a verified department referral and a single intake."""
    from .workflow_source_recovery import (_reading_question, _LETTER, _POSTAL, _postal_item,
                                           literal_summary, _displayable, _excerpt, term)

    ask = _reading_question(question)
    mail = _POSTAL.fullmatch(question) or _LETTER.fullmatch(question)
    if not (registration_when(ask) or mail) or term(goal, 'exclusions') or term(goal, 'direction'):
        return
    query = ' '.join([question, *(term(goal, k) for k in ('content', 'stage', 'focus', 'time_range'))])
    if mail:
        query = query.replace('寄送', '').replace('邮寄', '').replace('材料截止', '材料')
    if re.search('硕士|专项|直博|仅依据|仅根据|不联网|只看学院|仅看学院|只看原文', query):
        return
    school, unit = term(goal, 'school'), term(goal, 'department')
    official = [doc for doc in batch if doc['platform'] == 'official' and not doc.get('text_truncated')
                and doc.get('retrieval_method') == 'official_reader']
    pairs = []
    for doc in official:
        source = dict(doc, read_status='readable', read_text=doc['body'])
        title = referral(source, school, unit, '报名时间' if mail else ask, query)
        if not title:
            continue
        if mail:
            if '招生' not in source['title']:
                source['title'] = ''.join(source['read_text'].splitlines()[:2])
            summary = literal_summary(source, ask, query, _excerpt(source, ask, query), _displayable)
            part = _postal_item(summary, doc['body'], question)
            if part and part in doc['body']:
                pairs.append((doc, part))
        else:
            for campus in official:
                if (urlsplit(campus['url']).hostname == _HOST and _compact(campus['title']) == title
                        and (part := timing(title, campus['body']))):
                    pairs.append((campus, part))
    unique = {(doc['url'], _compact(doc['body']), _compact(part)): (doc, part) for doc, part in pairs}
    if len(unique) == 1:
        return next(iter(unique.values()))


def literal_assessment(doc, part):
    """Preserve original paragraph IDs, including a deadline split by PDF wrapping."""
    from .workflow_models import Assessment

    clauses = [line.strip() for line in part.splitlines() if line.strip()]
    evidence = []
    for paragraph in doc['paragraphs']:
        if clauses and clauses[0] in paragraph['text']:
            evidence.append(dict(evidence_id='r'+str(len(evidence)+1), paragraph_id=paragraph['paragraph_id'],
                                 quote=clauses.pop(0)))
    if clauses or not evidence or len(evidence) > 12 or len(part) > 800:
        return
    return Assessment(doc_id=doc['doc_id'], goal_id=doc['goal_id'], decision='keep',
                      hard_match={k: 'match' for k in ('school', 'department', 'stage', 'content')},
                      time_basis='unknown', source_type='official', coverage='partial', read_priority='high',
                      satisfies_goal=True, evidence=evidence,
                      contributions=[dict(text=part, evidence_ids=[e['evidence_id'] for e in evidence])])
