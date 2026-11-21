"""Discover sections from actual navigation links, never from guessed URL parents.

These are structural discovery hints, not a certificate of institutional ownership.
Only same-host links are followed automatically; extraction still checks identity.
"""
from html.parser import HTMLParser
from html import escape
import re
from urllib.parse import parse_qs, urljoin, urlsplit

SECTION = re.compile(r'^(?:通知公告|通知通告|招生信息|招生通知|招生工作|研究生招生|本科生通知|研究生通知|招生公告|夏令营|推免招生)$')
BRANCH = re.compile(r'^(?:教育教学|研究生教育|人才培养|招生)$')
NOTICE = re.compile(r'推免|推荐.*免试|夏令营|招生|招收.*研究生|免试.*研究生')
VOID = {'meta','link','img','input','br','hr','source','wbr','area','base','embed','param','track','col'}


class Node:
    def __init__(self, tag='', attrs=(), parent=None):
        self.tag, self.attrs, self.parent, self.children = tag, dict(attrs), parent, []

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


def pdf_target(url):
    """Unwrap PDF.js once. The caller must validate and download the target anew."""
    uri = urlsplit(url)
    if not re.search(r'/(?:web/)?viewer\.html?$',uri.path,re.I): return None
    file = parse_qs(uri.query).get('file',[''])[0]
    target = urljoin(url,file)
    return target if file and urlsplit(target).path.lower().endswith('.pdf') else None


def inspect_html(url, raw):
    tree=Tree();tree.feed(raw)
    title=next((n.text().strip() for n in tree.nodes if n.tag=='title'),'')
    path=urlsplit(url).path
    list_path=bool(re.search(r'/(?:list\d*\.(?:htm|html)|(?:index(?:_\d+)?\.(?:htm|html))?)$',path,re.I))
    heading=next((n.text().strip() for n in tree.nodes if n.tag=='h1'),'')
    section_title=next((v for v in (title,heading) if SECTION.fullmatch(clean(v))),None)
    kind='home' if path in ('/','/index.html','/index.htm') else 'section' if list_path and section_title else 'detail' if re.search(r'/(?:page\.htm|t\d+_\d+\.html)$',path) else 'unknown'
    links=[];seen=set()
    for node in tree.nodes:
        if node.tag!='a' or not node.attrs.get('href'):continue
        href=urljoin(url,node.attrs['href']);uri=urlsplit(href)
        if uri.scheme not in ('http','https') or uri.hostname!=urlsplit(url).hostname or uri.username or uri.password:continue
        href=uri._replace(fragment='').geturl();label=clean(node.text())
        if href==url or (href,label) in seen:continue
        seen.add((href,label))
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
        elif list_path and kind!='home' and (re.fullmatch(r'\d+|下一页|下页|>|›|»|>>|尾页|末页',label) or 'next' in node.attrs.get('rel','')):
            # Stay in the same list family; do not fabricate listN/index_N URLs.
            family=lambda p:re.sub(r'(list)\d*\.(htm|html)$',r'\1.\2',re.sub(r'index(?:_\d+)?\.(?:htm|html)$', '',p))
            if family(uri.path)==family(path):role='pagination'
        elif NOTICE.search(label) and not list_path_for(uri.path):role='detail'
        if role:links.append({'url':href,'label':label[:300],'role':role,'context':context})
    # A CMS list with a decorated title is also a section if it contains notices.
    if kind=='unknown' and list_path and any(v['role']=='detail' for v in links):kind='section'
    publication=''
    for node in tree.nodes:
        if not re.search(r'view-info|publish|article[-_]info',node.attrs.get('class',''),re.I):continue
        match=re.search(r'(?:发布时间|发布日期|时间)[：:]\s*\d{4}[-年./]\d{1,2}[-月./]\d{1,2}日?',node.text())
        if match:publication=match.group();break
    return {'kind':kind,'title':title,'links':links[:250], 'publication_text':publication,
            'identity_text':clean(tree.root.text()+' '.join(n.attrs.get('alt','') for n in tree.nodes if n.tag=='img'))[:60000],
            'warnings':['DISCOVERY_LINKS_TRUNCATED'] if len(links)>250 else []}


def list_path_for(path):
    return bool(re.search(r'/(?:list\d*\.(?:htm|html)|index(?:_\d+)?\.(?:htm|html))$',path,re.I) or path.endswith('/'))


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
