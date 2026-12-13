import pytest

from baoyan.modules.information_search import mentor_answer as m

BIO = ('林海秋', '林海秋，材料学院教授、博士生导师，入选国家青年人才计划；'
       '曾在德国甲大学进行博士后研究，主持国家自然科学基金青年项目，欢迎青年老师加入课题组。')


@pytest.mark.parametrize('conclusion', [
    '属于较年轻的PI人选', '属于偏年轻的课题负责人', '是年轻 PI', '现任课题组负责人', '担任团队负责人',
    '主持课题组', '独立带组', '领导研究团队', '是一位青年PI', '组建自己的实验室',
])
def test_projects_and_awards_do_not_prove_age_or_group_leadership(conclusion):
    base = '林海秋是示例大学材料学院教授、博士生导师，入选国家青年人才计划'
    tail = '曾在德国甲大学做博士后，主持青年项目。'
    assert m.ground_roles(base + '，' + conclusion + '。' + tail, [BIO]) == base + '。' + tail


@pytest.mark.parametrize('text', [
    '林海秋入选国家青年人才计划，主持国家自然科学基金青年项目。',
    '研究聚酰亚胺（PI）薄膜及PI基复合材料。', '导师不是课题组负责人。', '导师不再担任团队负责人。',
    '在德国做过博士后，主持科研项目，欢迎青年老师加入课题组。',
    '现有材料无法说明是否独立带组。', '官网未明确是否为年轻PI。',
    '研究海洋PI薄膜与复合材料。', '研究光学PIV和VPI理论。',
    '导师：林海秋；培养研究方向：催化转化、AI for Catalysis；拟研究课题：新材料。',
    '林海秋负责团队项目的验收。', '林海秋主持实验室建设工作。',
])
def test_independent_facts_and_expressed_uncertainty_are_preserved(text):
    assert m.ground_roles(text, [BIO]) == text


def test_only_keep_the_supported_role_and_scope_to_the_referenced_person():
    quotes = [BIO, ('冯小丁', '冯小丁，课题组负责人，独立PI。')]
    assert m.ground_roles('林海秋入选青年人才计划，是课题组负责人。冯小丁是课题组负责人。', quotes) == (
        '林海秋入选青年人才计划。冯小丁是课题组负责人。')
    assert m.ground_roles('冯小丁是年轻独立PI。', quotes) == '冯小丁是独立PI。'
    assert m.ground_roles('林海秋是年轻PI，主持青年项目。', [BIO]) == '林海秋：主持青年项目。'
    assert m.ground_roles('林海秋是年轻PI并入选青年人才计划。', [BIO]) == '林海秋入选青年人才计划。'
    assert m.ground_roles('林海秋是年轻PI。', [BIO]) == ''
    assert m.ground_roles('林海秋是年轻PI，主持科研项目。', []) == '林海秋：主持科研项目。'
    assert m.ground_roles('林海秋是年轻PI。', [('林海秋', '林海秋是青年PI。')]) == '林海秋是年轻PI。'


@pytest.mark.parametrize('quote', ['诚邀年轻PI加入。', '其合作导师是年轻PI。', '不是课题组负责人。',
                                   '课题组负责人：冯小丁', '希望独立带组。', '其导师是青年PI。'])
def test_not_a_role_assertion_for_this_teacher(quote):
    text = '林海秋研究催化，是年轻PI，是课题组负责人，独立带组。'
    assert m.ground_roles(text, [('林海秋', quote)]) == '林海秋研究催化。'


@pytest.mark.parametrize('heading', ['林海秋-示例大学材料学院', '示例大学 林海秋', '示例大学材料学院 — 林海秋'])
def test_profile_identity_is_explicit_in_either_heading_order(heading):
    source = dict(platform='official', title='林海秋', body=heading + '\n材料学院教授')
    m.check_profile_names('林海秋是示例大学材料学院教授。', [source])
    m.check_profile_names('该教师是示例大学材料学院教授。', [source])
    with pytest.raises(ValueError, match='林海秋'):
        m.check_profile_names('推荐冯小丁：研究催化。', [source])
    with pytest.raises(ValueError, match='林海秋'):
        m.check_profile_names('冯小丁是示例大学材料学院教授。', [source])


def test_do_not_guess_ownership_from_a_coauthor_or_a_roster():
    row = dict(platform='official', title='林海秋', body='示例大学 林海秋与冯小丁合作发表论文。')
    m.check_profile_names('推荐冯小丁：研究催化。', [row])
    assert m.instructions('优先海外归来的年轻PI') and m.ROLE_GUIDANCE in m.instructions('导师推荐')
