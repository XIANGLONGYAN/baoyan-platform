"""An AI4S follow-up can only use a directly stated scientific application."""
import asyncio

import pytest

from baoyan.modules.information_search import faculty_intersection as focus, official, official_direct as direct
from test_faculty_intersection import campus, HOST, LINE, PROFILE, ROLE, UNIT
from test_workflow_source_recovery import setup, request

QUESTION = '浙江大学 ' + UNIT + '导师推荐'
FOLLOWUP = '想看AI for Science相关老师'


@pytest.mark.asyncio
async def test_ai4s_followup_adds_one_directly_supported_entry(campus, tmp_path):
    previous = dict(platform='official', title='校内导师及信息一览表',
                    url='https://pi.zju.edu.cn/test/page.psp', read_status='readable',
                    read_text='导师所在专业学院：化学工程与生物工程学院；培养研究方向：电子化学品制造',
                    retrieval_method='official_reader')
    runtime, _ = setup(tmp_path, rows=[previous])
    first = await runtime.start('student', request(QUESTION))
    assert first.state == 'completed' and len(first.cards) == 1
    runtime.fallback_search = official.search_official_fallback
    result = await runtime.start('student', request(FOLLOWUP, first))
    assert result.state == 'completed' and len(result.cards) == 1
    card = result.cards[0]
    assert card.url == HOST+PROFILE and card.title == '张晓明'
    assert LINE in card.summary and card.summary in card.read_text
    assert '常规化工' not in card.read_text and '电子化学品' not in card.read_text
    assert result.platform_status == {'official': 'partial'} and not result.answer_blocks


@pytest.mark.parametrize('topic', [
    '导师推荐 想看AI for Science相关老师', 'AI4S相关导师推荐', '希望是AI for Science相关方向的老师',
    '导师推荐 希望是AI for Science相关方向'])
def test_only_general_direction(topic):
    assert focus.ai_request('浙江大学化工学院' + topic, 'AI for Science')


@pytest.mark.parametrize('topic', [
    '2027年导师推荐 ' + FOLLOWUP, '导师推荐 ' + FOLLOWUP + '，明年招生吗？',
    '新材料方向导师推荐 ' + FOLLOWUP, '王甲老师 ' + FOLLOWUP, '只推荐AI4S相关的年轻老师',
    '导师推荐 ' + FOLLOWUP + '，还有电化学', '导师推荐 改成中南大学的AI4S相关老师',
    '导师推荐 ' + FOLLOWUP + '，必须有博士后经历', '导师推荐 AI4S相关老师评价'])
def test_do_not_erase_a_second_requirement(topic):
    assert not focus.ai_request('浙江大学化工学院' + topic, 'AI4S')
    assert not focus.ai_request(QUESTION + ' ' + FOLLOWUP, '深度学习')
    assert not focus.ai_request('浙江大学材料学院导师推荐 ' + FOLLOWUP, 'AI4S')


@pytest.mark.parametrize(('old', 'replacement'), [
    (LINE, 'AI自动化合成：开发新型自动化合成平台'),
    (LINE, '机器学习辅助药物筛选；催化剂设计'),
    (LINE, '机器学习讲座：发展机器学习辅助催化剂设计'),
    (LINE, '招生要求：机器学习辅助催化剂设计'),
    (LINE, '课程介绍：机器学习辅助催化剂设计'),
    (LINE, '未开展机器学习辅助催化剂结构设计'),
    (ROLE, ROLE.replace(UNIT, '材料学院')),
    (ROLE, ROLE.replace('担任', '曾任')),
    (ROLE, ROLE.replace('担任', '访问期间担任')),
    (ROLE, ROLE.replace('担任', '担任特聘')),
    ('<h1>张晓明', '<h1>张晓华'), ('<span>1.', '<span hidden>1.')])
def test_profile_gate_rejects_unrelated_context(campus, old, replacement):
    docs, seen, _ = campus
    docs[HOST + PROFILE] = docs[HOST + PROFILE].replace(old, replacement)

    async def load(fn, *args):
        return fn(*args)

    assert not asyncio.run(focus.matching_profiles(load, direct._html, direct._visible, set()))
    assert HOST + PROFILE in seen
