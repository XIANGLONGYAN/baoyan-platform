"""Collect keyword matches through the configured source clients."""
import ipaddress
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from baoyan.web_sources import DEFAULT_DOMAINS, NativeSettings, NativeWeb, WebError, official_url
from ..information_search.api import source_url
from ..information_search.topic import identity
from ..official_notices.store import NoticeStore
from ..zhihu.connector import ZhihuSearch, ZhihuSearchError
from .scheduled import XHS_PEERS, dispatch, xhs_unavailable


def public_web(value):
    try:
        parts = urlsplit(value)
        host = parts.hostname
        if not host or '.' not in host or parts.username or parts.password or parts.scheme not in ('http', 'https'):
            return False
        if parts.port not in (None, 80, 443):
            return False
        excluded = (*DEFAULT_DOMAINS,'edu','edu.hk','edu.tw','ac.uk','ac.jp','mp.weixin.qq.com','xiaohongshu.com','xhslink.com','xhslink.cn','zhihu.com','localhost','local','internal','test','invalid')
        if official_url(value, excluded):
            return False
        try:
            ipaddress.ip_address(host)
            return False
        except ValueError:
            return True
    except (ValueError, TypeError):
        return False


async def collect(settings, owner, channel, scope, keyword):
    query = ' '.join(filter(None, (scope.school, scope.department, keyword)))
    # Long school or department names still participate in result validation.
    terms = [value.casefold().replace(' ', '') for value in (scope.school, scope.department, keyword) if value]
    if channel in XHS_PEERS:
        # Both stored names refer to the same source. Don't switch providers
        # while restoring a watch or while one service is disabled.
        if error := xhs_unavailable(settings.collection_enabled):
            raise WebError(error)
        from ..information_search import diandian
        root = Path(os.environ.get('XHS_DIANDIAN_PROFILE_ROOT') or settings.data_dir / 'diandian-profiles')
        response = await diandian.search(root, owner, diandian.build_question(query, [query], [], ''))
        sources = await diandian.collect_sources(response)
        if not response.get('reference_count'):
            raise WebError('DIANDIAN_REFERENCES_MISSING')
        if not sources:
            raise WebError('DIANDIAN_REFERENCES_UNREADABLE')
        matches = []
        for source in sources:
            content = (source.title + source.read_text).casefold().replace(' ', '')
            if not all(term in content for term in terms):
                continue
            key = urlsplit(source.url).path.rstrip('/').split('/')[-1] if diandian.is_note(source.url) else source.url
            if channel == 'xiaohongshu' and diandian.is_note(source.url):
                key = urlsplit(source.url).path.rstrip('/')
            matches.append((key, source.title, source.url, source.excerpt))
        return matches
    if channel == 'web':
        client = NativeWeb(NativeSettings.from_env())
        data = await client.post('search', {'query':query[:128], 'count':6, 'need_content':False})
        hits = data.get('results') if isinstance(data,dict) else None
        if not isinstance(hits, list):
            raise WebError('WEB_INVALID_RESPONSE')
        rows = [(h.get('title'),h.get('url'),h.get('snippet')) for h in hits if isinstance(h,dict) and public_web(h.get('url'))]
    elif channel == 'zhihu':
        try:
            client = ZhihuSearch.from_environment(quota_lock=settings.data_dir / 'zhihu-quota.sqlite3')
            if client is None:
                raise WebError('ZHIHU_NOT_CONFIGURED')
            hits = await client.search(query[:96], count=3)
        except ZhihuSearchError as exc:
            raise WebError(str(exc)) from None
        except ValueError:
            raise WebError('ZHIHU_NOT_CONFIGURED') from None
        rows = [(h.title,h.url,h.excerpt) for h in hits]
    else:
        raise WebError('WATCH_INSTRUCTION_UNSUPPORTED')
    matches = []
    for title,url,excerpt in rows:
        if not isinstance(title,str) or not title or not isinstance(url,str):
            continue
        if channel != 'web' and not source_url(channel,url):
            continue
        excerpt = excerpt if isinstance(excerpt,str) else ''
        text = (title + excerpt).casefold().replace(' ','')
        if all(term in text for term in terms):
            key = json.dumps(identity(channel,url), ensure_ascii=False)
            matches.append((key,title,url,excerpt))
    return matches


def run(settings):
    import os
    from functools import partial
    path = os.environ.get('BAOYAN_MESSAGE_DB') or settings.data_dir / 'message-sources.sqlite3'
    notices = NoticeStore(settings.data_dir / 'official-notices.sqlite3')
    dispatch(path, notices, partial(collect, settings))
