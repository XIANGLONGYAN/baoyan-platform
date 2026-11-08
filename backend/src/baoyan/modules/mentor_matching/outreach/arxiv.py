"""Bounded official arXiv Atom metadata; abstract HTML may collapse the author list."""
import asyncio,hashlib,re,threading,time
from datetime import datetime,timezone
from urllib.parse import urlsplit,urlencode
from xml.etree import ElementTree
import httpx2

_LOCK=threading.Lock()
_NEXT=0.0
ATOM='{http://www.w3.org/2005/Atom}'
ARXIV='{http://arxiv.org/schemas/atom}'


def identifier(url):
    try:
        uri=urlsplit(url)
        if uri.hostname not in ('arxiv.org','www.arxiv.org','export.arxiv.org') or uri.scheme not in ('http','https') or uri.username or uri.password or uri.port not in (None,80,443):return None
        match=re.fullmatch(r'/(?:abs|pdf|html)/((?:\d{4}\.\d{4,5}|[a-z][a-z.-]+/\d{7})(?:v\d+)?)(?:\.pdf)?/?',uri.path)
        return match[1] if match else None
    except (ValueError,TypeError):return None


def delay():
    global _NEXT
    with _LOCK:
        now=time.monotonic();slot=max(now,_NEXT);_NEXT=slot+3.05
    return max(0,slot-now)


def parse(data,article):
    if len(data)>2*1024*1024 or b'<!DOCTYPE' in data.upper() or b'<!ENTITY' in data.upper():raise ValueError('ARXIV_METADATA_INVALID')
    root=ElementTree.fromstring(data);entries=root.findall(ATOM+'entry')
    if len(entries)!=1:raise ValueError('ARXIV_METADATA_INVALID')
    entry=entries[0]
    def text(key):return re.sub(r'\s+',' ',entry.findtext(key,default='')).strip()
    returned=identifier(text(ATOM+'id'))
    if not returned or re.sub(r'v\d+$','',returned)!=re.sub(r'v\d+$','',article) or re.search(r'v\d+$',article) and returned!=article:raise ValueError('ARXIV_METADATA_ID_MISMATCH')
    title=text(ATOM+'title');authors=[a.findtext(ATOM+'name',default='').strip() for a in entry.findall(ATOM+'author')]
    if not title or not authors or not all(authors):raise ValueError('ARXIV_METADATA_INVALID')
    content='\n'.join(['arXiv官方Atom元数据（不是论文全文；submitted/updated不等于期刊发表日期）',f'arXiv ID: {returned}',f'Title: {title}','Authors: '+', '.join(authors),'Submitted (arXiv first submission): '+text(ATOM+'published'),'Updated (arXiv revision): '+text(ATOM+'updated'),'DOI (if provided): '+text(ARXIV+'doi'),'Journal reference (if provided): '+text(ARXIV+'journal_ref'),'Abstract: '+text(ATOM+'summary')])
    return {'url':'https://export.arxiv.org/api/query?'+urlencode({'id_list':article}),'title':'arXiv官方元数据 · '+title,'text':content[:18000],'text_truncated':len(content)>18000,'sha256':hashlib.sha256(data).hexdigest(),'fetched_at':datetime.now(timezone.utc).isoformat()}


async def read(url):
    article=identifier(url)
    if not article:raise ValueError('ARXIV_URL_REQUIRED')
    await asyncio.sleep(delay())
    async with httpx2.AsyncClient(timeout=20,trust_env=False,follow_redirects=False) as client:
        async with client.stream('GET','https://export.arxiv.org/api/query',params={'id_list':article},headers={'User-Agent':'YanluAI/0.2 (https://yanluai.cn; academic metadata)'}) as response:
            if response.status_code!=200:raise ValueError('ARXIV_METADATA_UNAVAILABLE')
            data=bytearray()
            async for chunk in response.aiter_bytes():
                data.extend(chunk)
                if len(data)>2*1024*1024:raise ValueError('ARXIV_METADATA_INVALID')
    return parse(bytes(data),article)
