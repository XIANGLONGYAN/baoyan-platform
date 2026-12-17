"""Keep related public WeChat titles as navigation, separate from assessed material."""
import re

from .api import compact, explicit_schools, matches_follow_terms, verification_article_url
from .school_names import SCHOOL_NAMES
from .topic import identity
from .workflow_model import unrelated_index_lead


def _term(goal, key):
    value = goal.get(key) or {}
    if value.get('status') in ('skipped', 'missing', 'unrestricted'):
        return ''
    term = value.get('value')
    return compact(term) if isinstance(term, str) else ''


def _same_scope(title, question, goal):
    school = _term(goal, 'school')
    if not school:
        names = explicit_schools(question)
        if len(names) != 1:
            return False
        school, = names
    school = SCHOOL_NAMES.get(school, school)
    names = [school, *(short for short, full in SCHOOL_NAMES.items() if full == school)]
    if not any(matches_follow_terms([name], title, '') for name in names):
        return False
    # A university name can be the suffix of a different institution's full name.
    segments = re.split(r'[\s，,：:丨|【】！!]+', title)
    if any(other != school and other.endswith(school) for part in segments
           for other in explicit_schools(re.sub(r'^(?:20\d\d[年届级]?|关于|欢迎报考|转发|报名)+', '', part))):
        return False
    text = compact(title)
    if any(_term(goal, key) not in text for key in ('department', 'direction')):
        return False
    exclusions = (goal.get('exclusions') or {}).get('value') or []
    if isinstance(exclusions, str):
        exclusions = re.split('[，、,]', exclusions)
    if any(compact(x) and compact(x) in text for x in exclusions):
        return False
    # Do not guess an article date from an unrelated year in its search snippet.
    time = _term(goal, 'time_range')
    if time and '不限' not in time and not re.search(r'20\d{2}', time):
        return False
    years = set(re.findall(r'(?<!\d)20\d{2}(?!\d)', time or question))
    if years and years.isdisjoint(re.findall(r'(?<!\d)20\d{2}(?!\d)', title)):
        return False
    return True


def _also_requests_exam_rules(question, title):
    """A mixed request can use a scoped assessment notice as a link to the rules."""
    request = compact(question)
    if (re.search('只看|仅看|仅限|只要|不要|无需|别看|不想|不看|不含|排除|不需要|不考虑', request)
            or not re.search(r'(?:考核|面试|复试)(?:内容|安排|细则|形式|方式|流程|办法|要求|规则)', request)):
        return False
    if re.search('拟录取|录取名单|入围名单|获奖名单|考核结果|结果公示|成绩公示|资格名单', title):
        return False
    return bool(re.search(r'(?:面试|复试|考核).{0,16}(?:细则|通知|安排|办法|方案|流程|要求|方式|内容|规则)', title))


def related(title, question, goal):
    """Require the school and the topic in the actual title. Never use the index excerpt."""
    text = compact(title)
    if not text or not _same_scope(title, question, goal):
        return False
    if unrelated_index_lead(title, '', question, goal):
        return False
    wanted = compact(question) + ''.join(_term(goal, k) for k in ('stage', 'content', 'focus'))
    if re.search('导师|课题组|教授|研究方向|老师', wanted):
        return False
    if re.search('统考|考研|高考|国际生|留学生|中学生|高中生', text) and not re.search('考研|统考', wanted):
        return False
    if re.search('国际夏令营|交流项目|海外游学|专科培训', text) and not re.search('国际夏令营|交流|游学|专科培训', wanted):
        return False
    recommendation = re.search('推免|保研|推荐免试|免试攻读', text)
    camp = re.search('夏令营|暑期研学营|优秀大学生.{0,10}暑期学校', text)
    if re.search('预推免|推免预报名', wanted) and not ('预推免' in text or recommendation and re.search('预报名|预选拔', text)):
        return False
    if '夏令营' in wanted and not camp:
        return False
    if re.search('面经|面试|复试', wanted) and not re.search('面经|面试|复试|考核', text):
        return False
    if (re.search('经验|面经|复盘', wanted) and not re.search('经验|面经|分享|复盘|攻略|保研之路|保研记', text)
            and not (recommendation and _also_requests_exam_rules(question, text))):
        return False
    if re.search('保研|推免|推荐免试', wanted) and not (recommendation or ('夏令营' in wanted and camp)):
        return False
    return bool(re.search('夏令营|保研|推免|推荐免试|面经|面试|复试', wanted))


def verification_sources(sources, question, goal):
    """Never ask a student to verify an unrelated index result just because it ranked first."""
    wanted = compact(question) + ''.join(_term(goal, k) for k in ('stage', 'content', 'focus'))
    if (not (_term(goal, 'school') or len(explicit_schools(question)) == 1)
            or not re.search('夏令营|保研|推免|推荐免试', wanted)
            or re.search('导师|课题组|教授|研究方向|老师', wanted)):
        return sources
    matched = [source for source in sources if related(source.title, question, goal)]
    if matched:
        return matched
    # An ordinary recommendation notice may cover the earlier application
    # period in its full text. It still needs a matching school and year.
    if '预推免' in wanted or '推免预报名' in wanted:
        return [source for source in sources if _same_scope(source.title, question, goal)
                and re.search('推荐免试|推免|免试攻读', source.title)
                and not re.search('统考|高考|留学生|国际生|中学生|高中生', source.title)]
    return []


def first_article(query):
    """Prefer a related article when a campus search may require verification."""
    if len(explicit_schools(query)) != 1 or not re.search('夏令营|推免|保研|推荐免试', query):
        return None

    def priority(hit):
        if not verification_article_url(hit.url):
            return None
        if related(hit.title, query, {}):
            return 0
        if _same_scope(hit.title, query, {}) and re.search('推荐免试|推免|免试攻读', hit.title):
            return 1
        return 2

    return priority


def remember(data, source, question, goal, previous):
    url = verification_article_url(source.url)
    title = source.title.strip()
    if not url or not title or len(title) > 500 or not related(title, question, goal):
        return
    gid = goal['goal_id']
    key = identity('wechat', url)
    if (gid, key) in previous:
        return
    leads = data.setdefault('wechat_candidates', [])
    if len(leads) >= 6 or any(identity('wechat', x['url']) == key for x in leads):
        return
    leads.append(dict(url=url, title=title, read_status='excerpt_only'))
    data.setdefault('candidate_goals', {})[url] = gid
    # Prefer the actual matching article when the first search hit is unrelated.
    if pending := data.get('wechat_challenges'):
        chosen = {identity('wechat', x['url']) for x in leads}
        pending.sort(key=lambda x: identity('wechat', x['url']) not in chosen)


def remove(data, url):
    if leads := data.get('wechat_candidates'):
        key = identity('wechat', url)
        data['wechat_candidates'] = [x for x in leads if identity('wechat', x['url']) != key]
