"""Find publisher leads in a public operator directory, never as university evidence."""
import asyncio
from dataclasses import dataclass
import re
import time
import unicodedata

from baoyan.web_sources import WebError
from ..official_notices.reader import download
from .wechat_search import search_wechat, verified_identity


DIRECTORY = 'https://baoyanxinxi.com/history/'


@dataclass(frozen=True)
class Publisher:
    identifier: str
    name: str
    heading: str


# Directory labels are not always the publishing account names. These are
# reviewed identities only. Each request must discover and check a live article.
PUBLISHERS = (
    Publisher('MzkzNjM4MDA0NA==', '计算机保研信息平台', '计算机保研信息平台'),
    Publisher('MzkyMDcwNzY2NA==', '电气自动化保研信息', '电气自动化保研'),
    Publisher('Mzk0NDcxMzcwOA==', '机械&能源&自动化保研', '机械自动化保研'),
    Publisher('MzkxNTYzMDQxMg==', '夏令营信息差', '夏令营信息差'),
)


def find_publisher(name):
    term = unicodedata.normalize('NFKC', name).strip()
    return next((p for p in PUBLISHERS if term in (p.name, p.heading)), None)


def _check_page(url):
    if url != DIRECTORY:
        raise WebError('OFFICIAL_REDIRECT_BLOCKED')


def directory_link(publisher):
    from bs4 import BeautifulSoup

    url, mime, content = download(DIRECTORY, ('baoyanxinxi.com',), max_bytes=2_000_000, check_redirect=_check_page)
    _check_page(url)
    if mime.partition(';')[0].strip().lower() != 'text/html':
        return None
    soup = BeautifulSoup(content.decode('utf-8', errors='replace'), 'html.parser')
    links = []
    for card in soup.select('article.channel-account-record.wechat header'):
        headings = card.select('.channel-account-title h3')
        if len(headings) == 1 and headings[0].get_text(strip=True) == publisher.heading:
            links.extend(a.get('href', '') for a in card.select('a.channel-home-link'))
    if len(links) == 1 and re.fullmatch(r'https://mp\.weixin\.qq\.com/s/[A-Za-z0-9_-]{22}', links[0]):
        return links[0]
    return None


async def original(publisher, *, skip_keys=(), now=None):
    """An unavailable directory leaves ordinary search intact. A WeChat challenge stops here."""
    try:
        url = await asyncio.wait_for(asyncio.to_thread(directory_link, publisher), timeout=5)
    except (TimeoutError, WebError, OSError):
        return None
    if not url:
        return None
    try:
        result = await search_wechat('', direct_urls=(url,), publisher_id=publisher.identifier,
                                     allow_unlisted_publisher=True, skip_keys=skip_keys)
    except WebError as error:
        if error.code == 'FOLLOW_TEMPORARILY_UNAVAILABLE':
            return None
        raise
    if not result.items:
        # Only a scheduled check supplies keys from this subscription's
        # verified articles. An exact match is different from a missing page.
        return result if skip_keys and result._matched_history else None
    hit, = result.items
    if hit.read_status == 'verification_required':
        return result
    if (verified_identity(hit) and hit.publisher == publisher.name and not hit.evidence_url
            and hit.verified_publisher_id == publisher.identifier and type(hit._published_at) is int
            and 0 < hit._published_at <= (now if now is not None else int(time.time()))):
        return result
    return None
