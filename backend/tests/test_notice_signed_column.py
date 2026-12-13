"""Calendar layout and issuer checks for same-column admissions notices."""
import pytest
from baoyan.modules.official_notices import discovery, service

SECTION = 'https://mse.example.edu.cn/index/tzgg.htm'
ARTICLE = 'https://mse.example.edu.cn/info/1020/2200.htm'
UNIT = '材料科学与工程学院'
SCHOOL = '示例大学'
TITLE = '材料学院关于2030年研究生招生专业调整的公告'


@pytest.mark.parametrize('case', [
    'valid', 'bad-date', 'multiple-dates', 'multiple-links', 'other-column', 'single-row', 'detail',
])
def test_split_year_badge_requires_its_own_date_and_distinct_articles(case):
    def row(path, extra=''):
        stamp = '<div class="notice-date"><span>2029</span><strong>09-04</strong></div>'
        return f'<article>{stamp}<a href="{path}">{TITLE}</a>{extra}</article>'
    extra = {'multiple-dates': '<div class="next-date">09-02</div>',
             'multiple-links': '<a href="/other">返回首页</a>'}.get(case, '')
    other = '/info/1030/2300.htm' if case == 'other-column' else '/info/1020/2300.htm'
    second = '' if case == 'single-row' else row(other, extra)
    if case == 'bad-date':
        second = second.replace('09-04', '02-30')
    html = '<title>通知公告-材料学院</title>' + row(ARTICLE) + second
    page = discovery.inspect_html(ARTICLE if case == 'detail' else SECTION, html)
    assert (page['kind'] == 'section') == (case == 'valid')


@pytest.mark.parametrize('case', [
    'valid', 'no-heading', 'wrong-unit', 'wrong-school', 'not-listed', 'different-url',
    'partial-title', 'other-college', 'forwarded', 'no-date', 'no-signature', 'truncated', 'other-host',
])
def test_verified_column_requires_matching_abbreviation_and_exact_signed_article(case):
    target = dict(school=SCHOOL, department=UNIT)
    title = {'other-college': TITLE.replace('材料学院', '电气学院'),
             'forwarded': TITLE.replace('关于', '关于转发另一大学'),
             'no-heading': '2030年招生公告'}.get(case, TITLE)
    link = dict(url=ARTICLE, role='detail', label=title, from_url=SECTION)
    meta = dict(identity_text=SCHOOL + UNIT, links=[dict(link)])
    state = dict(sections={SECTION: {}}, sources={SECTION: dict(url=SECTION, _discovery=meta)})
    text = title + '\n调整招生专业。\n' + UNIT + '\n2029年6月'
    source = dict(title=title, text=text, url=ARTICLE)
    if case == 'no-date':
        source['text'] = text.split('2029年')[0]
    if case == 'no-signature':
        source['text'] = text.replace(UNIT, '更多信息请参考' + UNIT)
    if case == 'truncated':
        source['text_truncated'] = True
    if case == 'wrong-unit':
        source['text'] = text.replace(UNIT, '电子科学与工程学院')
    if case == 'wrong-school':
        meta['identity_text'] = '另一大学' + UNIT
    if case == 'partial-title':
        meta['links'][0]['label'] = TITLE[:-2] + '…'
    if case == 'not-listed':
        meta['links'].clear()
    if case == 'different-url':
        source['url'] = ARTICLE.replace('2200', '2222')
    if case == 'other-host':
        source['url'] = ARTICLE.replace('mse.', 'other.')
    assert bool(service.verified_listing(target, state, link, source)) == (case == 'valid')
