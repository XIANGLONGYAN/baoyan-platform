"""Discover sections from actual navigation links, never from guessed URL parents.

These are structural discovery hints, not a certificate of institutional ownership.
Only same-host links are followed automatically; extraction still checks identity.
"""
from datetime import date
from html.parser import HTMLParser
from html import escape
import re
from urllib.parse import parse_qs, urljoin, urlsplit

SECTION = re.compile(r'^(?:通知公告|通知通告|招生信息|招生通知|招生工作|研究生招生|本科生通知|研究生通知|招生公告|夏令营|推免招生|[硕博]士生?招生)$')
BRANCH = re.compile(r'^(?:教育教学|研究生教育|人才培养|招生)$')
ADMISSION_ACTION = (
    r'(?:硕士|博士)(?:研究)?生(?:入学考试|初试科目|复试(?:录取|工作|安排|实施)|报名(?:时间|通知|及材料|安排)'
    r'|(?:[（(][㐀-鿿]{0,16}专项[）)]|专项计划)报名通知|报考条件及申请材料要求)'
    r'|(?:硕士|博士)研究生[“"]?申请[-—－]考核[”"]?选拔办法'
)
NOTICE = re.compile(r'推免|推荐.*免试|夏令营|招生|招收.*研究生|免试.*研究生|' + ADMISSION_ACTION)
LIST_DATE = re.compile(r'(?<!\d)20\d{2}[-年./]\s*\d{1,2}[-月./]\s*\d{1,2}(?!\d)')
VOID = {'meta','link','img','input','br','hr','source','wbr','area','base','embed','param','track','col'}


class Node:
    def __init__(self, tag='', attrs=(), parent=None):
        # HTMLParser returns None for bare attributes such as <img alt>.
        self.attrs = {key: value or '' for key, value in attrs}
        self.tag, self.parent, self.children = tag, parent, []

    def text(self):
        if self.tag in ('script','style','noscript','svg'): return ''
        return ''.join(child.text() if isinstance(child,Node) else child for child in self.children)


class Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node(); self.current = self.root; self.nodes = []

    def handle_starttag(self, tag, attrs):
        node = Node(tag,attrs,self.current); self.current.children.append(node); self.nodes.append(node)
        if tag not in VOID:self.current = node

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag,attrs)
        if tag not in VOID:self.handle_endtag(tag)

    def handle_endtag(self, tag):
        node = self.current
        while node.parent is not None:
            if node.tag == tag:self.current = node.parent; return
            node = node.parent

    def handle_data(self, data): self.current.children.append(data)


def clean(text): return re.sub(r'\s+','',text or '')


def identity_text(node, footer=False):
    """Keep the college copyright, but never use outbound footer links as its name."""
    if node.tag in ('script', 'style', 'noscript', 'svg'):
        return ''
    marker = ' '.join(node.attrs.get(k, '') for k in ('id', 'class'))
    if re.search(r'(?:friend|related)[-_ ]?links?', marker, re.I):
        return ''
    footer = footer or node.tag == 'footer' or bool(re.search(r'\bfooter\b', marker, re.I))
    if footer and node.tag == 'a':
        return ''
    if node.tag == 'img':
        return node.attrs.get('alt', '')
    return ' '.join(identity_text(c, footer) if isinstance(c, Node) else c for c in node.children)


def first_listing(path, uri, label):
    """Return true only for an observed link to the start of this exact column."""
    if not (label in ('首页', '第一页', '1') or SECTION.fullmatch(label)):
        return False
    match = re.fullmatch(r'(.+)/[1-9]\d{0,2}(\.html?)', path, re.I)
    if match and uri.path == match[1] + match[2]:
        return True
    match = re.fullmatch(r'(.+/listm?)([2-9]|\d{2,})(\.html?)', path, re.I)
    return bool(match and uri.path in (match[1] + match[3], match[1] + '1' + match[3]))


def pdf_target(url):
    """Unwrap PDF.js once. The caller must validate and download the target anew."""
    uri = urlsplit(url)
    if not re.search(r'/(?:web/)?viewer\.html?$',uri.path,re.I): return None
    file = parse_qs(uri.query).get('file',[''])[0]
    target = urljoin(url,file)
    return target if file and urlsplit(target).path.lower().endswith('.pdf') else None


def badge_date(node):
    """A CMS may display day over year-month, within one linked item."""
    for child in node.children:
        if not isinstance(child, Node) or 'date' not in child.attrs.get('class', '').split():
            continue
        match = re.fullmatch(r'(\d{1,2})(20\d{2})-(\d{1,2})', clean(child.text()))
        if match:
            day, year, month = map(int, match.groups())
            try:
                return date(year, month, day)
            except ValueError:
                pass
    # A single notice may put year and month-day in a sibling date box.
    row = node.parent
    if row and row.tag == 'article':
        children = [item for item in row.children if isinstance(item, Node)]
        boxes = [item for item in children if re.search(r'(?:^|[-_\s])date(?:$|\s)', item.attrs.get('class', ''))]
        if len(boxes) == 1 and sum(item.tag == 'a' for item in children) == 1:
            parts = [clean(item.text()) for item in boxes[0].children if isinstance(item, Node)]
            if (len(parts) == 2 and clean(boxes[0].text()) == ''.join(parts)
                    and re.fullmatch(r'20\d{2}', parts[0]) and re.fullmatch(r'\d{2}-\d{2}', parts[1])):
                try:
                    return date.fromisoformat('-'.join(parts))
                except ValueError:
                    pass
    return None


DATED_ARTICLE = re.compile(r'/a/(20\d{2})/(\d{2})/(\d{2})/[a-fA-F0-9]{32}\.html')


def _visible(node):
    style = clean(node.attrs.get('style', '')).lower()
    return ('hidden' not in node.attrs and node.attrs.get('aria-hidden') != 'true'
            and 'display:none' not in style and 'visibility:hidden' not in style)


def _dated_header(tree, title, path):
    match = DATED_ARTICLE.fullmatch(path)
    if not match:
        return ''
    try:
        day = date(*map(int, match.groups())).isoformat()
    except ValueError:
        return ''
    headers = [n for n in tree.nodes if n.tag == 'li' and n.attrs.get('class') == 'info'
               and clean(n.text()).startswith('发布日期')]
    if len(headers) != 1:
        return ''
    info, = headers
    group = info.parent
    cells = [n for n in group.children if isinstance(n, Node)]
    if (group.tag != 'ul' or len(cells) != 2 or cells[1] is not info or cells[0].tag != 'li'
            or cells[0].attrs.get('class') != 'title' or clean(cells[0].text()) != clean(title)
            or any(isinstance(n, Node) for n in info.children)
            or not all(_visible(n) for n in (group, *cells))):
        return ''
    headings = [n for n in cells[0].children if isinstance(n, Node)]
    stamp = clean(info.text())
    if (len(headings) == 1 and headings[0].tag == 'h1' and _visible(headings[0])
            and clean(headings[0].text()) == clean(title) and stamp in ('发布日期：' + day, '发布日期:' + day)):
        return stamp
    return ''


def _row_stamp(node, label):
    """A link and its date cell must be the only content of a single notice row."""
    def children(el):
        return [n for n in el.children if isinstance(n, Node)]

    if not label or label != clean(node.text()) or len(label) > 200:
        return
    # Do not infer dates from nearby lines of the flattened page. Webplus
    # templates use either two adjacent spans or neighbouring table cells.
    main = node.parent
    if not main or not _visible(node) or not _visible(main):
        return
    if main.tag == 'article' and len(children(main)) == 3:
        box, anchor, extra = children(main)
        if (anchor is not node or not _visible(box) or clean(extra.text()) != '查看详情'
                or clean(main.text()) != clean(box.text()) + label + '查看详情'
                or any(children(item) for item in children(box))):
            return
        day = badge_date(node)
        if day and clean(box.text()) == day.strftime('%Y%m-%d'):
            return day.isoformat()
        return
    if not main.parent or not _visible(main.parent) or children(main) != [node] or clean(main.text()) != label:
        return
    row = main.parent
    cells = children(row)
    dated = (row.tag == 'li' and len(cells) == 3 and main.attrs.get('class') == 'title'
             and cells[1].attrs.get('class') == 'date' and cells[2].tag == 'span'
             and cells[2].attrs.get('class') == 'clear' and not children(cells[2]) and not clean(cells[2].text()))
    if dated:
        cells = cells[:2]
    if row.tag == 'tr' and main.tag == 'td' and len(cells) == 3 and cells[0].tag == 'td':
        # Ignore a single decorative bullet, never a second link.
        if clean(cells[0].text()) or any(c.tag != 'img' for c in children(cells[0])):
            return
        cells = cells[1:]
    if len(cells) != 2 or cells[0] is not main:
        return
    box = cells[1]
    if not _visible(box) or children(box):
        return
    date_box = set(box.attrs.get('class', '').split())
    if not ((row.tag == 'tr' and main.tag == box.tag == 'td')
            or (row.tag == 'li' and main.tag == box.tag == 'span' and ('news_meta' in date_box or dated))
            or (row.tag == main.tag == box.tag == 'div' and 'news-item-date' in date_box)):
        return
    stamp = box.text().strip()
    if clean(row.text()) != label + stamp or not re.fullmatch(r'20\d\d([.-])\d\d\1\d\d', stamp):
        return
    try:
        return date.fromisoformat(stamp.replace('.', '-')).isoformat()
    except ValueError:
        return


def vsb_header_date(node):
    """Only use a compact header outside the article, next to a page counter."""
    if node.tag != 'div':
        return ''
    p = node
    while p:
        if 'v_news_content' in p.attrs.get('class', '').split():
            return ''
        p = p.parent
    stamp = re.fullmatch(r'((?:发布日期[：:])?20\d{2}-\d{1,2}-\d{1,2})(?:浏览量|点击(?:次数)?)[：:]\d*',
                         clean(node.text()))
    if not stamp:
        return ''
    # The counter script must belong to this header, not an unrelated link.
    children = [c for c in node.children if isinstance(c, Node)]
    for child in children:
        if child.tag == 'span':
            children.extend(c for c in child.children if isinstance(c, Node))
        elif child.tag == 'script' and any(isinstance(v, str) and '_showDynClicks' in v for v in child.children):
            return stamp[1]
    return ''


def inspect_html(url, raw):
    tree=Tree();tree.feed(raw)
    title=next((n.text().strip().lstrip('\ufeff').strip() for n in tree.nodes if n.tag=='title'),'')
    path=urlsplit(url).path
    list_path=bool(re.search(r'/(?:listm?\d*\.(?:htm|html)|(?:index(?:_\d+)?\.(?:htm|html))?)$',path,re.I))
    heading=next((n.text().strip() for n in tree.nodes if n.tag=='h1'),'')
    section_title=next((v for v in (title,heading) if SECTION.fullmatch(clean(v))),None)
    kind='home' if path in ('/','/index.html','/index.htm') else 'section' if list_path and section_title else 'detail' if re.search(r'/(?:pagem?\.htm|t\d+_\d+\.html)$',path) else 'unknown'
    links=[];seen=set();dated_details=set()
    first_page = None
    article_rows = set()
    heading_names = {clean(re.split(r'[-—|｜]', value, maxsplit=1)[0]) for value in (heading, title)}
    for node in tree.nodes:
        if node.tag!='a' or not node.attrs.get('href'):continue
        href=urljoin(url,node.attrs['href']);uri=urlsplit(href)
        if uri.scheme not in ('http','https') or uri.hostname!=urlsplit(url).hostname or uri.username or uri.password:continue
        href=uri._replace(fragment='').geturl();label=clean(node.text())
        if label.endswith(('...', '…')):
            title_attr = clean(node.attrs.get('title', ''))
            if label.rstrip('.…') and title_attr.startswith(label.rstrip('.…')):
                label = title_attr
        if href==url or (href,label) in seen:continue
        seen.add((href,label))
        if not first_page and first_listing(path, uri, label):
            first_page = href
        if (node.parent and node.parent.tag == 'li' and re.fullmatch(r'/article/\d+', uri.path)
                and len(LIST_DATE.findall(label)) == 1):
            article_rows.add(uri.path)
        context='';breadcrumb=False;more_scope=None;parent=node.parent
        for _ in range(6):
            if not parent:break
            marker=' '.join(parent.attrs.get(k,'') for k in ('class','id','aria-label'))
            text=clean(parent.text())
            if re.search(r'breadcrumb|position|location',marker,re.I) or (re.search(r'(?:当前|现在的?)位置',text) and len(text)<1000):breadcrumb=True
            if more_scope is None:
                headings=[n for n in parent.children if isinstance(n,Node) and re.search(r'通知公告|招生信息|新闻动态|学院新闻|讲座信息',clean(n.text()))]
                if headings and len(text)<4000:
                    more_scope=bool(re.search(r'通知公告|招生信息',clean(headings[0].text())))
            # Keep the nearest relevant block. Never borrow a heading from
            # another homepage column just because both share a large parent.
            if not context and len(text)<3000 and re.search(r'通知公告|招生信息|研究生通知|本科生通知',text):context=text[:300]
            parent=parent.parent
        role=None
        if SECTION.fullmatch(label):role='breadcrumb' if breadcrumb else 'section'
        elif re.fullmatch(r'(?:查看更多|更多|More|MORE)[+＋>›»]*',label) and context and more_scope is not False:role='section'
        elif BRANCH.fullmatch(label):role='branch'
        elif label in ('本科生招生', '本科招生', '国际生招生'):
            continue
        elif list_path and kind!='home' and (re.fullmatch(r'\d+|下一页|下页|>|›|»|>>|尾页|末页',label) or 'next' in node.attrs.get('rel','')):
            # Stay in the same list family; do not fabricate listN/index_N URLs.
            family=lambda p:re.sub(r'(listm?)\d*\.(htm|html)$',r'\1.\2',re.sub(r'index(?:_\d+)?\.(?:htm|html)$', '',p))
            if family(uri.path)==family(path):role='pagination'
        elif NOTICE.search(label) and not list_path_for(uri.path):role='detail'
        if role:links.append({'url':href,'label':label[:300],'role':role,'context':context})
        if role == 'detail':
            if stamp := _row_stamp(node, label):
                links[-1]['listed_date'] = stamp
            if badge_date(node):
                dated_details.add(href)
            parent = node.parent
            for _ in range(3):
                if parent is None or parent.tag in ('', 'html', 'body', 'nav', 'header', 'footer', 'ul', 'ol', 'table'):
                    break
                row = parent.text()
                if len(clean(row)) > 340:
                    break
                if len(set(LIST_DATE.findall(row))) == 1:
                    dated_details.add(href)
                    break
                parent = parent.parent
    # A CMS list with a decorated title is also a section if it contains notices.
    if kind=='unknown' and list_path and any(v['role']=='detail' for v in links):kind='section'
    if kind == 'unknown' and re.search(r'\.html?$', path, re.I):
        # Some CMSs publish /section.html alongside /section/<article>.html.
        # Require the observed route family and a notice heading before treating it as a listing.
        family = path.rsplit('.', 1)[0].rstrip('/') + '/'
        degree_heading = bool(heading_names & {'硕士生','博士生'} and '招生' in title)
        degree_listing = False
        child_notices = {link['url'] for link in links if link['role'] == 'detail'
                         and urlsplit(link['url']).path.startswith(family)}
        # VSB separates list URLs from /info/<column>/<article>.htm. Require
        # two dated articles in the same observed column, not two menu links.
        if (len(child_notices) < 2 or degree_heading) and not re.search(r'/info/\d+/\d+\.html?$', path, re.I):
            columns = {}
            for href in sorted(dated_details):
                article_path = urlsplit(href).path
                match = re.fullmatch(r'(.*/info/\d+/)\d+\.html?', article_path, re.I)
                if match:
                    columns.setdefault(match[1], {})[article_path] = href
            if columns:
                child_notices = set(max(columns.values(), key=len).values())
                degree_listing = degree_heading
        if len(child_notices) >= 2 and (degree_listing or any(SECTION.fullmatch(name) for name in heading_names)):
            kind = 'section'
            if degree_listing:
                # Degree menus often contain several misleading "招生" links
                # within /sss/ itself. Only enqueue the verified VSB column.
                links = [link for link in links if link['role'] != 'detail' or link['url'] in child_notices]
            # Push menu items outside the listing's route family behind observed articles.
            links.sort(key=lambda link: link['role'] == 'detail' and link['url'] not in child_notices)
    # Some college sites use extensionless lists and numbered /article/ pages.
    # Require both the named listing and distinct dated rows, including an
    # actual admissions notice. Menu links alone cannot qualify or be queued.
    if (kind == 'unknown' and len(article_rows) >= 2
            and re.fullmatch(r'/(?:recruit/graduate|admission/graduate-admission|(?:news/)?announcement)/?', path)
            and any(SECTION.fullmatch(name) for name in heading_names)):
        candidates = [link for link in links if link['role'] == 'detail'
                      and urlsplit(link['url']).path in article_rows and link['url'] in dated_details]
        if candidates:
            kind = 'section'
            links = candidates
    if kind == 'section':
        seen_details = set()
        unique_links = []
        for link in links:
            if link['role'] == 'detail':
                if link['url'] in seen_details:
                    continue
                seen_details.add(link['url'])
            unique_links.append(link)
        links = unique_links
        # Take dated announcement rows before unrelated menu links whose labels
        # also mention admissions. Preserve discovery order within each group.
        links.sort(key=lambda link: link['role'] == 'detail' and link['url'] not in dated_details)
    publication=''
    vsb = 'v_news_content' in raw and '_showDynClicks' in raw
    for node in tree.nodes:
        if (node.tag == 'span' and node.attrs.get('class') == 'article-date'
                and node.parent and 'article-submit' in node.parent.attrs.get('class', '').split()
                and node.parent.parent and 'article-header' in node.parent.parent.attrs.get('class', '').split()
                and re.fullmatch(r'发布日期[：:]20\d\d-\d\d-\d\d', clean(node.text()))):
            publication = clean(node.text())
            break
        if vsb and (stamp := vsb_header_date(node)):
            publication = stamp
            break
        if 'tit' in node.attrs.get('class', '').split() and 'v_news_content' in raw:
            # VSB keeps the publication date next to the heading, outside the article.
            match = re.search(r'日期[：:]\s*\d{4}-\d{1,2}-\d{1,2}', node.text())
            if match and len(node.text()) < 500:
                publication = match.group()
                break
        if not re.search(r'view-info|publish|article[-_]info',node.attrs.get('class',''),re.I):continue
        match=re.search(r'(?:发布时间|发布日期|时间)[：:]\s*\d{4}[-年./]\d{1,2}[-月./]\d{1,2}日?',node.text())
        if match:publication=match.group();break
    if not publication and kind in ('unknown', 'detail'):
        publication = _dated_header(tree, title, path)
    metadata = {}
    if kind in ('unknown', 'detail') and ('simpleArticleAttri' in raw or 'chapter-info' in raw):
        from .header_dates import header_date
        publication, headers = header_date(tree, title, publication)
        metadata.update(headers)
    # VSB archives often use reverse numbering. Only trust a real “next”
    # anchor when the independently labelled page 2 agrees with its URL.
    if kind == 'section' and not first_page:
        next_links = {u for u, label in seen if label in ('下页', '下一页')}
        if len(next_links) == 1 and next_links == {u for u, label in seen if label == '2'}:
            metadata['second_page'] = next_links.pop()
    if first_page:
        # A detail page such as /mainnotice/7697.html also links back to
        # /mainnotice.html. Only a listing can point to an earlier list page.
        archive = (kind == 'unknown' and not publication
                   and any(SECTION.fullmatch(name) for name in heading_names)
                   and re.search(r'本页\d+/\d+|(?:上一页|上页).{0,40}(?:下一页|下页|末页|尾页)',
                                 clean(tree.root.text())))
        if kind == 'section' or archive:
            metadata['first_page'] = first_page
    if kind == 'section' and not any(link['role'] == 'detail' for link in links):
        if (heading_names & {'通知公告', '通知通告'} or
                re.search(r'加载中[.。…]*$|正在加载[.。…]*$', clean(tree.root.text()))):
            metadata['no_notice_rows'] = True
    return {'kind':kind,'title':title,'links':links[:250], 'publication_text':publication, **metadata,
            'identity_text':clean(identity_text(tree.root))[:60000],
            'warnings':['DISCOVERY_LINKS_TRUNCATED'] if len(links)>250 else []}


def list_path_for(path):
    return bool(re.search(r'/(?:listm?\d*\.(?:htm|html)|index(?:_\d+)?\.(?:htm|html))$',path,re.I) or path.endswith('/'))


def ranked_links(meta):
    priority={'breadcrumb':0,'section':1,'detail':2,'pagination':3,'branch':4}
    def rank(row):
        label=row.get('label','');context=row.get('context','')
        section_order=0 if label in ('本科生通知','研究生通知') else 1 if label=='通知公告' or ('查看更多' in label and '通知公告' in context) else 2
        return priority[row['role']],section_order if row['role']=='section' else 0
    return sorted(meta.get('links',[]),key=rank)


def inspect_text(url, title, text):
    """Fallback fetch returns Markdown, so retain its observed links too.

    It lacks DOM blocks: do not guess which 'More' button belongs to notices.
    Named section links and detail links remain useful discovery evidence.
    """
    anchors=''.join('<a href="'+escape(href,quote=True)+'">'+escape(label)+'</a>'
                    for label,href in re.findall(r'\[([^\]]{1,300})\]\(([^\s)]+)\)',text)
                    if not re.fullmatch(r'(?:查看更多|更多|More|MORE)[+＋>›»]*',clean(label)))
    result=inspect_html(url,'<title>'+escape(title)+'</title><body>'+anchors+'</body>')
    result['identity_text']=clean(title+' '+text)[:60000]
    return result
