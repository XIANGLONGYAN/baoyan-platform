"""Bound a filtered-list follow-up to previously displayed faculty identities."""
import re

from baoyan.web_sources import official_url
from .official import institution_domain
from .public_terms import public_terms
from .workflow_fallback import term


def _profile_name(title, body, school, department):
    # A person appearing as a coauthor or a link in another bio is not its owner.
    title = title.removeprefix(school).removeprefix(department).strip()
    match = re.match(r'^([㐀-鿿]{2,4}?)(?=课题组|教授|副教授|研究员|团队|个人主页|[\s·｜|—-]|$)', title)
    if not match or re.search('学院|导师|教授|教师|简介|招生|研究|团队|主页', match[1]):
        return ''
    name = match[1]
    intro = body[:900]
    if (not re.search(r'(?:^|[\s，。：、【】])' + re.escape(name)
                      + r'\s*(?:博士|副?教授|研究员|老师|课题组|团队|讲师)', intro)
            or not re.search(r'(?:单位|院系|所在学院|所属学院)\s*[:：]?\s*\[?(?:' + re.escape(school)
                             + r')?' + re.escape(department) + r'(?=[\s，。；(（\]]|$)|'
                             + re.escape(school + department), intro)):
        return ''
    return name


def mentioned_profile(question, goal, previous, shown):
    """Resolve a short follow-up only against names verified on the displayed profiles."""
    if (not shown or not shown <= {c['doc_id'] for c in previous.get('cards', [])}
            or term(goal, 'exclusions') or re.search(
                '比较|对比|分别|其他|另[一外]|还有|补充|除.*外|不要|不看|不查|别查|两位|这两|、|'
                '(?:与|和|跟|及)[㐀-鿿]{2,4}(?:老师|教授)', question)):
        return ''
    school, department = term(goal, 'school'), term(goal, 'department')
    if not school or not department or not any(
        old['goal_id'] == goal['goal_id'] and school == term(old, 'school')
        and department == term(old, 'department') for old in previous.get('scope', {}).get('goals', [])
    ):
        return ''
    names = set()
    for doc in previous.get('documents', []):
        if (doc['doc_id'] not in shown or doc['goal_id'] != goal['goal_id']
                or doc['platform'] != 'official' or not official_url(doc['url'])
                or doc.get('retrieval_method') == 'official_index'):
            continue
        name = _profile_name(doc['title'], doc['body'], school, department)
        if name and name in question:
            names.add(name)
    return next(iter(names)) if len(names) == 1 else ''


def matches_person(person, goal, title, body):
    """A mention on a different lecturer's profile may just be a directory link."""
    if person not in title and person not in body:
        return False
    school, department = term(goal, 'school'), term(goal, 'department')
    owner = _profile_name(title, body, school, department) if school and department else ''
    return not owner or owner == person


def bounded_queries(question, goal, docs):
    """Only the teacher and a short, user-specified field can enter a new search."""
    if (term(goal, 'exclusions') or re.search(
            r'(?:只|仅)(?:根据|依据|基于|凭|用|使用)|(?:只看|仅看|仅限)(?:上轮|之前|已有|原文|当前)|'
            r'不要|不用|不联网|不查|不再|不上网|无需|禁止|避免|(?<!分)别(?:再|搜|查|联网)', question)
            or any(goal.get(k, {}).get('status') not in ('explicit', 'confirmed', 'official_verified')
                   for k in ('school', 'department'))):
        return {}
    school, department = term(goal, 'school'), term(goal, 'department')
    if not (re.fullmatch(r'[㐀-鿿·]{2,32}(?:大学|学院|研究所)', school)
            and re.fullmatch(r'[㐀-鿿·]{1,32}(?:学院|学部|系)', department)):
        return {}
    field = re.search(r'(?:做|从事|研究|涉及|开展)\s*([㐀-鿿A-Za-z0-9 +·-]{2,28}?)(?:相关|方向|方面)?'
                      r'(?:研究)?的?(?:吗|呢)?(?=[，。？?!！；]|$)', question)
    if not field:
        return {}
    topic = field[1].strip()
    if (len(topic) < 2 or topic != public_terms(topic) or not any(topic in term(goal, key) for key in ('content', 'focus', 'direction'))
            or re.search(r'\d{5}|联系|电话|姓名|学号|我叫|大学|学院|老师|教授|导师', topic)):
        return {}
    result = {}
    for doc in docs:
        if (doc['platform'] != 'official' or doc.get('retrieval_method') == 'official_index'
                or not official_url(doc['url']) or school not in doc['title'] + doc['body']):
            continue
        name = _profile_name(doc['title'], doc['body'], school, department)
        if not name:
            continue
        keyword = ' '.join((school, department, name, topic, '研究方向'))
        if len(keyword) <= 90:
            result[keyword] = (name, institution_domain(doc['url']), school, department, topic)
    return result if len(result) <= 3 else {}


def matches(source, identity):
    name, domain, school, department, topic = identity
    # Navigation and recommended-profile links are not this teacher's research.
    body = re.split(r'(?m)^\s*(?:相关教师|其他教师|推荐阅读|相关阅读|友情链接)\s*[:：]?', source.read_text)
    profile = next((part for part in body if _profile_name(source.title, part, school, department) == name), '')
    return (source.platform == 'official' and source.retrieval_method != 'official_index'
            and official_url(source.url) and institution_domain(source.url) == domain
            and topic.casefold() in profile.casefold())
