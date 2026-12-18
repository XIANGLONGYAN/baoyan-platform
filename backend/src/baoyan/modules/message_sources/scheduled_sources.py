"""Collect keyword matches through the configured source clients."""
from concurrent.futures import ThreadPoolExecutor
from functools import partial
import ipaddress
import json
import logging
import os
from pathlib import Path
import re
from threading import Lock
from urllib.parse import urlsplit

from baoyan.web_sources import DEFAULT_DOMAINS, NativeSettings, NativeWeb, WebError, official_url
from ..information_search.api import compact, matches_follow_terms, source_url
from ..information_search.school_names import SCHOOL_NAMES
from ..information_search.topic import identity
from ..official_notices.store import NoticeStore
from ..zhihu.connector import ZhihuSearch, ZhihuSearchError
from .scheduled import XHS_PEERS, dispatch, xhs_unavailable


def public_web(value):
    try:
        parts = urlsplit(value)
        host = parts.hostname
        if not host or '.' not in host or parts.username or parts.password or parts.scheme not in ('http', 'https'):
            return False
        if parts.port not in (None, 80, 443):
            return False
        excluded = (*DEFAULT_DOMAINS,'edu','edu.hk','edu.tw','ac.uk','ac.jp','mp.weixin.qq.com','xiaohongshu.com','xhslink.com','xhslink.cn','zhihu.com','localhost','local','internal','test','invalid')
        if official_url(value, excluded):
            return False
        try:
            ipaddress.ip_address(host)
            return False
        except ValueError:
            return True
    except (ValueError, TypeError):
        return False


def _note_url(ref):
    """Keep signed note links, resolving a short link only from its own navigation."""
    from ..information_search.diandian import citation_url

    def link(key):
        value = ref.get(key)
        if not isinstance(value, str) or re.search(r'[\s\\\x00-\x1f]', value):
            return ''
        return citation_url(value)

    url, landed = link('url'), link('canonical_url')
    if not url or (ref.get('canonical_url') and not landed):
        return ''
    if urlsplit(url).netloc in {'xhslink.com', 'www.xhslink.com', 'xhslink.cn'}:
        url = landed
    for candidate in (url, landed or url):
        parsed = urlsplit(candidate)
        if (parsed.netloc not in ('www.xiaohongshu.com', 'xiaohongshu.com')
                or not re.fullmatch(r'/(?:explore|discovery/item|search_result)/[0-9a-f]{24}/?', parsed.path)):
            return ''
    if landed and urlsplit(url).path.rstrip('/')[-24:] != urlsplit(landed).path.rstrip('/')[-24:]:
        return ''
    return url


async def _scheduled_notes(response):
    """A directly relevant title is enough for delivery, never for a body claim."""
    from ..information_search import diandian
    from ..information_search.api import Source

    refs = {}
    for ref in response.get('references') or []:
        if not isinstance(ref, dict) or not isinstance(ref.get('title'), str):
            continue
        title, url = ref['title'].strip(), _note_url(ref)
        if not title or len(title) > 500 or not url:
            continue
        body = ref.get('read_text')
        if url not in refs or (isinstance(body, str) and body.strip() and not refs[url]['read_text']):
            refs[url] = dict(title=title, url=url, read_text=body.strip() if isinstance(body, str) else '')
    # Never charge a university link in the reference drawer to the XHS channel.
    sources = await diandian.collect_sources({'references': list(refs.values())})
    sources.extend(Source(platform='xiaohongshu', title=r['title'], url=r['url'], read_status='excerpt_only')
                   for r in refs.values() if not r['read_text'])
    return sources


_NOTE_ALIASES = {**SCHOOL_NAMES, '上海交大': '上海交通大学', '上交': '上海交通大学', '西交': '西安交通大学'}
_CAMPUS_PREFIX = r'(?:^|[【(,、!#|·:/]|保研到?|上岸|录取于|圆梦|20\d\d[届年]?)'
_CAMPUS_SUFFIX = (r'(?=$|[】),、!#|·:/]|20\d\d|夏令营|保研|推免|预推|面经|面试|招生|直博|'
                  r'计算机|集成电路|电子|软件|人工智能|化学|物理|生物|数学|经管|法学|材料学院|院系|学院)')
# A complete school name (西北大学, 华东师范大学) starts with a place or a known
# university stem; an arbitrary two-character word before 大学 (看重大学生…)
# is not another campus.
_SCHOOL_PREFIXES = {
    '北京', '上海', '天津', '重庆', '河北', '山西', '辽宁', '吉林', '黑龙江', '江苏',
    '浙江', '安徽', '福建', '江西', '山东', '河南', '湖北', '湖南', '广东', '海南',
    '四川', '贵州', '云南', '陕西', '甘肃', '青海', '台湾', '内蒙古', '广西', '西藏',
    '宁夏', '新疆', '香港', '澳门', '东北', '西北', '华北', '华东', '华南', '华中',
    '西南', '中南', '东南', '南京', '武汉', '西安', '广州', '深圳', '杭州', '苏州',
    '成都', '厦门', '合肥', '济南', '青岛', '大连', '兰州', '郑州', '长沙', '南昌',
    '福州', '昆明', '贵阳', '南宁', '太原', '石家庄', '哈尔滨', '长春', '沈阳',
    '呼和浩特', '乌鲁木齐', '银川', '西宁', '拉萨', '海口', '汕头', '宁波', '温州',
    '扬州', '湘潭', '延边', '石河子', '燕山', '暨南', '华侨', '东华', '西华', '南华',
    '北华', '河海', '江南', '齐鲁', '清华', '复旦', '南开', '同济', '协和', '中山', '电子',
    '中国', '对外',
    *(name[:2] for name in SCHOOL_NAMES.values() if len(name) >= 2),
}
_SCHOOL_KINDS = (
    '师范|理工|科技|科学|工业|农业|医科|财经|政法|外语|外国语|民族|邮电|电子|交通|传媒|'
    '艺术|体育|海洋|石油|地质|矿业|林业|电力|化工|建筑|工商|商业|计量|审计|海关|公安|'
    '国防|航空|航天|航海|海事|水利|水电|中医药|药科|中医|音乐|美术|电影|戏剧|舞蹈|'
    '语言|新闻|出版|纺织|服装|食品|轻工|冶金|机械|电机|动力|信息|工程|职业|应用|技术|'
    '教育|人民|警察|军事|女子|联合|财经政法|经济贸易|科学院|社会科学院'
)
_OTHER_UNIVERSITY = re.compile(
    r'(?:' + '|'.join(sorted(_SCHOOL_PREFIXES, key=len, reverse=True)) + r')'
    r'(?:(?:' + _SCHOOL_KINDS + r')){0,2}大学')
# Words that follow 大学生 when it means a college student, not a school name.
_STUDENT_ACTIVITY = re.compile(
    r'^(?:数学建模|数学竞赛|物理(?:竞赛|实验)|化学竞赛|英语|挑战杯|创新创业|职业规划|'
    r'社会实践|三下乡|支教|志愿者|运动会|社团|就业|创业|实习|暑期|寒假|科技|文体|艺术|'
    r'辩论|演讲|征文|摄影|篮球|足球|机器人|电子设计|程序设计|竞赛|比赛|活动|大赛|在线|网|'
    r'经验|分享|学习|生活|日常|日记|vlog|Vlog)')


def _other_university(text):
    """Recognise another campus by its complete school name, e.g. 西北大学."""
    for match in _OTHER_UNIVERSITY.finditer(text):
        rest = text[match.end():]
        # 大学生 followed by an ordinary student activity is a student phrase;
        # the bare 中国大学 stem never names a campus by itself.
        if rest.startswith('生') and (match.group(0) == '中国大学'
                                      or (_STUDENT_ACTIVITY.match(rest[1:])
                                          and '大学' not in match.group(0)[:-2])):
            continue
        return True
    return False


def _other_school(text, school):
    """Remove the watched school's own names, then look for another campus."""
    names = sorted({school, *(alias for alias, full in _NOTE_ALIASES.items() if full == school)},
                   key=len, reverse=True)
    for name in names:
        if name == school:
            text = text.replace(name, ' ')
        else:
            # A short alias inside another university's name (东北大学) is not
            # this school. Mask only aliases that stand at a campus boundary.
            text = re.sub('(' + _CAMPUS_PREFIX + ')' + re.escape(name) + _CAMPUS_SUFFIX, r'\1 ', text)
    return _other_university(text) or any(
        alias in text for alias, full in _NOTE_ALIASES.items() if full != school)


def _campus_alias(heading, school):
    """A title with only the campus shorthand still names the school explicitly."""
    if not re.search('夏令营|保研|推免|入营|预推|复试|面经|面试|录取|直博|招生', heading):
        return False
    for short, full in _NOTE_ALIASES.items():
        if full != school or short not in heading:
            continue
        # No embedded university names (东北大学), verbs (上交材料) or unrelated affiliations.
        if short == '上交' and re.search('上交(?:夏令营|保研|推免|预推|面试|直博)?(?:所需)?(?:材料(?!学院)|申请|文件|报告|成绩|个人|资料|表格|报名|证明)', heading):
            continue
        campus = _CAMPUS_PREFIX + re.escape(short) + _CAMPUS_SUFFIX
        if re.search(campus, heading):
            return True
    return False


def _school_part(part, school):
    if not part or _other_school(part, school):
        return False
    return school in part or _campus_alias(part, school)


def _matches_note(terms, title, content):
    """Keep exact department and topic filters when a note leads with a campus shorthand."""
    if not terms or not matches_follow_terms(terms[1:], title, content):
        return False
    school = _NOTE_ALIASES.get(compact(terms[0]), compact(terms[0]))
    heading = compact(title)
    body = compact(content)
    if not (_other_school(heading, school) or _other_school(body, school)):
        # Without another school in the note, the school may lead the title by
        # its full name or by its campus shorthand.
        return matches_follow_terms(terms, title, content) or _campus_alias(heading, school)
    # A parenthetical note about the undergrad school is background when the
    # main clause already names this school and every term on its own.
    main = re.sub(r'[（(][^（()）]*[)）]', ' ', heading)
    if main != heading and not _other_school(main, school) and (
            _school_part(main, school) and matches_follow_terms(terms[1:], main, '')):
        return True
    # A roundup cannot lend another campus's department or topic to this school:
    # the watched school's own part of the title must carry every term itself.
    return any(_school_part(part, school) and matches_follow_terms(terms[1:], part, '')
               for part in re.split(r'[,、。;|!?]', heading))


async def _supplement_notes(settings, enqueue, owner, query):
    """One queued search for a completed but unhelpful answer, on a bound account only."""
    from ..information_search.xhs_queue import search_queued_xhs
    from ..xiaohongshu.connector.client import isolated_demo_owner
    from ..xiaohongshu.sessions import personal_sessions
    from ..xiaohongshu.store import TaskStore

    if (not enqueue or not owner or len(query) > 96
            or not (personal_sessions() or isolated_demo_owner() == owner)):
        return []
    try:
        return await search_queued_xhs(TaskStore(settings.database), enqueue, owner, query)
    except WebError as exc:
        if exc.code in ('LOGIN_REQUIRED', 'VERIFICATION_REQUIRED'):
            raise WebError('DIANDIAN_' + exc.code) from None
        if exc.code in ('UPSTREAM_TIMEOUT', 'NO_READABLE_EVIDENCE') and getattr(exc, 'records', None):
            # Search cards already arrived. Apply the same URL and scope checks below.
            return exc.records
        raise


async def collect(settings, owner, channel, scope, keyword, *, enqueue=None):
    query = ' '.join(filter(None, (scope.school, scope.department, keyword)))
    # Long school or department names still participate in result validation.
    terms = [value for value in (scope.school, scope.department, keyword) if value]
    if channel in XHS_PEERS:
        # Both stored names refer to the same source. Don't switch providers
        # while restoring a watch or while one service is disabled.
        if error := xhs_unavailable(settings.collection_enabled):
            raise WebError(error)
        from ..information_search import diandian
        root = Path(os.environ.get('XHS_DIANDIAN_PROFILE_ROOT') or settings.data_dir / 'diandian-profiles')
        response = await diandian.search(root, owner, diandian.build_question(query, [query], [], ''))
        if not response.get('reference_count'):
            raise WebError('DIANDIAN_REFERENCES_MISSING')
        sources = await _scheduled_notes(response)
        matches = {}

        def add(title, url, content, excerpt):
            if not title.strip() or not _matches_note(terms, title, content):
                return
            path = urlsplit(url).path.rstrip('/')
            note = path.split('/')[-1]
            key = path if channel == 'xiaohongshu' else note
            matches.setdefault(note, (key, title, url, excerpt))

        for source in sources:
            add(source.title, source.url, source.read_text, source.excerpt)
        if not matches and enqueue and response.get('references'):
            for item in await _supplement_notes(settings, enqueue, owner, query):
                if url := _note_url(item):
                    add(item.get('title') or '', url, item.get('match_text') or '', item.get('excerpt') or '')
        if not sources and not matches:
            raise WebError('DIANDIAN_REFERENCES_UNREADABLE')
        return list(matches.values())
    if channel == 'web':
        client = NativeWeb(NativeSettings.from_env())
        data = await client.post('search', {'query':query[:128], 'count':6, 'need_content':False})
        hits = data.get('results') if isinstance(data,dict) else None
        if not isinstance(hits, list):
            raise WebError('WEB_INVALID_RESPONSE')
        rows = [(h.get('title'),h.get('url'),h.get('snippet'),None) for h in hits if isinstance(h,dict) and public_web(h.get('url'))]
    elif channel == 'zhihu':
        try:
            client = ZhihuSearch.from_environment(quota_lock=settings.data_dir / 'zhihu-quota.sqlite3')
            if client is None:
                raise WebError('ZHIHU_NOT_CONFIGURED')
            hits = await client.search(query[:96], count=3)
        except ZhihuSearchError as exc:
            raise WebError(str(exc)) from None
        except ValueError:
            raise WebError('ZHIHU_NOT_CONFIGURED') from None
        rows = [(h.title,h.url,h.excerpt,getattr(h, 'created_at', None)) for h in hits]
    else:
        raise WebError('WATCH_INSTRUCTION_UNSUPPORTED')
    matches = []
    for title,url,excerpt,created in rows:
        if not isinstance(title,str) or not title or not isinstance(url,str):
            continue
        if channel != 'web' and not source_url(channel,url):
            continue
        excerpt = excerpt if isinstance(excerpt,str) else ''
        if matches_follow_terms(terms, title, excerpt):
            key = json.dumps(identity(channel,url), ensure_ascii=False)
            record = (key,title,url,excerpt)
            matches.append((*record, created) if type(created) is int and created > 0 else record)
    return matches


class KeywordDispatch:
    """Keep subsequent Huey ticks free while slow keyword checks finish."""

    lanes = ('web', 'zhihu', 'xiaohongshu')

    def __init__(self, enqueue=None):
        self._enqueue = enqueue
        self._pool = ThreadPoolExecutor(max_workers=len(self.lanes), thread_name_prefix='keyword-watch')
        self._lock = Lock()
        self._running = {}
        self._closed = False

    def close(self):
        with self._lock:
            self._closed = True
            self._pool.shutdown(wait=False, cancel_futures=True)

    @staticmethod
    def _done(lane, future):
        if not future.cancelled() and (error := future.exception()) is not None:
            logging.getLogger(__name__).error('Keyword check failed for %s (%s)', lane, type(error).__name__)

    def submit(self, settings):
        path = os.environ.get('BAOYAN_MESSAGE_DB') or settings.data_dir / 'message-sources.sqlite3'
        notices = NoticeStore(settings.data_dir / 'official-notices.sqlite3')
        checks = []
        with self._lock:
            if self._closed:
                return ()
            for lane in self.lanes:
                # Both XHS names share one lane. Leave pending work in SQLite
                # until the previous check finishes, without queuing stale ticks.
                if lane in self._running and not self._running[lane].done():
                    continue
                options = {'enqueue': self._enqueue} if self._enqueue and lane == 'xiaohongshu' else {}
                check = self._pool.submit(dispatch, path, notices, partial(collect, settings, **options), lane=lane)
                self._running[lane] = check
                check.add_done_callback(partial(self._done, lane))
                checks.append(check)
        return tuple(checks)
