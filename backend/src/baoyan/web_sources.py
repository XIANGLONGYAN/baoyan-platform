"""Official native Search/Fetch transport, reused by mentor and notice research."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import os
from urllib.parse import urlsplit, urlunsplit
import httpx2

def now(): return datetime.now(timezone.utc).isoformat()

class WebError(ValueError):
    status_code = None
    short_rate_limit = False

    def __init__(self, code, *, status=None, request_id=None, retry_after=None, transient=False):
        super().__init__(code)
        self.code = code
        self.status = status
        self.request_id = request_id
        self.retry_after = retry_after
        self.transient = transient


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
            if response.status_code in (401, 402, 403, 429):
                from .model_api import provider_status
                status = response.status_code
                code = {402: 'MODEL_INSUFFICIENT_BALANCE', 403: 'WEB_PAGE_UNAVAILABLE'}.get(status, 'MODEL_QUOTA_OR_AUTH')
                body = None
                if status == 429:
                    try:
                        body = response.json()
                    except (ValueError, TypeError, AttributeError):
                        body = getattr(response, 'text', '')
                headers = getattr(response, 'headers', None) or {}
                error = WebError(code, status=status, request_id=headers.get('x-request-id'),
                                 retry_after=headers.get('retry-after'), transient=status == 429)
                raise provider_status(error, status, headers, body)
            if response.status_code != 200:
                status = response.status_code
                code = {402: 'MODEL_INSUFFICIENT_BALANCE', 401: 'MODEL_QUOTA_OR_AUTH',
                        429: 'MODEL_QUOTA_OR_AUTH'}.get(status, 'WEB_PAGE_UNAVAILABLE')
                raise WebError(code, status=status, request_id=response.headers.get('x-request-id'),
                               retry_after=response.headers.get('retry-after'),
                               transient=status in (408, 429) or 500 <= status < 600)
            data = response.json()
            if not isinstance(data, dict):
                raise WebError('WEB_INVALID_RESPONSE')
            return data
        except WebError:
            raise
        except (httpx2.TimeoutException, httpx2.NetworkError):
            raise WebError('WEB_UNAVAILABLE', transient=True) from None
        except ValueError:
            raise WebError('WEB_INVALID_RESPONSE') from None
        except httpx2.RequestError:
            raise WebError('WEB_UNAVAILABLE') from None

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

