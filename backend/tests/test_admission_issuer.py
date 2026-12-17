"""Campus verification supplies identity only, never a quote or a cross-domain grant."""
import asyncio
import re
from unittest.mock import AsyncMock

import pytest

from baoyan.modules.information_search import official
from baoyan.modules.information_search.admission_issuer import confirm_missing_issuers
from baoyan.web_sources import WebError

SCHOOL = '样例农业大学'
ROOT = 'https://www.school.edu.cn/'
TITLE = SCHOOL + '2027年接收优秀应届本科毕业生免试攻读研究生工作办法'
GOOD = f'<title>{SCHOOL}</title>'
BODY = '符合条件的考生应于九月一日之前提交申请，推免报名材料须经院系审核。'


def page(domain='yz.school.edu.cn', title=TITLE, text=BODY):
    return dict(url=f'https://{domain}/2026/news.htm',title=title,text=text)


def install(monkeypatch, html=GOOD, final=ROOT, mime='text/html'):
    reads=[]
    def fake(url, domains, *, check_redirect):
        reads.append(url)
        check_redirect(final)
        return final, mime, html.encode()
    monkeypatch.setattr(official,'download',fake)
    return reads


async def check(pages, timeout=4, school=SCHOOL):
    return await confirm_missing_issuers(pages,school,asyncio.get_running_loop().time()+timeout)


@pytest.mark.asyncio
async def test_one_https_root_check_for_all_matching_notices_not_routed_links(monkeypatch):
    reads=install(monkeypatch)
    original=page()
    unit=page(domain='bio.school.edu.cn',title=SCHOOL+'生命学院夏令营通知')
    pages=[(original,'browser'),(unit,'official_reader'),(page(),'official_index'),WebError('OFFICIAL_CONTENT_UNAVAILABLE')]
    checked=await check(pages)
    assert reads==[ROOT]
    assert not official.school_owns_page(original,SCHOOL)
    assert all(official.school_owns_page(p,SCHOOL) for p,m in checked[:2])
    assert not official.school_owns_page(checked[2][0],SCHOOL)
    assert checked[-1] is pages[-1]
    assert not official.school_owns_page({**checked[0][0],'url':unit['url']},SCHOOL)
    assert not official.school_owns_page(checked[0][0],'其他大学')
    assert not official.excerpt_from(checked[0][0],SCHOOL,'生物学院',re.compile('推免'))


@pytest.mark.asyncio
@pytest.mark.parametrize(('html','final','mime'),[
    ('<title>其他大学</title>'+SCHOOL,ROOT,'text/html'),
    (GOOD,'https://www.school.edu.cn.example.org/','text/html'),
    (GOOD,'http://www.school.edu.cn/','text/html'),
    (GOOD,ROOT,'application/pdf'),
    (f'<title>{SCHOOL}附属医院</title>',ROOT,'text/html'),
    (f'<title>{SCHOOL}-University</title><main><footer>版权所有 {SCHOOL}</footer></main>',ROOT,'text/html'),
])
async def test_mismatch_or_redirect_never_confirms(monkeypatch,html,final,mime):
    install(monkeypatch,html,final,mime)
    pages=[(page(),'browser')]
    assert await check(pages)==pages


@pytest.mark.asyncio
async def test_bilingual_school_title_confirmed_by_issuer_only(monkeypatch):
    install(monkeypatch,f'<title>{SCHOOL} | Example University</title><footer>版权所有：{SCHOOL}</footer>')
    checked=await check([(page(),'browser')])
    assert official.school_owns_page(checked[0][0],SCHOOL)


@pytest.mark.asyncio
async def test_never_spend_budget_on_other_school_unread_or_non_admission_documents(monkeypatch):
    reads=install(monkeypatch)
    pages=[(p,'browser') for p in [
        page(title='转发：'+TITLE),page(title=SCHOOL+'科研讲座'),page(title='其他大学推免申请'),
        page(domain='foo.example.com'),page(domain='cs.zju.edu.cn'),page(text=''),
        {**page(),'url':'https://yz.school.edu.cn/search/index'},
    ]]
    assert await check(pages)==pages
    assert await check([(page(),'browser')],timeout=-1)==[(page(),'browser')]
    assert not reads


@pytest.mark.asyncio
async def test_workflow_reads_corroborated_evidence_and_respects_year(monkeypatch):
    reads=install(monkeypatch)
    item=page()
    mock=AsyncMock(return_value=(item,'browser'))
    monkeypatch.setattr(official,'read_candidate',mock)
    async def run(year):
        return await official._read_hits([item],SCHOOL,'',re.compile('免试|推免'),{year},[],
            False,[],False,asyncio.get_running_loop().time()+5)
    assert not await run('2027') and not reads
    token=official.WORKFLOW_READ_ALL.set(True)
    try:
        rows=await run('2027')
        assert rows[0]['url']==item['url'] and rows[0]['read_text']==BODY
        assert not await run('2026')
    finally:
        official.WORKFLOW_READ_ALL.reset(token)
