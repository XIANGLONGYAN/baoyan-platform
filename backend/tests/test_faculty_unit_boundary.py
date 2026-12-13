import re

import pytest

from baoyan.modules.information_search import official


@pytest.mark.asyncio
@pytest.mark.parametrize('title, site_name, unit, accepted', [
    ('李老师-示例大学材料学院', '示例大学', '', True),
    ('李老师-材料学院', '示例大学', '', True),
    ('李老师', '示例大学材料学院', '', True),
    ('李老师-示例大学新材料学院', '示例大学', '', False),
    ('李老师-示例大学能源与材料学院', '示例大学', '', False),
    ('李老师-示例大学先进材料学院', '示例大学材料学院', '', False),
    ('李老师', '示例大学新材料学院', '', False),
    ('李老师', '示例大学材料学院', '材料科学与工程学院', False),
    ('李老师', '示例大学材料学院', '新材料学院', False),
    ('李老师', '示例大学材料学院', '示例大学材料学院', True),
    ('李老师', '示例大学材料学院', '其他大学材料学院', False),
])
async def test_reject_another_faculty_even_if_topic_and_substring_match(
        title, site_name, unit, accepted, monkeypatch):
    url = 'https://faculty.example.edu.cn/profile/1'

    async def read(href):
        assert href == url
        text = ('所在单位：' + unit + '\n' if unit else '') + '主要研究方向：机器学习在能源材料研究中的应用。'
        return dict(title=title, url=url, site_name=site_name, text=text,
                    _discovery=dict(kind='document')), 'official_reader'

    monkeypatch.setattr(official, 'read_candidate', read)
    rows = await official._read_hits([dict(url=url, title='教师信息')], '示例大学', '材料学院',
                                     re.compile('研究方向'), set(), [], False, [], True, None)
    assert bool(rows) == accepted


@pytest.mark.parametrize('wrong', ['新材料学院', '先进材料学院', '化学与材料学院'])
def test_only_complete_unit_names_in_roster(wrong):
    rows = f'甲 {wrong} 机器学习辅助材料设计\n乙 材料学院 机器学习研究'
    assert official.directory_excerpt('导师名单', rows, '材料学院', '机器学习').startswith('乙')


def test_roster_requires_same_school_when_unit_names_coincide():
    rows = '甲 其他大学 材料学院 机器学习\n乙 示例大学材料学院 机器学习'
    assert official.directory_excerpt('导师名单', rows, '材料学院', '机器学习', '示例大学').startswith('乙')
