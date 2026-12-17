"""Keep the admission search qualifier out of publisher discovery."""
import pytest

from baoyan.modules.message_sources import wechat_search as ws


@pytest.mark.asyncio
@pytest.mark.parametrize('query, options, expected', [
    ('材料学院', {}, '材料学院 夏令营 公众号 site:edu.cn'),
    ('材料学院', {'publisher_lookup': False}, '材料学院 夏令营 公众号 site:edu.cn'),
    ('学院新闻', {'publisher_lookup': True}, '学院新闻 公众号 site:edu.cn'),
    ('夏令营', {'publisher_lookup': True}, '夏令营 公众号 site:edu.cn'),
])
async def test_school_query_for_publishers(monkeypatch, query, options, expected):
    calls = []

    async def search(self, term):
        assert self.domains == ws.DEFAULT_DOMAINS
        calls.append(term)
        return []

    monkeypatch.setattr(ws.NativeSettings, 'from_env', lambda: ws.NativeSettings('test', 'test'))
    monkeypatch.setattr(ws.NativeWeb, 'search', search)
    assert await ws.university_article_links(query, **options) == {}
    assert calls == [expected]
