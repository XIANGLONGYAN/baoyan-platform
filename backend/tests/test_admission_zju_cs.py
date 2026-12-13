"""An HTTP-only public college listing is never a redirect or document reader."""
import pytest

from baoyan.modules.information_search import admission_zju_cs as cs, official, official_direct as direct
from baoyan.web_sources import WebError


def site(monkeypatch, case):
    def html(title, text, issuer=cs.ISSUER):
        return (f'<meta name="keywords" content="{issuer}"><title>{title}</title>' + text).encode()

    path = '/csen/2029/0810/c27006a1122334/page.htm'
    title = cs.ISSUER + '关于接收2030级推荐免试研究生工作安排的通知'
    body = ('<p>2029年8月12日开始，符合报名条件的申请人请通过研究生招生服务系统提交推免申请。</p>'
            '<p>以下材料电子版请依次整合为一份文件上传于报名系统中，包含成绩单、身份证及个人简历。</p>'
            '<p>参加过夏令营亦须提交申请。本次推免申请将于9月1日截止，请核实提交内容。</p>')
    if case == 'year':
        title = title.replace('2030', '2029')
    if case == 'other':
        title = title.replace(cs.ISSUER, '浙江大学人工智能学院')
    if case == 'different_domain':
        path = 'http://other.zju.edu.cn' + path
    if case == 'column':
        path = path.replace('27006', '27009')
    if case == 'file':
        path = path.replace('page.htm', 'rules.pdf')
    if case == 'roster':
        title += '拟录取名单'
    section = html('招生信息', f'<h1>招生信息</h1><li><a href="{path}">{title}</a>2029-08-10</li>',
                   issuer='浙江工业大学计算机科学与技术学院' if case == 'lookalike' else cs.ISSUER)
    article_title = title if case != 'changed' else title.replace('2030', '2031')
    unit = cs.ISSUER if case != 'wrong_signature' else '浙江大学软件学院'
    if case == 'requires_login':
        body = '<p>请先登录查看申请材料</p>'
    if case == 'attachment_only':
        body = '<a href="/private/rules.pdf">请查阅申请材料附件</a>'
    article = html(article_title, '<div class="wp_articlecontent"><h1>' + article_title + '</h1>' + body
                   + f'<a href="/private/extra.docx">空白表格</a><p>{unit}</p><p>2029-8-10</p></div>')
    calls = []

    def fetch(url, domains, *, max_bytes, check_redirect):
        calls.append(url)
        assert domains == ('www.cs.zju.edu.cn',)
        if url == cs.DIRECTORY:
            return url, 'text/html', section
        assert url == 'http://www.cs.zju.edu.cn' + path
        if case == 'redirect':
            check_redirect('http://other.zju.edu.cn/restricted.htm')
        if case == 'denied':
            raise WebError('OFFICIAL_ACCESS_RESTRICTED')
        return url, 'text/html', article

    def forbid(*args, **kwargs):
        raise AssertionError('No model or paid discovery')

    monkeypatch.setattr(direct, 'download', fetch)
    monkeypatch.setattr(official.NativeSettings, 'from_env', forbid)
    return calls


@pytest.mark.asyncio
@pytest.mark.parametrize('case', ['normal', 'long_name', 'year', 'other', 'different_domain', 'column', 'file',
                                  'roster', 'lookalike', 'changed', 'wrong_signature', 'requires_login',
                                  'attachment_only', 'redirect', 'denied'])
async def test_exact_application_only(monkeypatch, case):
    calls = site(monkeypatch, case)
    token = official.WORKFLOW_DIRECT_ONLY.set(True)
    full = official.WORKFLOW_READ_ALL.set(True)
    try:
        query = (cs.ISSUER if case == 'long_name' else '浙江大学计算机学院') + '2030年推免报名通知'
        call = official.search_official_fallback('synthetic', query, original_query=True)
        if case in ('normal', 'long_name'):
            found = await call
            assert len(found) == 1 and found[0]['url'] == calls[1]
            assert '电子版' in found[0]['read_text']
        else:
            with pytest.raises(WebError):
                await call
        assert len(calls) == (1 if case in ('year', 'other', 'different_domain', 'column', 'file',
                                            'roster', 'lookalike') else 2)
    finally:
        official.WORKFLOW_READ_ALL.reset(full)
        official.WORKFLOW_DIRECT_ONLY.reset(token)


@pytest.mark.parametrize('case', ['normal', 'wrong_year', 'track', 'different_unit', 'generic', 'has_phone',
                                  'no_sequence', 'deadline', 'missing_confirmation', 'private', 'changed'])
def test_literal_group_preserves_conditions_without_contact_or_links(case):
    query = '浙江大学计算机学院2030年推免报名通知'
    title = cs.ISSUER + '关于接收2030级推荐免试研究生工作安排的通知'
    body = """四、申请及复试办法
（一）申请办法：
1. 2029年8月12日8:00开始，截止时间9月10日24：00，请符合报名条件的申请人到我校研究生招生服务系统（https://school.invalid/apply）填写有关信息并提交申请。
申请直博的同学，请在系统备注栏里填写报考的意向导师。
2. 申请人已报名参加我院夏令营活动的，无论是否入营都要提交申请。
3. 学院将在报名截止后统一审核并安排复试程序，请保持手机号和邮箱畅通。
4. 2029年9月下旬，请登录教育部推免服务系统（网址：https://school.invalid/confirm）填写报考志愿并完成确认。
（二）复试办法：另行通知。
五、材料递交
以下材料电子版请按顺序整理成一个文件上传于报名系统中。
1. 有效身份证扫描件
2. 本科阶段成绩单，加盖公章。
3. 申请本科直博的同学还须提供两封签名推荐信。（请见本通知附件下载）。“推荐信”务必请专家签名之后上传链接：
https://school.invalid/letter
如专家另有需要，可请专家直接将签名扫描版发到test@example.invalid。（邮件请命名为“考生姓名-推荐专家姓名”，截止日期与报名一致）。
【提醒】请妥善保管推荐信原件。
4. 个人简历。
六、注意事项"""
    if case == 'wrong_year':
        query = query.replace('2030', '2031')
    elif case == 'track':
        query += '仅限软件工程专业'
    elif case == 'different_unit':
        query = query.replace('计算机学院', '人工智能学院')
    elif case == 'generic':
        title = '浙江大学其他招生通知'
    elif case == 'has_phone':
        body = body.replace('个人简历', '电话010-12345678')
    elif case == 'no_sequence':
        body = body.replace('4. 个人', '5. 个人')
    elif case == 'deadline':
        body = body.replace('24：00', '24：15')
    elif case == 'missing_confirmation':
        body = body.replace('4. 2029', '5. 2029')
    elif case == 'private':
        body = body.replace('个人简历', '报名号：20297777')
    elif case == 'changed':
        body += '\n报名时间已变更。'
    source = dict(url='http://www.cs.zju.edu.cn/csen/2029/0810/c27006a1234/page.htm', title=title, read_text=body)
    excerpt = cs.excerpt(source, '报名时间和申请材料清单', query)
    if case == 'normal':
        assert all(fragment in body for fragment in excerpt.split('\n…\n'))
        assert all(x in excerpt for x in ('截止时间', '推免服务系统', '成绩单', '申请本科直博', '截止日期', '原件', '简历'))
        assert not any(x in excerpt for x in ('附件', '@', 'http', '手机号'))
    elif case == 'generic':
        assert excerpt is None
    else:
        assert not excerpt
