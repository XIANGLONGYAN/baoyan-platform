"""Keep the matched research project and the profile's own directions on an explicit follow-up."""
import pytest

from test_faculty_energy import INITIAL, NEXT, PERSON, PROFILE, PROJECT
from test_workflow_source_recovery import request, setup


DIRECTIONS = ('研究方向 1. 基于人工智能的燃料电池电极设计\n'
              '2. 利用深度学习优化储能材料合成\n'
              '3. 多尺度计算与模拟电池材料界面')
RECORD = ('长聘教轨副教授\n2024.05-至今 上海交通大学 长聘教轨副教授\n'
          + DIRECTIONS + '\n科研项目\n1. ' + PROJECT + '\n3. AI+电极材料应用研究，主持；')


def source(body=RECORD, url=PROFILE, name=PERSON):
    return dict(platform='official', title=name, url=url, read_status='readable', read_text=body,
                retrieval_method='official_reader', text_truncated=True)


@pytest.mark.parametrize('question', ['给我详细的研究方向。', '具体研究领域有哪些？'])
@pytest.mark.asyncio
async def test_scoped_project_stays_with_its_own_directions(tmp_path, question):
    rows = [source()]
    runtime, _ = setup(tmp_path, rows=rows)
    first = await runtime.start('student', request(INITIAL))
    narrow = await runtime.start('student', request(NEXT, first))
    assert [c.summary for c in narrow.cards] == ['1. ' + PROJECT]
    # Neither a namesake at a new URL nor a different name reusing the old URL is the same CV.
    alternate = RECORD.replace('多尺度计算', '其他人的研究')
    rows[:0] = [source(alternate, url=PROFILE.replace('20.html', '31.html')),
                source(alternate, name='李甲')]
    detailed = await runtime.start('student', request(question, narrow))
    assert [(c.title, c.url) for c in detailed.cards] == [(PERSON, PROFILE)]
    assert detailed.cards[0].summary == DIRECTIONS + '\n科研项目\n1. ' + PROJECT
    assert detailed.cards[0].summary in detailed.cards[0].read_text


@pytest.mark.parametrize('bad', [
    '4. 缺少第二、三条', '2. 李甲教授主要研究二维材料', '2. 人工智能课程',
    '2. 联系邮箱 private@example.org', '2. AI材料模拟\n研究方向 1. 新能源材料',
    '2. 外国语学院的文字研究', '2. 赵某研究员主持多学科合作', '2. 团队成员的其他研究方向', '2. 张丙老师带队开展的新能源研究',
])
@pytest.mark.asyncio
async def test_ambiguous_sections_preserve_only_original_verified_project(tmp_path, bad):
    rows = [source(RECORD.replace('2. 利用深度学习优化储能材料合成', bad))]
    runtime, _ = setup(tmp_path, rows=rows)
    first = await runtime.start('student', request(INITIAL))
    narrow = await runtime.start('student', request(NEXT, first))
    detail = await runtime.start('student', request('给我详细的研究方向。', narrow))
    assert [c.summary for c in detail.cards] == ['1. ' + PROJECT]


def test_only_the_verified_appointment_and_adjacent_project():
    from baoyan.modules.information_search.faculty_energy import project_details
    primary = '1. ' + PROJECT
    variants = [
        source(url=PROFILE.replace('www.senergy.', 'me.')),
        source(RECORD.replace('至今', '2024.10')),
        source(RECORD.replace('科研项目\n', '科研项目\n其他研究例子\n')),
        source(RECORD.replace('长聘教轨副教授\n', '\n')),
    ]
    assert all(not project_details(row, primary) for row in variants)
