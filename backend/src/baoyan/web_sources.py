"""Official native Search/Fetch transport, reused by mentor and notice research."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import os
from urllib.parse import urlsplit, urlunsplit
import httpx2

def now(): return datetime.now(timezone.utc).isoformat()

class WebError(ValueError):
    def __init__(self, code): self.code = code


@dataclass(frozen=True)
class NativeSettings:
    key: str = field(repr=False)
    model: str

    @classmethod
    def from_env(cls):
        official = urlsplit(os.environ.get('MODEL_API_BASE', '')).hostname == 'api.deepseek.com'
        key = (os.environ.get('MODEL_API_KEY') if official else None) or os.environ.get('DEEPSEEK_API_KEY')
        model = os.environ.get('MODEL_NAME') if official else os.environ.get('DEEPSEEK_MODEL')
        if not key or not key.strip(): raise WebError('MODEL_NOT_CONFIGURED')
        return cls(key.strip(), model or 'deepseek-flash')


DEFAULT_DOMAINS = ('edu.cn', 'ac.cn', 'cas.cn')


def official_url(value, domains=DEFAULT_DOMAINS):
    try:
        uri = urlsplit(value)
        host = (uri.hostname or '').lower()
        if uri.scheme not in ('http', 'https') or uri.username or uri.password or uri.port not in (None, 80, 443):
            return None
        if not any(host.endswith('.' + suffix) or host == suffix for suffix in domains):
            return None
        return urlunsplit((uri.scheme, uri.netloc, uri.path or '/', uri.query, ''))
    except (ValueError, TypeError): return None


class NativeWeb:
    def __init__(self, settings, *, domains=DEFAULT_DOMAINS): self.settings, self.domains = settings, domains

    async def post(self, endpoint, payload):
        try:
            async with httpx2.AsyncClient(timeout=35, trust_env=False) as client:
                response = await client.post('https://api.deepseek.com/v1/tools/' + endpoint,
                    headers={'Authorization': 'Bearer ' + self.settings.key}, json=payload)
            if response.status_code == 402: raise WebError('MODEL_INSUFFICIENT_BALANCE')
            if response.status_code in (401, 429): raise WebError('MODEL_QUOTA_OR_AUTH')
            if response.status_code != 200: raise WebError('WEB_PAGE_UNAVAILABLE')
            return response.json()
        except WebError: raise
        except Exception: raise WebError('WEB_UNAVAILABLE') from None

    async def search(self, query, *, original_query=False):
        if not isinstance(query, str) or not 1 <= len(query.strip()) <= (1000 if original_query else 128):
            raise WebError('SEARCH_QUERY_INVALID')
        data = await self.post('search', {'query': query, 'count': 6, 'need_content': False})
        if not isinstance(data.get('results'), list): raise WebError('WEB_INVALID_RESPONSE')
        return [{'url': row['url'], 'title': str(row.get('title') or '')[:500],
                 **({'snippet': row['snippet'][:260]} if isinstance(row.get('snippet'), str) and row['snippet'] else {})}
                for row in data['results'] if isinstance(row, dict) and official_url(row.get('url'), self.domains)]

    async def read(self, url):
        url = official_url(url, self.domains)
        if not url: raise WebError('OFFICIAL_URL_REQUIRED')
        data = await self.post('fetch', {'url': url})
        if not isinstance(data.get('content'), str) or not data['content'].strip(): raise WebError('WEB_PAGE_UNAVAILABLE')
        content = data['content']
        title = str(data.get('title') or '')[:500]
        return {'url': url, 'title': title, 'text': title + '\n' + content[:18000],
                'text_truncated': len(content) > 18000, 'fetched_at': now(),
                'sha256': hashlib.sha256(content.encode()).hexdigest()}

