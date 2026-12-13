from types import SimpleNamespace

import pytest

from baoyan.modules.information_search.workflow_diandian import integrate
from baoyan.modules.information_search.workflow_model import clean_answer_text


ANSWER = '有同学提到，课题组研究电化学。'
NOTE = ('需要说明的是：以上均为小红书点点回答的转述与索引，并非院系官网原文或两位老师本人的正式介绍，'
        '请不要据此当作官方事实，也不宜视作已独立核验')
REVIEW = '“横向经费充足、常与大厂合作、时间弹性大”'
TAIL = ('；其中' + REVIEW + '属于站内同学评价，是个人经验，不代表普遍情况。'
        '若要据此做出选择，建议再查阅学院官方导师页确认研究方向与招生情况。')


@pytest.mark.parametrize('source', ['小红书点点', '小红书', '小红书点 点', 'Diandian'])
@pytest.mark.asyncio
async def test_note_cannot_displace_supported_answer_or_its_link(source):
    url = 'https://www.xiaohongshu.com/explore/example'
    report = dict(goal_id='g1', question='研究方向', status='ready', answer=ANSWER,
                  references=[dict(title='项目经验', url=url)])
    data = dict(scope=dict(goals=[dict(goal_id='g1')]), diandian_reports=[report])
    seen = []

    async def runner(stage, payload, *_):
        seen.append(stage)
        text = ANSWER + '\n\n' + NOTE.replace('小红书点点', source) + '。'
        return dict(answer_blocks=[dict(goal_id='g1', text=text,
                                        citations=payload['approved_materials'][0]['references'])])

    await integrate(SimpleNamespace(runner=runner), SimpleNamespace(question='研究方向'), data)
    assert seen == ['compose']
    assert data['answer_blocks'][0]['text'] == ANSWER
    assert data['answer_blocks'][0]['citations'][0]['url'] == url


def test_keep_the_attributed_experience_in_the_middle_of_the_note():
    assert clean_answer_text(ANSWER + NOTE + TAIL) == ANSWER + REVIEW + '属于站内同学评价。'


@pytest.mark.parametrize('text', [
    ANSWER + '需要说明的是：该院未披露本年度招生名额。',
    ANSWER + '以上均为小红书回答的转述与索引，并非校方确认的招生名额，名额需另查。',
    '原文写道：“' + NOTE + '。”',
    '原文写道：“研究方向。' + NOTE + '。后面还有其他内容。”',
    '引文原文为「研究方向。' + NOTE + '。」',
    '研究方向。\n> ' + NOTE + '。',
    '官网转述与索引页面已于九月调整。',
    '研究生院官网的回复并非院系官网原文。',
    '资料来自小红书。原文 https://example.org/overview 。',
])
def test_preserve_quotes_links_and_specific_limitations(text):
    assert clean_answer_text(text) == text


def test_cleaning_preserves_the_next_sentence_and_link():
    detail = '学院尚未公布名额。原文 https://example.org/plan 。'
    assert clean_answer_text(ANSWER + NOTE + '。' + detail) == ANSWER + detail
