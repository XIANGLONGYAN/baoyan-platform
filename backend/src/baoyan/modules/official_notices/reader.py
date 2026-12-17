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
import json
import re
import socket
import ssl
import time
from urllib.parse import quote, urljoin, urlsplit
from baoyan.web_sources import DEFAULT_DOMAINS, NativeWeb, WebError, official_url, now
from .discovery import VOID, inspect_html, inspect_text, pdf_target

MAX_BYTES = 2 * 1024 * 1024
MAX_TEXT_CHARS = 18_000
MAX_PDF_PAGES = 80
VIEW_COUNT = re.compile(
    r'(?<!\S)(?:浏览|阅读|点击|访问)(?:次数|量|数)?[ \t]*[:：][ \t]*'
    r'\d[\d,，]*[ \t]*次?(?=\s|$)'
)
VSB_PDF = re.compile(
    r"""\bshowVsbpdfIframe\s*\(\s*(['"])("""
    r"""/virtual_attach_file\.vsb\?[A-Za-z0-9_=&%+.-]{1,2048}"""
    r"""|/__local/(?:[a-zA-Z0-9_-]{1,64}/){1,8}[a-zA-Z0-9_-]{1,200}\.[pP][dD][fF]"""
    r""")\1\s*,"""
)


def check_access_page(title, text):
    """Reject campus-only interstitials, even when the server returns HTTP 200."""
    if len(text) <= 600 and re.search(
        r'您(?:当前|所在)?(?:的)?(?:ip|地址|网络)(?:地址)?(?:并非|不属于|不是|不在)校内',
        re.sub(r'\s+', '', text), re.I,
    ) and (not title or re.search(r'提示|校内访问|访问受限|权限不足', title)):
        raise WebError('OFFICIAL_ACCESS_RESTRICTED')


class PageText(HTMLParser):
    def __init__(self, *, article_class=None):
        super().__init__(convert_charrefs=True)
        self.parts = []; self.main = []; self.title = []; self.depth = 0
        self.main_depth = None; self.skip_depth = None; self.in_title = False; self.attachments = []
        self.anchor = None
        self.has_main = False
        self.article_class = article_class
        self.in_article_script = False

    def handle_starttag(self, tag, attrs):
        attrs = {key: value or '' for key, value in attrs}
        attachment = attrs.get('pdfsrc') or (attrs.get('src') if tag in ('iframe','embed') else attrs.get('href') if tag == 'a' else None)
        if (attachment and re.search(r'\.pdf(?:[?#]|$)', attachment, re.I)
                and (not self.article_class or self.main_depth is not None)):
            self.attachments.append(attachment)
            self.emit('\n[PDF附件]('+attachment+')\n')
        if tag in VOID:
            if tag in ('br','hr'): self.emit('\n')
            return
        self.depth += 1
        if tag == 'script' and self.main_depth is not None and self.skip_depth is None:
            self.in_article_script = True
        if tag in ('script','style','noscript','svg'): self.skip_depth = self.skip_depth or self.depth
        if tag == 'title': self.in_title = True
        marker = attrs.get('class','')+' '+attrs.get('id','')
        is_article = (self.article_class in attrs.get('class', '').split() if self.article_class
                      else tag == 'article' or re.search(r'wp_articlecontent|v_news_content|Article_Content|article[-_]body', marker, re.I))
        if self.main_depth is None and is_article:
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
        if tag == 'script': self.in_article_script = False
        if tag == 'a':
            if self.anchor:self.emit(']('+self.anchor+')')
            self.anchor = None
        if tag in ('p','div','li','tr','h1','h2','h3'): self.emit('\n')
        if tag == 'title': self.in_title = False
        if self.main_depth == self.depth: self.main_depth = None
        if self.skip_depth == self.depth: self.skip_depth = None
        self.depth = max(0, self.depth-1)

    def handle_data(self, data):
        if self.in_article_script:
            # Read only a literal same-site VSB attachment path. Never run page code.
            for match in VSB_PDF.finditer(data):
                path = match[2]
                if path.startswith('/__local/') or re.search(r'[?&]e=\.pdf(?:&|$)', path, re.I):
                    self.attachments.append(path)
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


def connect_public_origin(addresses, port, hostname, tls):
    # Give the alternate address family a turn even with several DNS records.
    addresses = list(addresses)
    first_version = ipaddress.ip_address(addresses[0]).version
    for index, address in enumerate(addresses[1:], start=1):
        if ipaddress.ip_address(address).version != first_version:
            addresses.insert(1, addresses.pop(index))
            break
    deadline = time.monotonic() + 10
    context = ssl.create_default_context() if tls else None
    for index, address in enumerate(addresses):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        timeout = min(remaining, 2.0) if index + 1 < len(addresses) else remaining
        sock = None
        try:
            sock = socket.create_connection((address, port), timeout=timeout)
            if context:
                sock = context.wrap_socket(sock, server_hostname=hostname)
            if len(addresses) > 1:
                sock.settimeout(10)
            return sock
        except ssl.SSLCertVerificationError:
            if sock is not None:
                sock.close()
            raise
        except OSError:
            if sock is not None:
                sock.close()
    raise OSError('Public origin connection failed')


def download(url, domains, *, max_bytes=MAX_BYTES, check_redirect=None):
    for hop in range(4):
        url = official_url(url, domains)
        if not url: raise WebError('OFFICIAL_REDIRECT_BLOCKED')
        uri = urlsplit(url); port = uri.port or (443 if uri.scheme == 'https' else 80)
        # Encode only the request target. Keep the official URL and any
        # existing escapes in CMS file names and query parameters intact.
        if not uri.netloc.isascii():
            raise WebError('OFFICIAL_CONTENT_UNAVAILABLE')
        try:
            safe = "/:@!$&'()*+,;=%[]"
            target = quote(uri.path or '/', safe=safe)
            if uri.query:
                target += '?' + quote(uri.query, safe=safe + '?')
        except UnicodeError:
            raise WebError('OFFICIAL_CONTENT_UNAVAILABLE') from None
        addresses = public_addresses(uri.hostname, port)
        connection = http.client.HTTPConnection(uri.hostname, port, timeout=10)
        try:
            connection.sock = connect_public_origin(addresses, port, uri.hostname, uri.scheme == 'https')
            connection.request('GET', target, headers={'Host':uri.netloc,'User-Agent':'Mozilla/5.0 (compatible; YanluAI official notice reader)','Accept':'text/html,application/pdf,text/plain','Accept-Encoding':'identity'})
            response = connection.getresponse()
            if response.status in (301,302,303,307,308):
                location = response.getheader('Location')
                if not location: raise WebError('OFFICIAL_REDIRECT_BLOCKED')
                if hop == 0 and response.status == 302 and check_redirect is None:
                    from .title_alerts import check_location
                    check_location(url, location)
                url = urljoin(url,location)
                if check_redirect is not None:
                    check_redirect(url)
                continue
            if response.status in (401,403,429): raise WebError('OFFICIAL_ACCESS_RESTRICTED')
            if response.status != 200: raise WebError('OFFICIAL_HTTP_ERROR')
            content = response.read(max_bytes+1)
            if len(content)>max_bytes: raise WebError('OFFICIAL_PAGE_TOO_LARGE')
            # HTTPResponse.read(n) can silently return a short body on EOF.
            length = response.getheader('Content-Length')
            if response.getheader('Content-Range') or (length is not None and (
                not re.fullmatch(r'[0-9]{1,20}', length.strip()) or int(length) != len(content)
            )):
                raise WebError('OFFICIAL_CONNECTION_FAILED')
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


def _article_fingerprint(title, published, body, attachments):
    """Identify full source content, independently of the extracted PDF text."""
    normalized = VIEW_COUNT.sub('', body)
    documents = []
    for link, child, digest in attachments:
        uri = urlsplit(child)
        if uri.path == '/virtual_attach_file.vsb':
            # A VSB access signature can change on every visit. Keep the file ID.
            query = '&'.join(part for part in uri.query.split('&') if not part.startswith('afc='))
            child = uri._replace(query=query).geturl()
            normalized = normalized.replace('](' + link + ')', '](' + child + ')')
        documents.append((child, digest))
    payload = [title, published, ' '.join(normalized.split()), documents]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False).encode()).hexdigest()


def direct_read(url, domains, *, attachments=True, downloaded=None):
    target = pdf_target(url)
    if target:
        if not official_url(target,domains):raise WebError('OFFICIAL_REDIRECT_BLOCKED')
        result=direct_read(target,domains,attachments=False)
        result['_discovery']={'kind':'document','links':[],'via':url}
        return result
    final_url, mime, content = downloaded if downloaded is not None else download(url, domains)
    if not official_url(final_url, domains):
        raise WebError('OFFICIAL_REDIRECT_BLOCKED')
    metadata = {'kind':'document','links':[]}
    fingerprint = None
    if 'pdf' in mime.lower() or content.startswith(b'%PDF'):
        from pypdf import PdfReader
        try:
            pdf = PdfReader(io.BytesIO(content))
            page_count = len(pdf.pages)
            if page_count > MAX_PDF_PAGES: raise WebError('OFFICIAL_PAGE_TOO_LARGE')
            # Sparse interview lists can span many pages yet fit the stored body.
            # Count page separators too, and stop before decoding unused pages.
            pages = []
            size = 0
            for page in pdf.pages:
                chunk = page.extract_text() or ''
                size += len(chunk) + (1 if pages else 0)
                pages.append(chunk)
                if size >= MAX_TEXT_CHARS:
                    break
            text = '\n'.join(pages)
        except WebError: raise
        except Exception: raise WebError('OFFICIAL_PDF_UNREADABLE') from None
        if len(text.strip())<60: raise WebError('OFFICIAL_SCANNED_PDF')
        title = pdf_heading(pages[0]) or final_url.rsplit('/', 1)[-1]
        truncated = len(pages) < page_count or len(text) > MAX_TEXT_CHARS
        if content.startswith(b'%PDF-') and content.rstrip().endswith(b'%%EOF'):
            fingerprint = hashlib.sha256(content).hexdigest()
    else:
        attachments_truncated = False
        empty_article = False
        if not any(t in mime.lower() for t in ('html','text/plain')): raise WebError('OFFICIAL_FORMAT_UNSUPPORTED')
        match = re.search(br'charset\s*=\s*["\x27]?([\w-]+)', content[:5000], re.I)
        declared = re.search(r'charset=([\w-]+)',mime,re.I)
        encoding = declared.group(1) if declared else match.group(1).decode('ascii') if match else 'utf-8'
        try: raw = content.decode(encoding)
        except (UnicodeError,LookupError): raw = content.decode('gb18030',errors='replace')
        if 'text/plain' in mime:
            title=''; text=raw
            if attachments:
                fingerprint = hashlib.sha256(content).hexdigest()
        else:
            metadata=inspect_html(final_url,raw)
            uri = urlsplit(final_url)
            sjtu_notice = uri.hostname == 'me.sjtu.edu.cn' and re.fullmatch(r'/YanJS/mainnotice/\d+\.html', uri.path)
            parser = PageText(article_class='snr' if sjtu_notice else None)
            parser.feed(raw)
            if sjtu_notice and not parser.has_main:
                parser = PageText()
                parser.feed(raw)
            title=''.join(parser.title).strip();text=parser.text()
            empty_article = parser.has_main and not ''.join(parser.main).strip()
            if empty_article:
                text = ''
            body_text = text
            unique = list(dict.fromkeys(parser.attachments))
            documents = []
            # Chinese university CMS pages often embed a PDF via pdfsrc, without
            # any readable article body. Read the actual attachment, not menus.
            if attachments and unique:
                attachments_truncated = len(unique)>2
                for link in unique[:2]:
                    child = official_url(urljoin(final_url, link), domains)
                    if not child: continue
                    vsb = link.startswith(('/virtual_attach_file.vsb?', '/__local/'))
                    try:
                        # A PDF URL can return a 200 HTML login page. Never
                        # append such a response as the attachment's body.
                        downloaded_pdf = download(child, domains)
                        if not downloaded_pdf[2].startswith(b'%PDF'):
                            raise WebError('OFFICIAL_PDF_UNREADABLE')
                        attachment = direct_read(child, domains, attachments=False, downloaded=downloaded_pdf)
                    except WebError as error:
                        if error.code in ('OFFICIAL_ADDRESS_BLOCKED','OFFICIAL_REDIRECT_BLOCKED'):raise
                        metadata.setdefault('warnings',[]).append(error.code)
                        attachments_truncated=True
                        continue
                    attachments_truncated = attachments_truncated or attachment['text_truncated']
                    # Recursive reads disable HTML fingerprints, so only a complete
                    # PDF can contribute here, never a login page served as text.
                    if digest := attachment.get('_content_fingerprint'):
                        documents.append((link, child, digest))
                    empty_article = False
                    # VSB query signatures can rotate. Keep them out of the body and version hash.
                    if vsb:
                        body = attachment['text'].partition('\n')[2]
                        text += '\n附件原文（PDF）\n' + body
                    else:
                        text += '\n附件原文（'+child+'）：\n'+attachment['text']
            full = ''.join(v for v in parser.parts if isinstance(v,str))
            published = re.search(r'发布时间[：:]\s*\d{4}[-年./]\d{1,2}[-月./]\d{1,2}日?',full)
            if published: text=published.group()+'\n'+text
            elif metadata.get('publication_text'):text=metadata['publication_text']+'\n'+text
            if attachments and len(documents) == len(unique):
                date = published.group() if published else metadata.get('publication_text', '')
                fingerprint = _article_fingerprint(title, date, body_text, documents)
        check_access_page(title, text)
        navigable=metadata.get('kind') in ('home','section') and metadata.get('links')
        if empty_article and not navigable:
            raise WebError('OFFICIAL_CONTENT_UNAVAILABLE')
        if (len(text)<60 and not navigable) or re.search(r'访问验证|安全验证|请输入验证码|just a moment|access denied',title,re.I):
            raise WebError('OFFICIAL_CONTENT_UNAVAILABLE')
        truncated = len(text) > MAX_TEXT_CHARS or attachments_truncated
    result = {'url':final_url,'title':title[:500],'text':title+'\n'+text[:MAX_TEXT_CHARS], 'text_truncated':truncated,'fetched_at':now(),'sha256':hashlib.sha256(text.encode()).hexdigest(), '_discovery':metadata}
    if fingerprint:
        result['_content_fingerprint'] = fingerprint
    return result


async def render_notice(url, *, domains=DEFAULT_DOMAINS):
    from ..information_search.browser import read_in_browser
    rendered = await read_in_browser(url, domains=domains)
    title = (rendered['article_heading'] or rendered['title'])[:500]
    text = rendered['text']
    check_access_page(title, text)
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
    def __init__(self, settings, *, domains=DEFAULT_DOMAINS, school_scoped=False):
        super().__init__(settings, domains=domains)
        self.school_scoped = school_scoped

    async def read(self, url):
        domains = self.domains
        if self.school_scoped:
            from .follow_index import school_scope
            scope = school_scope(url, domains)
            if not scope:
                raise WebError('OFFICIAL_REDIRECT_BLOCKED')
            domains = (scope,)
        if not official_url(url,self.domains): raise WebError('OFFICIAL_URL_REQUIRED')
        target=pdf_target(url)
        if target:
            if not official_url(target,domains):raise WebError('OFFICIAL_REDIRECT_BLOCKED')
            url=target
        try: return await asyncio.wait_for(asyncio.to_thread(direct_read,url,domains),timeout=45)
        except WebError as error:
            if error.code in ('OFFICIAL_ADDRESS_BLOCKED','OFFICIAL_REDIRECT_BLOCKED','OFFICIAL_ACCESS_RESTRICTED'): raise
            primary = error
        except TimeoutError: primary=WebError('OFFICIAL_CONNECTION_FAILED')
        # The Chromium reader reconstructs empty JS shells without changing
        # the established direct reader for static HTML, attachments or PDFs.
        if primary.code == 'OFFICIAL_CONTENT_UNAVAILABLE' and official_url(url, DEFAULT_DOMAINS):
            try: return await render_notice(url, domains=domains if self.school_scoped else DEFAULT_DOMAINS)
            except WebError as error:
                if error.code in ('OFFICIAL_ADDRESS_BLOCKED','OFFICIAL_REDIRECT_BLOCKED','OFFICIAL_ACCESS_RESTRICTED'): raise
        # The native transport does not expose its redirect chain. Scheduled
        # subscriptions must verify the university on every hop.
        if self.school_scoped:
            raise primary
        # Native fetch can read some origins whose network or document handling differs.
        try:
            result=await super().read(url)
            check_access_page(result['title'], result['text'])
            result['_discovery']=inspect_text(result['url'],result['title'],result['text'])
            result['_retrieval_method']='official_fetch'
            return result
        except WebError as error:
            if error.status_code in (401, 403) or error.code in (
                    'MODEL_QUOTA_OR_AUTH', 'MODEL_INSUFFICIENT_BALANCE', 'OFFICIAL_ACCESS_RESTRICTED'):
                raise
            raise primary from None
