"""A degree-specific request should reach the right admissions document before the page cap."""
import pytest

from baoyan.modules.information_search import official
from test_official_direct import HOST, INDEX, detail, html, site


@pytest.mark.asyncio
@pytest.mark.parametrize('degree', ['博士', '硕士', '硕士和博士', ''])
async def test_admission_degree_scopes_live_reads(site, degree):
    docs, visits = site
    issuer = '厦门大学能源学院'
    question = issuer + '2027年' + degree + '研究生招生简章'
    chosen = degree if degree in ('博士', '硕士') else '博士'
    other = '硕士' if chosen == '博士' else '博士'
    topics = [other + '研究生招生简章', '推荐免试攻读研究生报名通知', '博士后招收通知',
              chosen + '研究生招生实施办法', chosen + '研究生招生简章']
    urls = [HOST + f'/info/1056/{i}.htm' for i in range(610, 615)]
    listing = ''
    for url, topic in zip(urls, topics):
        title = issuer + '2027年' + topic
        listing += f'<a href="{url}">{title}</a>'
        docs[url] = detail(title)
    docs[INDEX] = html('通知公告-' + issuer, listing)
    results = await official.search_official('student', question)
    if degree in ('博士', '硕士'):
        assert visits == [INDEX, urls[4], urls[3]]
        assert [r['url'] for r in results] == [urls[4], urls[3]]
    else:
        assert {urls[0], urls[4]} <= {r['url'] for r in results}
