import pytest

from baoyan.modules.information_search.official_passages import displayable_excerpt, literal_summary
from test_admission_degree_passages import GROUP

TITLE = '示例大学2027年硕士研究生招生章程'
QUESTION = TITLE.replace('章程', '简章')
DATE = ('报名时间为2026年10月19日至10月28日（预报名时间为2026年10月1日至10月9日，'
        '相关工作安排由各省级教育招生考试机构确定并公布），每日8:00—20:00。')
INDEX = '各专业招生人数详见招生目录。'
BODY = (INDEX + '\n' + GROUP + '\n四、报名\n（一）报名\n1.考生应在规定时间登录“中国研究生招生信息网”'
        '（网址：https://yz.chsi.com.cn）参加报名，' + DATE + '\n五、考试和录取\n')


def read(question, **kw):
    return literal_summary(dict(title=TITLE, read_text=BODY, **kw), question, question, INDEX, displayable_excerpt)


def test_general_brochure_uses_complete_passages():
    assert read(QUESTION) == DATE + '\n…\n' + GROUP
    assert read('报名时间') == DATE
    assert read('报考条件') == GROUP
    assert read(QUESTION, text_truncated=True) == INDEX


@pytest.mark.parametrize('question', [QUESTION.replace('2027','2028'), QUESTION.replace('硕士','博士'),
                                      '专项' + QUESTION, '只看学费' + QUESTION])
def test_no_broadening(question):
    assert DATE not in read(question) and GROUP not in read(question)
