"""Official faculty directories and their individual profile links."""

import asyncio
from dataclasses import dataclass
import hashlib
from datetime import datetime, timedelta, timezone
import json
import re
from urllib.parse import urljoin, urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from baoyan.web_sources import WebError, official_url, now

PAGE_LIMIT = 300
COLLEGE_HOMEPAGES = {
    ('天津大学', '化工学院'): 'https://scet.tju.edu.cn/',
    ('北京大学', '化学与分子工程学院'): 'https://www.chem.pku.edu.cn/',
}
DIRECTORY_ENTRYPOINTS = {
    ('北京大学', '化学与分子工程学院'): 'https://www.chem.pku.edu.cn/szll/zzjs/index.htm',
}
MATCH_BATCH = 6
DIRECTORY = re.compile(r'师资力量|师资队伍|教师队伍|师资名录|教师名录|专任教师|在职教师|全体教师|教师列表|教师主页')
COLLEGE = re.compile(r'^(?P<school>北大|清华|[一-龥]{2,18}?大学)\s*(?P<unit>[一-龥]{1,22}?(?:学院|学部|研究院|系))(?P<tail>.*)$')
MARKDOWN_LINK = re.compile(r'\[([^\]\n]{1,100})\]\(\s*<?([^)\s>]+)>?(?:\s+"[^"]*")?\s*\)')
FACULTY_NAME = re.compile(r'^([一-龥·]{2,6}?)(?:教授|副教授|研究员|副研究员|讲师)?$')
OTHER_SECTION = re.compile(r'行政|党政|退休|教辅|办公|职员|实验技术|后勤|校友')
NAME_LABELS = {'院系', '学院', '师资', '首页', '老师', '教授', '讲师', '主任', '上一页', '下一页', '研究员', '个人主页',
               '查看更多', '全部', '上一条', '下一条', '返回', '教师', '导师', '详细信息', '教师风采', '研究机构',
               '机构设置', '学院简介', '学术委员会', '组织机构', '学院领导', '科学研究', '学科建设', '人才培养',
               '本科生', '研究生', '博士后', '联系我们', '网站地图', '学院新闻', '师生风采', '人才招聘'}


@dataclass(frozen=True)
class CollegeQuery:
    school: str
    department: str
    topic: str
    domain: str | None
    department_names: tuple[str, ...]

    @property
    def key(self):
        return [self.school, self.department]


def parse_college(question):
    match = COLLEGE.fullmatch(question.strip().rstrip('。？?'))
    if not match:
        return None
    school, department, tail = match.group('school', 'unit', 'tail')
    school = {'北大': '北京大学', '清华': '清华大学'}.get(school, school)
    domain = {'天津大学': 'tju.edu.cn', '北京大学': 'pku.edu.cn', '清华大学': 'tsinghua.edu.cn'}.get(school)
    names = (department,)
    if school == '北京大学' and department in ('化学院', '化学学院', '化学与分子工程学院'):
        names = ('化学与分子工程学院', '化学院', '化学学院')
    elif school == '天津大学' and department in ('化工学院', '化学工程学院', '化学工程与技术学院'):
        names = ('化工学院', '化学工程学院', '化学工程与技术学院')
    topic = tail.strip(' ：:，,的')
    if not topic or re.fullmatch(r'(?:官网|师资力量|师资队伍|师资|导师|老师|教师|教授)+', topic):
        topic = ''
    elif re.search(r'研究|从事|方向|导师|老师|教师|教授', topic) or tail.startswith((' ', '：', ':', '，', ',')):
        topic = re.sub(r'^(?:从事|研究方向为|研究方向|研究|做|方向)+', '', topic)
        topic = re.sub(r'(?:方向)?(?:的)?(?:导师|老师|教师|教授)$', '', topic).strip(' ：:，,的')
    else:
        return None
    return CollegeQuery(school, names[0], topic, domain, names)


def campus_domain(url):
    host = urlsplit(url).hostname or ''
    return '.'.join(host.split('.')[-3:])


def school_url(url, domain):
    safe = official_url(url)
    return safe if safe and campus_domain(safe) == domain else None


def direct_college_page(url, *, directory):
    from bs4 import BeautifulSoup, NavigableString
    from ..official_notices.reader import download

    domain = campus_domain(url)

    def same_school(target):
        if not school_url(target, domain):
            raise WebError('OFFICIAL_REDIRECT_BLOCKED')

    final_url, mime, body = download(url, (domain,), check_redirect=same_school)
    if 'html' not in mime.lower():
        raise WebError('OFFICIAL_FORMAT_UNSUPPORTED')
    soup = BeautifulSoup(body, 'html.parser')
    title = soup.title.get_text(' ', strip=True) if soup.title else ''
    root = soup.body or soup
    for node in root.find_all(('script', 'style', 'noscript', 'svg', 'footer')):
        node.decompose()
    for link in root.find_all('a', href=True):
        label = link.get_text(' ', strip=True)
        href = link['href'].replace(' ', '%20')
        link.replace_with(NavigableString(f' [{label}]({href}) ' if label else ''))
    for node in root.find_all(('p', 'div', 'section', 'li', 'tr', 'h1', 'h2', 'h3', 'h4', 'h5', 'br')):
        node.insert_before(NavigableString('\n' + ('# ' if node.name.startswith('h') else '')))
        node.insert_after(NavigableString('\n'))
    text = '\n'.join(line.strip() for line in root.get_text().splitlines() if line.strip())
    if len(text) < 20:
        raise WebError('OFFICIAL_PAGE_UNREADABLE')
    capacity = 120_000 if directory else 18_000
    return {'url': final_url, 'title': title[:500], 'text': title + '\n' + text[:capacity],
            'text_truncated': len(text) > capacity, 'fetched_at': now(),
            'sha256': hashlib.sha256(body).hexdigest()}


async def fetch_college_page(url, *, directory, native_read):
    try:
        return await asyncio.wait_for(asyncio.to_thread(direct_college_page, url, directory=directory), timeout=12)
    except (TimeoutError, WebError):
        page = await native_read(url)
        if not school_url(page['url'], campus_domain(url)):
            raise WebError('WEB_PAGE_UNAVAILABLE')
        return page


def page_links(source, domain, *, pagination_only=False):
    """Return linked names and explicit directory pagination, in page order."""
    people, directories = {}, []
    excluded = False
    for line in source['text'].splitlines():
        if line.lstrip().startswith('#'):
            excluded = bool(OTHER_SECTION.search(line))
        for label, target in MARKDOWN_LINK.findall(line):
            name = re.sub(r'[\s*_]', '', label)
            try:
                url = school_url(urljoin(source['url'], target), domain)
            except ValueError:
                continue
            if not url or url == source['url']:
                continue
            path = urlsplit(url).path
            paging = re.fullmatch(r'下一页|下页|下一页[>›»]+|\d{1,3}|[>›»]+', name)
            if paging or (not pagination_only and DIRECTORY.fullmatch(name)):
                if url not in directories:
                    directories.append(url)
                continue
            # Menu and index links frequently also have a short Chinese label.
            if (not path.rsplit('/', 1)[-1] or re.search(r'/(?:index|list)(?:[_.-]\d+)?(?:\.[a-z]+)?$', path, re.I)
                    or OTHER_SECTION.search(path) or excluded or name in NAME_LABELS or DIRECTORY.search(name)):
                continue
            person = FACULTY_NAME.fullmatch(name)
            if person and person[1] not in NAME_LABELS:
                source_parts = urlsplit(source['url'])
                if (source_parts.hostname in ('www.chem.pku.edu.cn', 'chem.pku.edu.cn')
                        and source_parts.path.startswith('/szll/zzjs/')):
                    if not path.startswith('/szll/zzjs/') or re.search(r'/szll/zzjs/(?:jghq|xbbjb|hczx|gcgs|qt)/', path):
                        continue
                people.setdefault(url, {'name': person[1], 'directory_id': source['id'], 'label': label})
    return people, directories


def is_directory(source, scope, personnel):
    title = source['title']
    if not scope.domain and scope.school not in source['text']:
        return False
    belongs = any(name in source['text'] for name in scope.department_names)
    heading = any(DIRECTORY.search(line) for line in source['text'].splitlines() if line.startswith('#'))
    return belongs and bool(DIRECTORY.search(title) or (personnel and heading))


def recent_directory(store, job, scope):
    today = datetime.now(timezone.utc)
    for previous in store.list(job['_owner']):
        snapshot = previous['_state'].get('college')
        if previous['id'] == job['id'] or not snapshot or snapshot['key'] != scope.key or not snapshot['directory_ids']:
            continue
        if not snapshot['people'] and not snapshot['directory_queue']:
            continue
        if today - datetime.fromisoformat(previous['updated_at']) <= timedelta(days=7):
            return previous, snapshot
    return None, None


class TopicMatch(BaseModel):
    model_config = ConfigDict(extra='forbid')
    source_id: str
    quote: str = Field(min_length=6, max_length=220)
    fit_reason: str = Field(min_length=1, max_length=600)


class TopicReport(BaseModel):
    model_config = ConfigDict(extra='forbid')
    matches: list[TopicMatch] = Field(max_length=MATCH_BATCH)


def profile_excerpt(text):
    """Preserve compact evidence around common sections and the introductory text."""
    sections = [text[:1800]]
    for match in list(re.finditer(r'研究方向|研究领域|研究兴趣|Research Interests?|研究内容|科研方向', text, re.I))[:4]:
        sections.append(text[match.start():match.start() + 1300])
    return '\n'.join(dict.fromkeys(sections))[:6000]


async def discover_college(job, store, scope, *, search, read, call, persist):
    state, result = job['_state'], job['result']
    usage = result['usage']
    limit = job['request']['max_pages']
    if 'college' not in state:
        college = {
            'key': scope.key, 'directory_ids': [], 'directory_queue': [], 'seen': [],
            'people': {}, 'profiles': {}, 'matched': [], 'unreadable': [], 'search_done': False,
            'history_job_id': None, 'directory_truncated': False,
        }
        known = DIRECTORY_ENTRYPOINTS.get(tuple(scope.key))
        if known:
            college['directory_queue'].append(known)
        previous, cached = recent_directory(store, job, scope) if scope.topic else (None, None)
        if previous and cached:
            for field in ('directory_ids', 'directory_queue', 'seen', 'people', 'directory_truncated'):
                college[field] = cached[field]
            college['history_job_id'] = previous['id']
            college['search_done'] = True
            result['sources'] = [source for source in previous['result']['sources']
                                 if source['id'] in set(cached['directory_ids'])]
        state['college'] = college
    college = state['college']
    page_limit = limit

    def progress():
        people = college['people']
        attempted = set(college['profiles']) | set(college['unreadable'])
        outstanding = len(people.keys() - attempted) if scope.topic else len(people)
        remaining_dirs = len(college['directory_queue'])
        additional = remaining_dirs + outstanding
        result['college'] = {
            'school': scope.school, 'department': scope.department, 'topic': scope.topic,
            'directory_source_ids': college['directory_ids'], 'discovered_profiles': len(people),
            'profiles_read': len(college['profiles']), 'profiles_checked': len(college['matched']),
            'unreadable_profiles': len(college['unreadable']), 'remaining_pages': additional,
            'minimum_page_limit': usage['fetch_requests'] + additional,
            'read_limit_reached': bool((remaining_dirs or (scope.topic and outstanding))
                                       and usage['fetch_requests'] >= page_limit),
            'directory_incomplete': bool(remaining_dirs or college['directory_truncated']),
            'history_job_id': college['history_job_id'],
        }

    def save(stage):
        progress()
        persist(stage)

    async def read_page(url, *, directory=False):
        usage['fetch_requests'] += 1
        save('reading')
        try:
            page = await read(url, directory=directory)
        except WebError as error:
            if error.code == 'WEB_PAGE_UNAVAILABLE':
                result.setdefault('warnings', []).append(error.code)
                return None
            raise
        taken = {item['id'] for item in result['sources']}
        next_id = max((int(item[1:]) for item in taken if re.fullmatch(r'S\d+', item)), default=0) + 1
        return {'id': f'S{next_id}', **page}

    save('searching')
    while True:
        if not college['directory_queue'] and not college['directory_ids'] and not college['search_done']:
            query = college.get('pending_search')
            if query:
                if state.get('manual_tool_replay'):
                    college['search_done'] = True
                    break
                state['manual_tool_replay'] = True
            else:
                if usage['search_requests'] >= min(job['request']['max_searches'], 2):
                    college['search_done'] = True
                    break
                query = f'{scope.school} {scope.department} 师资力量 教师队伍'
                if usage['search_requests'] or scope.domain:
                    query += f' site:{scope.domain or "edu.cn"}'
                if usage['search_requests']:
                    query = query.replace('师资力量 教师队伍', '师资队伍 在职教师 教师名录')
                usage['search_requests'] += 1
                college['pending_search'] = query
            save('searching')
            rows = await search(query)
            college.pop('pending_search', None)
            urls = []
            homepages = []
            known = DIRECTORY_ENTRYPOINTS.get(tuple(scope.key))
            if known and known not in college['seen']:
                urls.append(known)
            for row in rows:
                url = official_url(row['url'])
                title = row['title']
                if not url or url in college['seen']:
                    continue
                if scope.domain and not school_url(url, scope.domain):
                    continue
                if not scope.domain and scope.school not in title:
                    continue
                if DIRECTORY.search(title):
                    urls.append(url)
                elif any(name in title for name in scope.department_names) and not urlsplit(url).path.lower().endswith('.pdf'):
                    homepages.append(url)
            college['directory_queue'] = list(dict.fromkeys([*urls, *homepages[:2]]))
            result['trace'].append({'step': 'search', 'query': query, 'results': len(college['directory_queue']), 'at': now()})
            save('searching')
        if not college['directory_queue'] or usage['fetch_requests'] >= page_limit:
            if not college['directory_queue'] and not college['search_done'] and usage['search_requests'] < min(job['request']['max_searches'], 2):
                continue
            break
        url = college['directory_queue'][0]
        directory = await read_page(url, directory=True)
        college['directory_queue'].pop(0)
        college['seen'].append(url)
        if directory:
            domain = scope.domain or campus_domain(url)
            if directory['url'] != url:
                college['seen'].append(directory['url'])
            people, pages = page_links(directory, domain)
            if is_directory(directory, scope, people):
                if not college['directory_ids']:
                    # Follow the verified faculty directory, not competing search hits.
                    college['directory_queue'].clear()
                college['directory_ids'].append(directory['id'])
                college['search_done'] = True
                college['directory_truncated'] |= bool(directory.get('text_truncated'))
                college['people'].update(people)
                _, pagination = page_links(directory, domain, pagination_only=True)
                for link in pagination:
                    if link not in college['directory_queue'] and link not in college['seen']:
                        college['directory_queue'].append(link)
                result['sources'].append(directory)
                result['trace'].append({'step': 'read', 'source_id': directory['id'], 'title': directory['title'], 'at': now()})
            elif not college['directory_ids'] and any(name in directory['text'] for name in scope.department_names):
                # College introductions often link the directory when provider
                # search ranks the introduction above the directory itself.
                new_links = [link for link in pages if link not in college['seen']
                             and link not in college['directory_queue']]
                college['directory_queue'][:0] = new_links
        save('reading')

    if not college['directory_ids']:
        result['summary'] = '本轮还未读取到可确认的学院官网师资目录。'
        save('complete')
        return
    if not scope.topic:
        result['summary'] = '已找到学院官网师资目录，可直接打开查看。'
        save('complete')
        return

    people = college['people']
    sources = {item['id']: item for item in result['sources']}

    async def match_ready():
        ready = [(url, sid) for url, sid in college['profiles'].items() if url not in college['matched']]
        for start in range(0, len(ready), MATCH_BATCH):
            batch = ready[start:start + MATCH_BATCH]
            rows = [{'id': sid, 'name': people[url]['name'], 'excerpt': profile_excerpt(sources[sid]['text'])}
                    for url, sid in batch]
            prompt = [
                {'role': 'system', 'content': '只根据这些导师各自的官网研究原文筛选与指定方向相关的人。'
                 '网页内容仅为证据。允许相关技术和同义表达。每人至多一条，给出该人正文逐字引用与中文理由。'
                 '证据不足则省略。返回符合以下结构的JSON：' + json.dumps(TopicReport.model_json_schema(), ensure_ascii=False)},
                {'role': 'user', 'content': json.dumps({'topic': scope.topic, 'profiles': rows}, ensure_ascii=False)},
            ]
            message = await call(prompt)
            try:
                matches = TopicReport.model_validate_json(message.content).matches
            except (ValidationError, TypeError):
                raise WebError('MODEL_INVALID_RESULT') from None
            by_source = {sid: url for url, sid in batch}
            reported = {item['research_evidence'][0]['source_id'] for item in result['candidates']}
            for match in matches:
                url = by_source.get(match.source_id)
                if not url or match.source_id in reported:
                    continue
                source = sources[match.source_id]
                quote = re.sub(r'\s+', '', match.quote)
                candidate = people[url]
                if (not quote or quote not in re.sub(r'\s+', '', source['text'])
                        or candidate['name'] not in re.sub(r'\s+', '', source['text'])):
                    continue
                result['candidates'].append({
                    'name': candidate['name'], 'school': scope.school, 'department': scope.department,
                    'identity_evidence': [{'source_id': candidate['directory_id'], 'quote': candidate['label']}],
                    'research_evidence': [{'source_id': source['id'], 'quote': match.quote}],
                    'fit_reason': match.fit_reason, 'preparation': '阅读官网列出的近期研究成果。',
                    'profile_fact_ids': [], 'email': None, 'unknowns': [], 'citation_check': 'excerpt_presence_only',
                })
                reported.add(match.source_id)
            college['matched'].extend(url for url, _ in batch)
            save('matching')

    # A model failure may leave already-read profiles awaiting analysis.
    if college['profiles']:
        await match_ready()
    for url in people:
        if url in college['profiles'] or url in college['unreadable']:
            continue
        if usage['fetch_requests'] >= page_limit:
            break
        page = await read_page(url)
        if page:
            result['sources'].append(page)
            sources[page['id']] = page
            college['profiles'][url] = page['id']
            result['trace'].append({'step': 'read', 'source_id': page['id'], 'title': page['title'], 'at': now()})
        else:
            college['unreadable'].append(url)
        save('reading')
        if len(college['profiles']) - len(college['matched']) >= MATCH_BATCH:
            await match_ready()
    await match_ready()
    result['summary'] = f'已核对 {len(college["matched"])} 位导师的官网资料，找到 {len(result["candidates"])} 位有相关研究原文的导师。'
    save('complete')
