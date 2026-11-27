"""Bounded direct public-origin reads with native fetch as a fallback.

Resolve and pin a public address on every redirect; never forward credentials or
cookies. A university domain alone must not permit reads from local networks.
"""
import asyncio
from html import escape
from html.parser import HTMLParser
import hashlib
import http.client
import ipaddress
import io
import re
import socket
import ssl
from urllib.parse import urljoin, urlsplit
from baoyan.web_sources import DEFAULT_DOMAINS, NativeWeb, WebError, official_url, now
from .discovery import VOID, inspect_html, inspect_text, pdf_target

MAX_BYTES = 2 * 1024 * 1024


class PageText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []; self.main = []; self.title = []; self.depth = 0
        self.main_depth = None; self.skip_depth = None; self.in_title = False; self.attachments = []
        self.anchor = None
        self.has_main = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        attachment = attrs.get('pdfsrc') or (attrs.get('src') if tag in ('iframe','embed') else attrs.get('href') if tag == 'a' else None)
        if attachment and re.search(r'\.pdf(?:[?#]|$)', attachment, re.I):
            self.attachments.append(attachment)
            self.emit('\n[PDF附件]('+attachment+')\n')
        if tag in VOID:
            if tag in ('br','hr'): self.emit('\n')
            return
        self.depth += 1
        if tag in ('script','style','noscript','svg'): self.skip_depth = self.skip_depth or self.depth
        if tag == 'title': self.in_title = True
        marker = attrs.get('class','')+' '+attrs.get('id','')
        if self.main_depth is None and (tag == 'article' or re.search(r'wp_articlecontent|v_news_content|Article_Content|article[-_]body',marker,re.I)):
            self.main_depth = self.depth
            self.has_main = True
        if tag in ('p','div','section','article','li','tr','h1','h2','h3'): self.emit('\n')
        if tag == 'a':
            self.anchor = attrs.get('href','')
            if self.anchor:self.emit('[')

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        # Void elements never enter the depth stack, even in XHTML syntax.
        if tag not in VOID:
            self.handle_endtag(tag)

    def emit(self, text):
        if self.skip_depth is not None: return
        self.parts.append(text)
        if self.main_depth is not None: self.main.append(text)

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if tag == 'a':
            if self.anchor:self.emit(']('+self.anchor+')')
            self.anchor = None
        if tag in ('p','div','li','tr','h1','h2','h3'): self.emit('\n')
        if tag == 'title': self.in_title = False
        if self.main_depth == self.depth: self.main_depth = None
        if self.skip_depth == self.depth: self.skip_depth = None
        self.depth = max(0, self.depth-1)

    def handle_data(self, data):
        if self.in_title: self.title.append(data)
        self.emit(data)

    def text(self):
        values = self.main if ''.join(self.main).strip() else self.parts
        return re.sub(r'\n[ \t\n]+','\n',''.join(v for v in values if isinstance(v,str))).strip()


def public_addresses(host, port):
    try: addresses = list(dict.fromkeys(row[4][0] for row in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)))
    except OSError: raise WebError('OFFICIAL_DNS_FAILED') from None
    if not addresses or any(not ipaddress.ip_address(a).is_global for a in addresses):
        raise WebError('OFFICIAL_ADDRESS_BLOCKED')
    return addresses


def download(url, domains, *, max_bytes=MAX_BYTES, check_redirect=None):
    for _ in range(4):
        url = official_url(url, domains)
        if not url: raise WebError('OFFICIAL_REDIRECT_BLOCKED')
        uri = urlsplit(url); port = uri.port or (443 if uri.scheme == 'https' else 80)
        addresses = public_addresses(uri.hostname, port)
        connection = http.client.HTTPConnection(uri.hostname, port, timeout=10)
        try:
            # Pin the checked address, while preserving TLS hostname validation.
            sock = socket.create_connection((addresses[0], port), timeout=10)
            connection.sock = ssl.create_default_context().wrap_socket(sock, server_hostname=uri.hostname) if uri.scheme == 'https' else sock
            connection.request('GET', (uri.path or '/')+('?' + uri.query if uri.query else ''), headers={'Host':uri.netloc,'User-Agent':'Mozilla/5.0 (compatible; YanluAI official notice reader)','Accept':'text/html,application/pdf,text/plain','Accept-Encoding':'identity'})
            response = connection.getresponse()
            if response.status in (301,302,303,307,308):
                location = response.getheader('Location')
                if not location: raise WebError('OFFICIAL_REDIRECT_BLOCKED')
                url = urljoin(url,location)
                if check_redirect is not None:
                    check_redirect(url)
                continue
            if response.status in (401,403,429): raise WebError('OFFICIAL_ACCESS_RESTRICTED')
            if response.status != 200: raise WebError('OFFICIAL_HTTP_ERROR')
            content = response.read(max_bytes+1)
            if len(content)>max_bytes: raise WebError('OFFICIAL_PAGE_TOO_LARGE')
            return url, response.getheader('Content-Type',''), content
        except ssl.SSLCertVerificationError: raise WebError('OFFICIAL_TLS_INVALID') from None
        except (OSError, http.client.HTTPException): raise WebError('OFFICIAL_CONNECTION_FAILED') from None
        finally: connection.close()
    raise WebError('OFFICIAL_REDIRECT_LIMIT')


def pdf_heading(first_page):
    """Read the opening title block, without scanning body paragraphs for keywords."""
    lines = [line.strip() for line in first_page.splitlines() if line.strip()][:4]
    while len(lines) > 1 and re.fullmatch(
        r'附件\s*[一二三四五六七八九十0-9]*[：:]?|[\u3400-\u9fff]{2,30}(?:大学|学院|研究院)', lines[0]
    ):
        lines.pop(0)
    if not lines:
        return ''
    title = lines[0]
    if len(lines) > 1 and re.fullmatch(r'(?:报名|招生|工作|活动|申请)?(?:通知|公告|办法|简章|细则|安排|须知)', lines[1]):
        title += lines[1]
    return title if 3 <= len(title) <= 150 and not re.search(r'[。；！？]', title) else ''


def direct_read(url, domains, *, attachments=True):
    target = pdf_target(url)
    if target:
        if not official_url(target,domains):raise WebError('OFFICIAL_REDIRECT_BLOCKED')
        result=direct_read(target,domains,attachments=False)
        result['_discovery']={'kind':'document','links':[],'via':url}
        return result
    final_url, mime, content = download(url, domains)
    metadata = {'kind':'document','links':[]}
    if 'pdf' in mime.lower() or content.startswith(b'%PDF'):
        from pypdf import PdfReader
        try:
            pdf = PdfReader(io.BytesIO(content))
            if len(pdf.pages)>80: raise WebError('OFFICIAL_PAGE_TOO_LARGE')
            pages = [p.extract_text() or '' for p in pdf.pages[:12]]
            text = '\n'.join(pages)
        except WebError: raise
        except Exception: raise WebError('OFFICIAL_PDF_UNREADABLE') from None
        if len(text.strip())<60: raise WebError('OFFICIAL_SCANNED_PDF')
        title = pdf_heading(pages[0]) or final_url.rsplit('/', 1)[-1]
        truncated = len(pdf.pages)>12 or len(text)>18000
    else:
        attachments_truncated = False
        empty_article = False
        if not any(t in mime.lower() for t in ('html','text/plain')): raise WebError('OFFICIAL_FORMAT_UNSUPPORTED')
        match = re.search(br'charset\s*=\s*["\x27]?([\w-]+)', content[:5000], re.I)
        declared = re.search(r'charset=([\w-]+)',mime,re.I)
        encoding = declared.group(1) if declared else match.group(1).decode('ascii') if match else 'utf-8'
        try: raw = content.decode(encoding)
        except (UnicodeError,LookupError): raw = content.decode('gb18030',errors='replace')
        if 'text/plain' in mime: title=''; text=raw
        else:
            metadata=inspect_html(final_url,raw)
            parser=PageText();parser.feed(raw);title=''.join(parser.title).strip();text=parser.text()
            empty_article = parser.has_main and not ''.join(parser.main).strip() and not parser.attachments
            # Chinese university CMS pages often embed a PDF via pdfsrc, without
            # any readable article body. Read the actual attachment, not menus.
            if attachments and parser.attachments:
                unique = list(dict.fromkeys(parser.attachments))
                attachments_truncated = len(unique)>2
                for link in unique[:2]:
                    child = official_url(urljoin(final_url, link), domains)
                    if not child: continue
                    try:attachment = direct_read(child, domains, attachments=False)
                    except WebError as error:
                        if error.code in ('OFFICIAL_ADDRESS_BLOCKED','OFFICIAL_REDIRECT_BLOCKED'):raise
                        metadata.setdefault('warnings',[]).append(error.code)
                        attachments_truncated=True
                        continue
                    attachments_truncated = attachments_truncated or attachment['text_truncated']
                    text += '\n附件原文（'+child+'）：\n'+attachment['text']
            full = ''.join(v for v in parser.parts if isinstance(v,str))
            published = re.search(r'发布时间[：:]\s*\d{4}[-年./]\d{1,2}[-月./]\d{1,2}日?',full)
            if published: text=published.group()+'\n'+text
            elif metadata.get('publication_text'):text=metadata['publication_text']+'\n'+text
        navigable=metadata.get('kind') in ('home','section') and metadata.get('links')
        if empty_article and not navigable:
            raise WebError('OFFICIAL_CONTENT_UNAVAILABLE')
        if (len(text)<60 and not navigable) or re.search(r'访问验证|安全验证|请输入验证码|just a moment|access denied',title,re.I):
            raise WebError('OFFICIAL_CONTENT_UNAVAILABLE')
        truncated = len(text)>18000 or attachments_truncated
    return {'url':final_url,'title':title[:500],'text':title+'\n'+text[:18000], 'text_truncated':truncated,'fetched_at':now(),'sha256':hashlib.sha256(text.encode()).hexdigest(), '_discovery':metadata}


async def render_notice(url):
    from ..information_search.browser import read_in_browser
    rendered = await read_in_browser(url)
    title = (rendered['article_heading'] or rendered['title'])[:500]
    text = rendered['text']
    # Keep the DOM-derived navigation separate from the quoted article body.
    links = ''.join(f'<a href="{escape(link["url"], quote=True)}">{escape(link["label"])}</a>'
                    for link in rendered['links'])
    discovery = inspect_html(rendered['url'], f'<title>{escape(title)}</title><body>{links}</body>')
    identity = inspect_text(rendered['url'], title, rendered['publisher_text'] + ' ' + text)
    discovery['identity_text'] = identity['identity_text']
    return {'url':rendered['url'], 'title':title, 'text':title+'\n'+text,
            'text_truncated':rendered['text_truncated'], 'fetched_at':now(),
            'sha256':rendered['sha256'],
            '_discovery':discovery, '_retrieval_method':'browser'}


class NoticeWeb(NativeWeb):
    async def read(self, url):
        if not official_url(url,self.domains): raise WebError('OFFICIAL_URL_REQUIRED')
        target=pdf_target(url)
        if target:
            if not official_url(target,self.domains):raise WebError('OFFICIAL_REDIRECT_BLOCKED')
            url=target
        try: return await asyncio.wait_for(asyncio.to_thread(direct_read,url,self.domains),timeout=45)
        except WebError as error:
            if error.code in ('OFFICIAL_ADDRESS_BLOCKED','OFFICIAL_REDIRECT_BLOCKED'): raise
            primary = error
        except TimeoutError: primary=WebError('OFFICIAL_CONNECTION_FAILED')
        # The Chromium reader reconstructs empty JS shells without changing
        # the established direct reader for static HTML, attachments or PDFs.
        if primary.code == 'OFFICIAL_CONTENT_UNAVAILABLE' and official_url(url, DEFAULT_DOMAINS):
            try: return await render_notice(url)
            except WebError as error:
                if error.code in ('OFFICIAL_ADDRESS_BLOCKED','OFFICIAL_REDIRECT_BLOCKED'): raise
        # Native fetch can read some origins whose network or document handling differs.
        try:
            result=await super().read(url)
            result['_discovery']=inspect_text(result['url'],result['title'],result['text'])
            return result
        except WebError as error:
            if error.code=='MODEL_QUOTA_OR_AUTH': raise
            raise primary from None
