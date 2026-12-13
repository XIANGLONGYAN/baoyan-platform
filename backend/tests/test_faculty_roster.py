"""Synthetic rows mirror the column and span structure, never live user data."""
import pytest

from baoyan.modules.information_search import faculty_roster as roster
from baoyan.web_sources import WebError


URL = 'https://pi.sample.edu.cn/news/roster.html'
SCHOOL = '示例大学'
UNIT = '化学工程与生物工程学院'
TITLE = '2027级示例大学工程专业学位硕士研究生“先进制造”卓越培养项目校内导师及信息一览表'
HEAD = '序号 团队 导师 个人主页 联系邮箱 招收专业类别 招收专业领域 导师所在专业学院 培养研究方向 拟研究课题名称 合作企业或实践基地'


def html(body, *, title=TITLE, header=HEAD, block='td'):
    cols = ''.join(f'<{block}>{name}</{block}>' for name in header.split())
    return (f'<title>{title}</title><table><tbody><tr><td colspan="11">{title}</td></tr>'
            f'<tr>{cols}</tr>{body}</tbody></table>').encode()


def row(name='陈小甲', unit=UNIT, field='催化反应', project='高分子制备'):
    return (f'<tr><td>1</td><td>AI催化团队</td><td>{name}</td><td>https://example.org/person</td>'
            f'<td>private@example.org</td><td>工程</td><td>材料</td><td>{unit}</td>'
            f'<td>{field}</td><td>{project}</td><td>合成机构</td></tr>')


def lookup(monkeypatch, raw, direction='', *, final=URL, mime='text/html'):
    def get(url, domains, check_redirect):
        assert url == URL and domains == ('pi.sample.edu.cn',)
        check_redirect(final)
        return final, mime, raw

    monkeypatch.setattr(roster, 'download', get)
    return roster.read_roster(URL, SCHOOL, UNIT, direction)


@pytest.mark.parametrize('direction', ['机器学习用于催化剂设计', 'AI+催化', '催化', 'AI＋催化'])
@pytest.mark.parametrize('block', ['th', 'td'])
def test_real_layout_only_carries_explicitly_merged_columns(monkeypatch, direction, block):
    def lecturer(name, unit):
        return (f'<td><a href="https://example.net">{name}</a></td><td>https://example.net</td>'
                f'<td>private@example.org</td><td>工程</td><td>材料</td><td>{unit}</td>')

    body = ('<tr><td rowspan="3">1</td><td rowspan="3">方向一</td>'
            + lecturer('陈小甲', UNIT)
            + '<td rowspan="3">催化反应</td><td rowspan="3">新材料</td><td rowspan="3">12345678910</td></tr>'
            + '<tr>' + lecturer('宋小乙', '其他学院') + '</tr>'
            + '<tr>' + lecturer('吴小丙', UNIT) + '</tr>'
            + row('冯小丁', field='机器学习用于催化剂设计') + row('赵小戊', field='高分子材料')
            + row('黎小己', field='机器学习'))
    result = lookup(monkeypatch, html(body, block=block), direction)
    assert result['url'] == URL and result['title'] == TITLE and not result['text_truncated']
    assert result['_discovery'] == {'kind': 'detail', 'links': []}
    lines = result['text'].splitlines()
    assert len(lines) == 3
    assert '冯小丁' in lines[0] if direction != '催化' else '冯小丁' in lines[2]
    for name in ('陈小甲', '吴小丙'):
        assert f'导师：{name}；导师所在专业学院：{UNIT}；培养研究方向：催化反应；拟研究课题名称：新材料' in lines
    assert not any(term in result['text'] for term in (
        '赵小戊', '宋小乙', '黎小己', '隐私', 'https', 'private', '@', '12345678910', '方向一', 'AI+'))


@pytest.mark.parametrize('bad', ['其他大学导师名单', '东示例大学导师名单', '示例大学导师介绍',
                                 '示例大学考生与导师名单', '示例大学导师名单139 0000 0000', '示例大学导师名单@'])
def test_reject_non_roster_or_unsafe_titles(monkeypatch, bad):
    assert not lookup(monkeypatch, html(row(), title=bad))


@pytest.mark.parametrize('header', [
    HEAD.replace('团队', '学生姓名'), HEAD.replace('团队', '学号'), HEAD.replace('导师 ', '姓名 '),
    HEAD.replace('团队', '导师姓名'), HEAD.replace('导师所在专业学院', '招生单位'),
    HEAD.replace('培养研究方向', '手机号').replace('拟研究课题名称', '联系地址'),
])
def test_reject_ambiguous_or_applicant_tables(monkeypatch, header):
    assert not lookup(monkeypatch, html(row(), header=header))


@pytest.mark.parametrize('field', [
    '电话139 0000 0000', '１３９－００００－００００', '联系：138-1234-5678', 'foo@univ.cn',
    '院系官网：www.example.org', 'https://pi.example.edu.cn', '学生姓名：李小甲',
    '<span hidden>生物工程</span>', '<script>生物工程</script>', '<table><tr><td>生物工程</td></tr></table>',
])
def test_contacts_private_details_and_nested_content_do_not_escape(monkeypatch, field):
    result = lookup(monkeypatch, html(row(field=field)))
    assert result['text'] == f'导师：陈小甲；导师所在专业学院：{UNIT}；拟研究课题名称：高分子制备'


@pytest.mark.parametrize('body', [
    row('待定'), row('陈小甲、吴小丙'), row(unit='其他' + UNIT), row(unit='化工学院'),
    row().replace('<td>1</td>', ''), row().replace('<td>1', '<td rowspan="400000000000">1'),
    row().replace('<td>1', '<td rowspan="2">1'),
    row().replace('<td>陈小甲</td><td>', '<td colspan="2">'),
    row().replace('<td>1', '<td rowspan="2">1') + row(), row().replace('<tr>', '<tr hidden>'),
])
def test_bad_cell_alignment_or_wrong_unit_is_not_evidence(monkeypatch, body):
    assert not lookup(monkeypatch, html(body))


def test_dedup_limit_and_no_guessing(monkeypatch):
    body = row() * 3 + ''.join(row('李小' + c) for c in '甲乙丙丁戊己庚辛壬癸')
    result = lookup(monkeypatch, html(body))
    assert result['text_truncated'] and len(set(result['text'].splitlines())) == 8
    assert not lookup(monkeypatch, html(body), '人工智能')
    assert not lookup(monkeypatch, html(body), 'AI+电化学')
    assert not lookup(monkeypatch, html(body), 'AI')
    assert not lookup(monkeypatch, html(row(field='training')), 'AI')


def test_pinned_origin_and_fail_closed(monkeypatch):
    assert not lookup(monkeypatch, html(row()), final='https://another.sample.edu.cn/teachers')
    assert not lookup(monkeypatch, html(row()), mime='application/pdf')
    assert not lookup(monkeypatch, b'\xf4\xff')

    def blocked(*_, **__):
        raise WebError('OFFICIAL_ACCESS_RESTRICTED')

    monkeypatch.setattr(roster, 'download', blocked)
    assert not roster.read_roster(URL, SCHOOL, UNIT)
    monkeypatch.setattr(roster, 'download', pytest.fail)
    assert not roster.read_roster('https://sample.edu.cn.example.org/test', SCHOOL, UNIT)
    assert not roster.read_roster(URL, SCHOOL, '')
