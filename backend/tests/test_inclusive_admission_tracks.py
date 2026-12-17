"""A notice open to both ordinary and direct-doctoral applicants remains usable."""
import pytest

from baoyan.modules.information_search import workflow_model as model


QUESTION = '只看官网，示例大学能源学院2027年推免报名通知'
TITLE = '示例大学能源学院关于2027年接收推荐免试研究生（含直博生）预报名的通知'


@pytest.mark.parametrize('title', [
    TITLE, TITLE.replace('推荐免试研究生（含直博生）', '推免生(包括直博生)'),
    TITLE.replace('（含直博生）', ' （含直博）'),
    TITLE.replace('推荐免试研究生', '优秀应届本科毕业生免试攻读研究生'),
    TITLE.replace('推荐免试研究生', '推荐免试攻读硕士学位研究生'),
])
def test_inclusive_registration_is_not_doctoral_only(title):
    assert not model.conflicting_admission_track(title, QUESTION, {})
    assert model.matching_notice_excerpt('学院接收推荐免试研究生。', title, QUESTION, {})


@pytest.mark.parametrize('title,query', [
    ('学院关于2027年接收直博生的通知', QUESTION),
    ('推免生（仅含直博生）报名通知', QUESTION),
    ('推荐免试研究生（含直博生专项）报名通知', QUESTION),
    (TITLE + '和统考安排', QUESTION),
    (TITLE + '\n直博生申请须提交推荐信。', QUESTION),
    (TITLE, QUESTION + '，排除直博'),
    (TITLE, QUESTION + '，只看硕士'),
    (TITLE, '2027年统考报名'),
    (TITLE.replace('推荐免试研究生', '免试攻读研究生') + '。直博生须提供推荐信。', QUESTION),
    (TITLE.replace('推荐免试研究生', '免试攻读研究生'), QUESTION + '，只看硕士'),
])
def test_conflicts_and_separate_doctoral_rules_are_still_excluded(title, query):
    assert model.conflicting_admission_track(title, query, {})
    assert not model.matching_notice_excerpt('学院接收推荐免试研究生。', title, query, {})
