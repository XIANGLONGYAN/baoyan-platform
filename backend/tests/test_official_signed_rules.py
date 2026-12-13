"""An abbreviated unit must match both the issuing site and the signed attachment."""
import asyncio

import pytest

from baoyan.modules.information_search import official_direct as direct

SCHOOL = '中南大学'
UNIT = '材料科学与工程学院'
HOST = 'https://mse.csu.edu.cn'
ARTICLE = HOST + '/info/1234/999999.htm'
PATH = '/__local/1/23/abc/rules.pdf'
TITLE = '材料学院2030年推荐优秀应届本科毕业生免试攻读研究生考核录取工作通知'
APPLICATION = '应于2029年9月12日前通过中南大学推免生服务系统进行网上报名。'
BODY = '申请人应先向学院提交材料，通过资格初审后参加集中考核。' * 8


@pytest.mark.asyncio
@pytest.mark.parametrize('case', [
    'valid', 'wrong_college', 'wrong_year', 'wrong_school', 'student_data', 'missing_deadline',
    'redirect', 'external', 'duplicate', 'footer', 'truncated', 'wrong_site', 'outdated',
])
async def test_signed_inline_submission_rules(monkeypatch, case):
    section = direct._ADMISSIONS_EXTRA[SCHOOL, UNIT]
    index = direct._ADMISSIONS[SCHOOL, UNIT]
    attempts = []
    original = direct.direct_read
    pdf = HOST + PATH
    link = 'https://wrong.edu.cn/test.pdf' if case == 'external' else PATH
    embed = f"<script>showVsbpdfIframe('{link}',600,800)</script>" * (2 if case == 'duplicate' else 1)

    def fetch(url, domains, *, check_redirect, **kwargs):
        attempts.append(url)
        assert domains == ('mse.csu.edu.cn',)
        if url == index:
            return url, 'text/html', '<title>研究生招生</title><p>考试大纲</p>'.encode()
        if url == section:
            return url, 'text/html', (f'<title>通知公告</title><a href="/info/1234/900001.htm">'
                                      f'材料学院2030年推免生预推荐工作实施细则</a>'
                                      f'<a href="{ARTICLE}">{TITLE}</a>').encode()
        if url == ARTICLE:
            site = '浙江大学' if case == 'wrong_site' else SCHOOL
            inside, outside = ('', embed) if case == 'footer' else (embed, '')
            return url, 'text/html', (f'<title>{TITLE}-{UNIT}门户网站</title><header>{site}{UNIT}</header>'
                                      f'<article>发布时间：2029-09-01{TITLE}详细考核安排和报名要求见附件。'
                                      f'{inside}</article>{outside}').encode()
        assert url == pdf
        if case == 'redirect':
            check_redirect(HOST + '/other.pdf')
        return url, 'application/pdf', b'%PDF-1.7\n%%EOF'

    def read(url, domains, **kwargs):
        if url != pdf:
            return original(url, domains, **kwargs)
        title = TITLE.replace('2030', '2025') if case == 'wrong_year' else TITLE
        issuer = {'wrong_college': SCHOOL + '计算机学院', 'wrong_school': '浙江大学' + UNIT}.get(case, SCHOOL + UNIT)
        text = {'student_data': '考生编号：123456780', 'outdated': '已作废'}.get(case, '')
        application = '' if case == 'missing_deadline' else APPLICATION
        body = title + '\n' + application + text + BODY + issuer + '\n2029年9月1日'
        return dict(url=url, title=title, text=body, text_truncated=case == 'truncated')

    monkeypatch.setattr(direct, 'download', fetch)
    monkeypatch.setattr(direct, 'direct_read', read)
    pages, unit = await direct.directory_pages(SCHOOL, UNIT, '推免报名', {'2030'}, False, '',
                                               asyncio.get_running_loop().time() + 12)
    assert unit == UNIT
    assert set(attempts[:2]) == {section, index}
    assert attempts[2:] == [ARTICLE] + ([] if case in {'external', 'duplicate', 'footer', 'wrong_site'} else [pdf])
    if case == 'valid':
        assert len(pages) == 1 and pages[0]['url'] == ARTICLE and APPLICATION in pages[0]['text']
        assert pages[0]['_verified_department_alias'] == (SCHOOL, UNIT, '材料学院')
        assert pages[0]['verified_section'] == section
    else:
        assert not pages
