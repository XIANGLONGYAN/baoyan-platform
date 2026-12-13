"""Exact method and materials research must occur in the same current CSU profile statement."""
import asyncio

import pytest

from baoyan.modules.information_search import faculty_csu as csu, official, official_direct as direct
from test_faculty_csu import BODY, URL, roster
from test_workflow_source_recovery import setup, request

ML = '主要研究：基于机器学习/深度学习的复合材料设计与开发。'
PROJECT = '[3] 重点项目：机器学习驱动的低温电极材料性能预测，主持'
QUERY = '中南大学材料学院机器学习材料方向导师推荐'


@pytest.mark.asyncio
@pytest.mark.parametrize(('suffix', 'statement'), [
    ('机器学习材料方向导师推荐', PROJECT), ('机器学习材料方向导师推荐', ML),
    ('深度学习相关导师推荐', ML), ('机器学习方向导师推荐', ML),
    ('机器学习+材料方向导师推荐', PROJECT), ('机器学习用于材料方向导师推荐', ML),
    ('深度学习+材料相关导师推荐', ML)])
async def test_current_profile_under_outage(tmp_path, monkeypatch, suffix, statement):
    reads = roster(monkeypatch, body=BODY + statement)
    runtime, _ = setup(tmp_path)
    runtime.fallback_search = official.search_official_fallback
    result = await runtime.start('student', request('中南大学材料科学与工程学院' + suffix))
    assert reads == [csu._ROSTER, URL] and len(result.cards) == 1
    assert result.cards[0].summary == statement and result.cards[0].title == '王甲'
    assert result.cards[0].url == URL and 'private' not in result.model_dump_json()


@pytest.mark.asyncio
@pytest.mark.parametrize('statement', [
    '主要研究：机器学习与复合材料研发是不同的研究方向。',
    '主要研究：机器学习、材料设计、图像识别等。',
    '主要研究：基于机器学习的图像识别，材料设计与应用。',
    '主要研究：机器学习用于图像识别和材料设计。',
    '主要研究：机器学习用于申请材料设计。',
    '主要研究：机器学习用于汇报材料设计。',
    '主要研究：图像及金属材料设计，尚未开展机器学习辅助材料研发。',
    '主要研究：机器学习用于材料设计仅是博士招生要求。',
    '主要研究：机器学习用于材料设计已经停止。',
    '主要研究：机器学习用于材料设计不在本组研究范围。',
    '主要研究：机器学习用于材料设计是其他学院的项目。',
    '主要研究：机器学习用于材料设计为合作教师的工作。',
    '主要研究：机器学习用于材料设计课程建设。',
    '主要从事机器学习研究。\n主要研究：功能材料设计。',
    '主要从事机器学习与数据研究。\n实验室其他方向包括材料制备。',
    '主要研究：基于人工智能的高性能金属材料制备。',
    '主要研究：基于深度学习的复合材料设计和研究。',
    '申请条件：\n' + ML, '讲授课程\n' + ML, '张乙教授：\n' + ML,
    '主要研究：机器学习用于材料设计由王乙主持。',
    '陈甲：\n' + ML, '合作团队\n' + ML, '团队成员\n' + ML, '学生培养\n' + ML,
    PROJECT.replace('主持', '参与'), PROJECT.replace('主持', '李乙主持'),
    PROJECT.replace('重点项目', '在化工学院的项目'),
    PROJECT.replace('重点项目', '2021年项目'),
])
async def test_unrelated_statements_do_not_pass(monkeypatch, statement):
    roster(monkeypatch, body=BODY + statement)
    result = await direct.directory_pages(csu.SCHOOL, csu.UNIT, QUERY, set(), True, '机器学习',
                                          asyncio.get_running_loop().time() + 5)
    assert not result[0]


@pytest.mark.asyncio
@pytest.mark.parametrize(('query', 'direction'), [
    (QUERY, '深度学习'), (QUERY, '机器学习催化'), (QUERY + ' 排名', '机器学习'),
    (QUERY + ' 改为其他学院', '机器学习'), (QUERY + ' 就业前景', '机器学习'),
    (QUERY + ' 考研招生条件', '机器学习'), (QUERY + ' 王甲老师怎么样', '机器学习'),
    (QUERY.replace('方向', '方向2027级'), '机器学习'),
    (QUERY.replace('机器学习', '2027年机器学习'), '机器学习'),
    (QUERY.replace('机器学习', '王甲老师机器学习'), '机器学习'),
    (QUERY.replace('机器学习', '排除机器学习'), '机器学习'),
    (QUERY.replace('材料学院', '粉末冶金研究院'), '机器学习'),
])
async def test_unsupported_or_changed_scope_never_reads_roster(monkeypatch, query, direction):
    reads = roster(monkeypatch, body=BODY + ML)
    school, unit, _, _ = official.query_scope(query)
    pages, _ = await direct.directory_pages(school, unit, query, set(official.YEAR.findall(query)), True,
                                            direction, asyncio.get_running_loop().time() + 5)
    assert not pages and not reads
