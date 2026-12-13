"""Only live, signed interview rules can replace an older application notice."""
import pytest

from baoyan.modules.information_search import admission_zju_cs as cs, admission_zju_mse as mse
from baoyan.modules.information_search import official, official_direct, workflow_source_recovery
from test_admission_zju_cs import site as application_site
from test_admission_zju_mse import IMPRINT
from test_workflow_source_recovery import request, setup


def pages(monkeypatch, unit, fault=''):
    computer = unit == cs.UNIT
    directory = cs.DIRECTORY if computer else mse.SECTION
    issuer = '浙江大学' + unit
    heading = '招生信息' if computer else '免试推荐研究生'
    short = unit if computer else '材料学院'
    title = '2030年' + short + '招收推免生综合考核实施细则'
    meta = f'<meta name="keywords" content="{issuer}">' if computer else ''
    signature = '' if computer else IMPRINT
    path = '/csen/2029/0913/c27006a1313/page.htm' if computer else '/2029/0913/c51673a999/pagem.htm'
    if fault == 'column':
        path = path.replace('c27006', 'c88888').replace('c51673', 'c88888')
    if fault == 'cross':
        path = 'https://example.edu.cn' + path
    anchor = f'<a href="{path}">{title}</a>'
    if fault == 'hidden':
        anchor = '<div style="display:none">' + anchor + '</div>'
    if fault == 'multiple':
        anchor += anchor.replace('0913/', '0914/')
    listing = (meta + f'<title>{heading}</title><body><h1>{heading}</h1><ul><li>'
               + f'{anchor}2029-09-13</li></ul>' + signature + '</body>')
    day = '13' if fault != 'date' else '15'
    staff = unit if fault != 'unit' else '医学院'
    content = ('<p>推免申请人请在报考系统及时确认，仔细阅读以下流程，准备综合考核。</p>'
               '<p>五、综合考核</p><p>（一）材料审核</p><p>学院首先核验申请人在系统中提交的纸质材料。</p>'
               '<p>（二）面试</p><p>面试形式为现场面试。面试内容包括专业问答、陈述和英语测试。</p>'
               '<p>申请直博、硕士的每位申请人须准备项目介绍，单场面试不少于二十分钟。</p>'
               '<p>（三）思想政治素质和品德考核</p><p>学院统一进行相关考核。</p>'
               f'<p>{staff}</p><p>2029年9月{day}日</p>')
    if fault == 'private':
        content = content.replace('专业问答', '联系电话010-12345678')
    if fault == 'missing':
        content = content.replace('（三）思想政治素质和品德考核', '其他')
    if fault == 'late':
        content = content.replace('英语测试', '英语测试，本办法已经作废')
    article_title = title.replace('2030', '2029') if fault == 'year' else title
    article = (meta + f'<title>{article_title}</title><body><div class="wp_articlecontent"><h1>'
               + article_title + '</h1>' + content + '</div>' + signature + '</body>')
    if fault == 'imprint':
        article = article.replace(issuer, '另一大学' + unit)
    url = official_direct.urljoin(directory, path)
    read = []

    def download(address, *args, **kwargs):
        read.append(address)
        assert address in (directory, url) and address.startswith(directory.split('/')[0] + '//' + directory.split('/')[2] + '/')
        return address, 'text/html;charset=utf-8', (listing if address == directory else article).encode()

    monkeypatch.setattr(official_direct, 'download', download)
    return read, url


@pytest.mark.asyncio
@pytest.mark.parametrize('unit', [cs.UNIT, mse.UNIT[1]])
@pytest.mark.parametrize('fault', ['', 'unit', 'date', 'year', 'column', 'imprint', 'cross',
                                   'hidden', 'private', 'multiple', 'late', 'missing'])
async def test_interview_rules_only_from_current_column(tmp_path, monkeypatch, unit, fault):
    read, url = pages(monkeypatch, unit, fault)
    runtime, _ = setup(tmp_path)
    runtime.fallback_search = official.search_official_fallback
    result = await runtime.start('student', request('浙江大学' + unit + '2030年推免综合考核流程'))
    if fault:
        assert not result.cards
        if fault in ('hidden', 'column', 'cross', 'multiple'):
            assert url not in read
    else:
        card, = result.cards
        assert len(read) == 2 and card.url == url and card.summary in card.read_text
        assert '专业问答' in card.summary and '直博、硕士' in card.summary and '不少于二十分钟' in card.summary


@pytest.mark.asyncio
async def test_followup_reads_new_rules_instead_of_repeating_registration(tmp_path, monkeypatch):
    application_site(monkeypatch, 'normal')
    runtime, _ = setup(tmp_path)
    runtime.fallback_search = official.search_official_fallback
    first = await runtime.start('student', request('浙江大学计算机学院2030年推免报名时间'))
    assert len(first.cards) == 1
    _, url = pages(monkeypatch, cs.UNIT)
    second = await runtime.start('student', request('考核流程是什么？', first))
    assert len(second.cards) == 1 and second.cards[0].url == url != first.cards[0].url
    assert '专业问答' in second.cards[0].summary


@pytest.mark.parametrize('first,question', [
    ('外校推免报名时间', '考核流程是什么？'),
    ('推免面试内容', '报名材料有哪些？'),
])
def test_switch_action_preserves_explicit_application_scope(first, question):
    prefix = '浙江大学材料学院2029年'
    result = workflow_source_recovery._admission_followup(prefix + first, question)
    assert result == '浙江大学 材料学院 2029年' + ('外校' if first.startswith('外校') else '') + '推免 ' + question
    for original in ('本院直博推免报名通知', '硕士推免报名通知', '推免软件专项面试内容', '博士招生', '夏令营报名时间'):
        assert not workflow_source_recovery._admission_followup(prefix + original, question)
    for next_question in ('今年呢', '换成软件学院', '不要推免材料', '考核内容和录取名单'):
        assert not workflow_source_recovery._admission_followup(prefix + first, next_question)
