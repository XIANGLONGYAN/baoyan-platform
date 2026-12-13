"""Read a directly linked research method and application in the same faculty entry."""
import re
from urllib.parse import urljoin

from baoyan.modules.official_notices.discovery import Tree
from .public_terms import public_terms


_DIRECTORY = 'https://hic.zju.edu.cn/rctd/list.htm'
_SECTION = '生物与分子智造研究院'
_AFFILIATION = '浙江大学化学工程与生物工程学院'
_ROLE = re.compile(r'([㐀-鿿]{2,4}?)博士，' + _AFFILIATION + r'，担任(?:博士生|硕士生)导师(?:、[㐀-鿿]{1,14}(?:所长|书记|主任|院长)){0,3}。')
_REJECT = re.compile('曾任|兼职|特聘|访问|离职|已离|已调|曾在|不再|并非|未|没有|另|独立|分别|不|否|拟开展')
_TARGET = re.compile(
    r'(?:\d+[.、]\s*)?(?:[㐀-鿿]{2,8}[：:])?(?:发展|采用|利用|运用|基于|用)?'
    r'机器学习(?:算法|模型|方法)?(?:辅助|指导|驱动|用于|进行|做)'
    r'(?:设计(?:合成|反应|工艺)(?:路线|路径|流程)[，、,](?:(?:工艺|条件|过程)优化[，、,])?)?'
    r'(?:设计(?:新型|高效)?催化剂|催化剂(?:和(?:药物|材料))?(?:结构)?设计)(?:等)?')


_METHOD_TOPIC = re.compile(
    r'(?:推荐)?(?:导师|老师|教师|师资)(?:推荐|有哪些)?[？?。]?'
    r'(?:请问)?(?:有没有|有哪些|有|想看|想找)?(?:做|研究|用)?机器学习'
    r'(?:相关)?(?:研究方向|方向)?(?:的)?(?:导师|老师|教师)?(?:吗|呢)?[？?。]?')


def method_unit(school, unit):
    return school == '浙江大学' and unit in ('化工学院', '化学工程与生物工程学院')


def method_request(question):
    """Only a general faculty question followed by a single, unqualified method."""
    from .official import query_scope

    if '机器学习' not in question:
        return False
    school, unit, _, topic = query_scope(question)
    return bool(method_unit(school, unit)
                and _METHOD_TOPIC.fullmatch(re.sub(r'\s+', '', topic)))


def requested(question):
    # An explicit name or a second constraint must not silently turn into a general recommendation.
    from .official import query_scope
    from .official_passages import research_focus

    school, unit, _, topic = query_scope(question)
    focus = research_focus(topic)
    return bool(method_unit(school, unit)
                and (_METHOD_TOPIC.fullmatch(re.sub(r'\s+', '', topic)) or
                     (focus and focus[1] == '机器学习' and focus[2] in ('催化剂设计', '催化剂结构设计'))))


_AI_TOPIC = re.compile(
    r'(?:(?:推荐)?(?:导师|老师|教师|师资)(?:推荐|有哪些)?[？?。]?)?'
    r'(?:希望是|想找|希望找|想看|有没有|有哪些)?(?:AIforScience|AI4S)'
    r'(?:相关的?)?(?:方向的?)?(?:导师|老师|教师|师资)?(?:推荐)?[？?。]?', re.I)


def ai_request(question, direction):
    """A verified ML application also answers a general AI for Science request."""
    from .official import query_scope

    school, unit, _, topic = query_scope(question)
    return bool(method_unit(school, unit)
                and (not direction or re.fullmatch(r'AI\s*for\s*Science|AI4S', direction.strip(), re.I))
                and re.search(r'导师|老师|教师|师资', topic)
                and _AI_TOPIC.fullmatch(re.sub(r'\s+', '', topic)))


def _tree(raw):
    tree = Tree()
    tree.feed(raw.decode('utf8', errors='replace'))
    return tree.nodes


def _usable_direction(line):
    return (10 <= len(line) <= 170 and _TARGET.fullmatch(line) and not _REJECT.search(line)
            and not re.search('老师|导师|教授|博士|学生|课题组|团队|课程|讲座|招生|教学|申请|招聘|要求|合作|他人|无关|计划开展', line)
            and public_terms(line) == line and not re.search(r'@|https?://|联系方式|电话', line))


def supports_method(source, excerpt):
    """Check the actual cited page after the official reader normalises the title."""
    lines = source['read_text'].splitlines()
    if (len(lines) != 3 or lines[1] != '研究方向：' or not _usable_direction(lines[2])
            or excerpt not in (lines[2], lines[1] + '\n' + lines[2])):
        return False
    role = _ROLE.fullmatch(lines[0])
    return bool(role and role[1] == source['title'] and not _REJECT.search(lines[0])
                and source['url'].startswith(urljoin(_DIRECTORY, '/')))


def _profile(item, name, visible):
    page, raw = item
    if page['title'].strip() != name:
        return
    nodes = _tree(raw)
    paragraphs = [n for n in nodes if n.tag == 'p' and n.parent
                  and n.parent.attrs.get('class') == 'wp_articlecontent' and visible(n)]
    if not paragraphs or any(not isinstance(c, str) for c in paragraphs[0].children):
        return
    bio = paragraphs[0].text().strip()
    if re.search('已离任|已调离|不再担任|曾任本院|已经离职', page['text']):
        return
    role = _ROLE.match(bio)
    if not role or role[1] != name or _REJECT.search(role[0]) or role[0] not in page['text']:
        return
    headings = [n for n in nodes if n.tag == 'h1' and visible(n)]
    if len(headings) != 1 or headings[0].text().strip() != name:
        return
    fields = [n for n in nodes if n.parent == headings[0].parent and n.attrs.get('class') == 'bottominfo' and visible(n)]
    if len(fields) != 1 or any(getattr(c, 'tag', '') != 'span' or not visible(c)
                               or any(not isinstance(part, str) for part in c.children) for c in fields[0].children):
        return
    text = fields[0].text()
    if not text.startswith('研究方向：'):
        return
    for line in re.split(r'[。；;\n]|(?=\d+[.、])', text[len('研究方向：'):]):
        line = line.strip()
        if not _usable_direction(line):
            continue
        return dict(url=page['url'], title=name, text=name + '\n' + role[0] + '\n研究方向：\n' + line,
                    site_name=_AFFILIATION, text_truncated=True, _discovery=dict(kind='detail', links=[]))


async def matching_profiles(load, html, visible, skipped):
    """Use only literal same-site links, an exact current unit, and a matching profile."""
    async def anchors(url):
        item = await load(html, url)
        if not item:
            return []
        return [n for n in _tree(item[1]) if n.tag == 'a' and visible(n)]

    sections = {a.attrs.get('href', '') for a in await anchors(_DIRECTORY) if a.text().strip() == _SECTION}
    if len(sections) != 1 or not re.fullmatch(r'/\w+/list\.htm', section := sections.pop()):
        return []
    candidates = {}
    for a in await anchors(urljoin(_DIRECTORY, section)):
        href = a.attrs.get('href', '')
        if not re.fullmatch(r'/\d{4}/\d{4}/c\d+a\d+/page\.htm', href):
            continue
        match = _ROLE.match(a.text().strip())
        if match and match[1] == a.attrs.get('title') and not _REJECT.search(match[0]):
            url = urljoin(_DIRECTORY, href)
            if url not in skipped:
                candidates[url] = match[1]
    result = []
    for url, name in list(candidates.items())[:3]:
        item = await load(html, url)
        if item and (page := _profile(item, name, visible)):
            result.append(page)
    return result
