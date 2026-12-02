"""Private WeRSS API adapter. Paths and fields follow rachelos/we-mp-rss APIs.

Only the operator-configured origin receives HTTP requests; upstream avatar URLs
are intentionally never forwarded to the subscription endpoint.
"""
import base64
import json
import logging
import os
import re
from urllib.parse import quote, urlsplit

import httpx
from baoyan.web_sources import WebError

logger = logging.getLogger(__name__)


def request_failure(phase, kind):
    # Fixed fields only: request URLs and exception text can contain credentials.
    logger.warning(json.dumps({'event': 'werss_request', 'phase': phase, 'error_type': kind}))


def configured():
    base = os.getenv('BAOYAN_WERSS_URL', '').strip()
    token = os.getenv('BAOYAN_WERSS_TOKEN', '').strip()
    access = os.getenv('BAOYAN_WERSS_ACCESS_KEY', '').strip()
    secret = os.getenv('BAOYAN_WERSS_SECRET_KEY', '').strip()
    return bool(base and (token or (access and secret)))


def article_url(value):
    from .wechat import article_url as validated_url
    try:
        validated_url(value)
        return not any(c.isspace() for c in value)
    except (TypeError, ValueError):
        return False


def identity(biz):
    try:
        decoded = base64.b64decode(biz, validate=True).decode('ascii')
        if not decoded.isdigit() or len(decoded) > 32:
            raise ValueError
        return 'MP_WXS_' + decoded
    except (ValueError, UnicodeError):
        raise WebError('FOLLOW_TARGET_INVALID') from None


class WeRSS:
    def __init__(self):
        self.base = os.getenv('BAOYAN_WERSS_URL', '').strip().rstrip('/')
        self.token = os.getenv('BAOYAN_WERSS_TOKEN', '').strip()
        access = os.getenv('BAOYAN_WERSS_ACCESS_KEY', '').strip()
        secret = os.getenv('BAOYAN_WERSS_SECRET_KEY', '').strip()
        self.authorization = 'AK-SK ' + access + ':' + secret if access and secret else 'Bearer ' + self.token
        p = urlsplit(self.base)
        if not configured():
            raise WebError('WERSS_NOT_CONFIGURED')
        if p.scheme not in {'http', 'https'} or not p.netloc or p.username or p.password or p.query or p.fragment:
            raise WebError('WERSS_NOT_CONFIGURED')

    def request(self, method, path, **kwargs):
        guard = getattr(self, "before_request", None)
        if guard is not None:
            guard()
        phase = 'refresh' if path.startswith('/mps/update/') else 'article_list' if path == '/articles' else 'discovery'
        failure_kind = 'UpstreamResponseError'
        try:
            with httpx.Client(timeout=25, follow_redirects=False, trust_env=False) as client:
                r = client.request(method, self.base + path,
                                   headers={'Authorization': self.authorization}, **kwargs)
                if r.status_code in (401, 403):
                    raise WebError('WERSS_AUTH_REQUIRED')
                r.raise_for_status()
                body = r.json()
                if not isinstance(body, dict):
                    raise ValueError
                failure = body.get('detail', body)
                if isinstance(failure, dict) and failure.get('code') != 0:
                    message = str(failure.get('message', ''))
                    if 'WeRSS upstream request timeout' in message:
                        failure_kind = 'UpstreamTimeout'
                        raise WebError('WERSS_UNAVAILABLE')
                    if 'WeRSS upstream network failure' in message:
                        failure_kind = 'UpstreamNetworkError'
                        raise WebError('WERSS_UNAVAILABLE')
                    if failure.get('code') == 40402:
                        raise WebError('FOLLOW_SOURCE_BUSY')
                    if ('200013' in message
                            or 'freq control' in message.lower() or 'rate limit' in message.lower()):
                        callback = getattr(self, 'on_rate_limited', None)
                        if callback is not None:
                            callback()
                        raise WebError('WERSS_RATE_LIMITED')
                    if any(word in message for word in ('\u626b\u7801', '\u6388\u6743', 'Cookie', '\u767b\u5f55')):
                        raise WebError('WERSS_AUTH_REQUIRED')
                    raise ValueError
                data = body['data']
                if not isinstance(data, dict):
                    raise ValueError
                return data
        except WebError as error:
            request_failure(phase, error.code if error.code != 'WERSS_UNAVAILABLE' else failure_kind)
            raise
        except (httpx.HTTPError, ValueError, KeyError) as error:
            kind = next((cls.__name__ for cls in (httpx.TimeoutException, httpx.ConnectError, httpx.HTTPStatusError,
                                                  httpx.HTTPError, ValueError, KeyError) if isinstance(error, cls)), 'OtherError')
            request_failure(phase, kind)
            raise WebError('WERSS_UNAVAILABLE') from None

    def candidate(self, biz, label, description='', title='', url=''):
        identity(biz)
        if not isinstance(label, str) or not label.strip():
            raise WebError('WERSS_UNAVAILABLE')
        return dict(biz=biz, label=label[:255], description=str(description or '')[:500],
                    article_title=str(title or '')[:500], article_url=url if article_url(url) else '')

    def discover(self, query):
        if query.startswith(('http:', 'https:')):
            if not article_url(query):
                raise WebError('FOLLOW_TARGET_INVALID')
            data = self.request('POST', '/mps/by_article', params={'url': query})
            info = data.get('mp_info') or {}
            return [self.candidate(info.get('biz', ''), info.get('mp_name', ''), title=data.get('title', ''), url=query)]
        # Title lookup is explicitly limited to articles already in this service.
        articles = self.request('GET', '/articles', params={'search': query, 'limit': 10})
        result = []
        for item in articles.get('list', [])[:10]:
            mp = item.get('mp_id', '')
            if not re.fullmatch(r'MP_WXS_[0-9]{1,32}', mp):
                continue
            feed = self.request('GET', '/mps/' + quote(mp, safe=''))
            result.append(self.candidate(feed.get('faker_id', ''), feed.get('mp_name', ''),
                                         title=item.get('title', ''), url=item.get('url', '')))
        try:
            accounts = self.request('GET', '/mps/search/' + quote(query, safe=''), params={'limit': 10})
            for item in accounts.get('list', [])[:10]:
                result.append(self.candidate(item.get('fakeid', ''), item.get('nickname', ''), item.get('signature', '')))
        except WebError as error:
            if error.code == 'WERSS_RATE_LIMITED' or not result:
                raise
        return list({c['biz']: c for c in reversed(result)}.values())

    def subscribe(self, candidate):
        biz = candidate['biz']
        expected = identity(biz)
        data = self.request('POST', '/mps', json={'mp_name': candidate['label'], 'mp_id': biz,
                                                'mp_intro': candidate['description'][:255]})
        if data.get('id') != expected or data.get('faker_id') != biz:
            raise WebError('WERSS_UNAVAILABLE')
        return expected

    def collect(self, criteria):
        mp = identity(criteria['werss_biz'])
        if criteria.get('werss_id') != mp:
            raise WebError('FOLLOW_TARGET_INVALID')
        refresh_error = None
        try:
            self.request('GET', '/mps/update/' + quote(mp, safe=''),
                         params={'start_page': 0, 'end_page': 1}, timeout=15)
        except WebError as error:
            refresh_error = error.code
        result = []
        # Bounded pages; stable URL keys survive repeated runs and service restarts.
        for offset in range(0, 1000, 100):
            try:
                data = self.request('GET', '/articles', params={'mp_id': mp, 'limit': 100, 'offset': offset})
            except WebError:
                if refresh_error == 'WERSS_RATE_LIMITED':
                    return result, refresh_error
                raise
            rows = data.get('list', [])
            for item in rows:
                url = item.get('url', '')
                if item.get('mp_id') != mp or not article_url(url) or not item.get('title'):
                    continue
                from baoyan.modules.message_sources.wechat import query_params
                explicit = query_params(urlsplit(url).query, keep_blank_values=True).get('__biz')
                if explicit is not None and explicit != [criteria['werss_biz']]:
                    continue
                from baoyan.modules.message_sources.wechat_search import article_key
                import json
                identity_key = article_key(url)
                if isinstance(identity_key, tuple) and identity_key[0] != criteria['werss_biz']:
                    continue
                key = json.dumps(identity_key)
                result.append((key, item['title'], url, item.get('description') or ''))
            if len(rows) < 100:
                break
        return result, refresh_error
