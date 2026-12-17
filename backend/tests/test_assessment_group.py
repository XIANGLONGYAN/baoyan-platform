from baoyan.modules.information_search.workflow_runtime import paragraphs
from baoyan.modules.information_search.admission_evidence import assessment_checklist
import pytest


LIST = """四、报名须提交材料

相关材料扫描电子版在报名系统中提交，清单如下：

（一）本人签名的申请表；

（二）学习成绩表；

（三）本人学生证；

（四）论文不作为必须提供材料。"""
BODY = '某大学2027年接收推免生通知\n\n' + LIST + '\n\n五、关于拟录取\n\n网上确认。'


@pytest.mark.parametrize('body', [BODY, BODY.replace('（一）','1.').replace('（二）','2.').replace(
    '（三）','3.').replace('（四）','4.').replace('四、报名','（四）报名').replace('五、关于','（五）关于')])
def test_whole_checklist_preserves_source_boundaries(body):
    parts = paragraphs(body)
    heading, original, end, final = parts
    assert original['text'] in body and '申请表' in original['text'] and '不作为必须' in original['text']
    assert '关于拟录取' in end['text'] and '关于拟录取' not in original['text']
    assert [x['paragraph_id'] for x in parts] == ['p1', 'p2', 'p8', 'p9']


@pytest.mark.parametrize('bad', [BODY.replace('（三）','（二）'), BODY.replace('（三）','3.'),
    BODY.replace('（二）',''), BODY.replace('五、关于拟录取','其他'), BODY+BODY, BODY.replace('推免','夏令营'),
    BODY.replace('本人学生证','截止日期为9月15日'), BODY.replace('学习成绩表','参考链接https://example.org/'),
    BODY.replace('（四）','申请人如需补交请另联系。\n（四）')])
def test_reject_open_or_invalid_group(bad):
    assert assessment_checklist(bad) is None


def test_masters_separate_from_direct_phd_with_full_width_whitespace():
    body = ('某大学推免通知\n\n　　（1）申请推免硕士生须提交以下材料\n\n　　1.历年成绩单。'
            '\n\n　　2.申请表。\n\n　　3.身份证。\n\n　　（2）申请直博生须提交以下材料\n\n　　1.研究计划书。')
    part = paragraphs(body)[1]
    assert part['text'] in body and '身份证' in part['text']
    assert '研究计划书' not in part['text'] and '直博生' not in part['text']
