"""Stable identities shared by keyword dispatch and the latest-message feed."""
import re
from urllib.parse import urlsplit


def distinct_deliveries(rows, limit):
    """Count distinct platform links before applying the display limit."""
    seen = set()
    count = 0
    for row in rows:
        identity = delivery_identity(row[3], row[2])
        if identity:
            if identity in seen:
                continue
            seen.add(identity)
        yield row
        count += 1
        if count >= limit:
            break


def delivery_identity(channel, url):
    if not url:
        return None
    if channel in ('web', 'zhihu'):
        from ..zhihu.connector import canonical_content_url
        canonical = canonical_content_url(url)
        if canonical:
            return canonical
    if channel in ('web', 'xiaohongshu', 'diandian'):
        try:
            parsed = urlsplit(url)
        except ValueError:
            return None
        if parsed.scheme in ('http', 'https') and parsed.netloc.lower() in ('www.xiaohongshu.com', 'xiaohongshu.com'):
            note = re.match(r'^/(?:explore|discovery/item|search_result)/([0-9a-f]{24})(?:/|$)', parsed.path)
            if note:
                return 'xiaohongshu:' + note[1]
    return None
