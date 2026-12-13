"""An inline rules PDF can supply a body, never a matching URL alone."""
import pytest

from baoyan.modules.information_search import official as search, official_direct as direct
from baoyan.web_sources import WebError

HOST = 'https://chem.nju.edu.cn'
INDEX = direct._ADMISSIONS['南京大学', '化学学院']
ARTICLE = HOST + '/ab/cd/c202a678/page.htm'
PATH = '/_upload/article/files/ab/1234.pdf'
TITLE = '南京大学化学学院2027年研究生招生选拔实施细则'
BODY = '研究生招生申请人应先向学院提交申请材料，通过资格初审后参加集中考核。' * 8


@pytest.mark.asyncio
@pytest.mark.parametrize('case', [
    'valid', 'wrong_program', 'wrong_year', 'truncated', 'student_data', 'login', 'html',
    'redirect', 'external', 'duplicate', 'invalid_pdf', 'hidden', 'full_body',
])
async def test_public_direct_reads_exact_inline_rules_and_keeps_article_link(monkeypatch, case):
    attempts = []
    original = direct.direct_read
    pdf = HOST + PATH
    source = 'https://wrong.edu.cn/file.pdf' if case == 'external' else PATH
    embedded = f'<span pdfsrc="{source}"></span>' * (2 if case == 'duplicate' else 1)
    if case == 'hidden':
        embedded = '<div style="display: none">' + embedded + '</div>'
    extra = BODY if case == 'full_body' else ''

    def fetch(url, domains, *, check_redirect, **kwargs):
        attempts.append(url)
        assert domains == ('chem.nju.edu.cn',)
        if url == INDEX:
            return url, 'text/html', (f'<title>招生</title><a href="/ab/cd/c202a672/page.htm">'
                                      f'{TITLE.replace("化学学院","化工学院")}</a>'
                                      f'<a href="{ARTICLE}">{TITLE}</a>').encode()
        if url == ARTICLE:
            return url, 'text/html', (f'<title>{TITLE}</title><article>发布时间：2026-11-30'
                                      f'{embedded}{extra}</article>').encode()
        assert url == pdf
        if case == 'redirect':
            check_redirect(HOST + '/other.pdf')
        raw = b'%PDF-1.7\n%%EOF' if case != 'invalid_pdf' else b'login'
        return url, 'application/pdf' if case != 'html' else 'text/html', raw

    def read(url, domains, **kwargs):
        if url != pdf:
            return original(url, domains, **kwargs)
        title = TITLE
        if case == 'wrong_program':
            title = TITLE.replace('化学学院', '化工学院')
        elif case == 'wrong_year':
            title = TITLE.replace('2027', '2025')
        text = {'login':'请完成安全验证', 'student_data':'考生编号：123456780'}.get(case, '')
        return dict(url=url, title=title, text=title + '\n' + text + BODY, text_truncated=case == 'truncated')

    def forbidden(*args, **kwargs):
        raise AssertionError('paid discovery disabled')

    monkeypatch.setattr(direct, 'download', fetch)
    monkeypatch.setattr(direct, 'direct_read', read)
    monkeypatch.setattr(search.NativeSettings, 'from_env', forbidden)
    token = search.WORKFLOW_DIRECT_ONLY.set(True)
    full = search.WORKFLOW_READ_ALL.set(True)
    try:
        call = search.search_official('isolated', '南京大学化学学院2027研究生招生')
        if case in {'valid', 'full_body'}:
            rows = await call
            assert len(rows) == 1 and rows[0]['url'] == ARTICLE and BODY in rows[0]['read_text']
        else:
            with pytest.raises(WebError):
                await call
        targets = [INDEX, ARTICLE] + ([] if case in {'duplicate', 'external', 'hidden', 'full_body'} else [pdf])
        assert attempts == targets
    finally:
        search.WORKFLOW_READ_ALL.reset(full)
        search.WORKFLOW_DIRECT_ONLY.reset(token)
