from copy import deepcopy

import pytest

from baoyan.modules.information_search.admission_checklists import material_referral, restore_cited_details


GOAL = dict(goal_id='g', school=dict(value='河北大学'), stage=dict(value='推免'),
            time_range=dict(value='2027年'), content=dict(value='接收推免生报名材料'))
QUESTION = '只查官网，河北大学2027年接收推免生要交哪些材料？'
REFERRAL = '考生应联系报考学院提交申请材料。'
CONDITIONS = ['二、申请条件', '1.学习成绩优秀。', '2.已取得推免资格。']
MATERIALS = ['2.材料提交。考生须提交申请材料，包括成绩单、外语水平证明、申请表。']


def fixture(quotes, text=''):
    meta = dict(goal_id='g', doc_id='d', platform='official',
                url='https://example.hbu.edu.cn/2027/notice.htm',
                title='河北大学2027年接收推荐免试研究生通知-河北大学研究生院')
    flags = dict(retrieval_method='official_reader', text_truncated=False)
    body = '\n\r\n'.join(quotes)
    result = dict(selected_platforms=['official'], cards=[dict(**meta, **flags, read_text=body)],
                  displayed_doc_ids=['d'], documents=[dict(**meta, **flags, body=body)])
    if text:
        ids = [str(i) for i in range(len(quotes))]
        result['synthesis_materials'] = dict(d=dict(
            **meta, evidence=[dict(evidence_id=i, quote=q) for i, q in zip(ids, quotes)],
            contributions=[dict(evidence_ids=ids)]))
        result['answer_blocks'] = [dict(goal_id='g', text=text, citations=[
            dict(doc_id='d', url=meta['url'], evidence_id=i) for i in ids])]
    return result


@pytest.mark.parametrize('line', [
    REFERRAL, '报名所需材料详见“预推免报名系统”。', '材料提交要求详见学院网站公布的相关通知。',
])
def test_school_referral_is_only_an_instruction(line):
    data = fixture(['三、工作流程', '（3）' + line])
    assert material_referral(data, GOAL, QUESTION) == (data['documents'][0], line)
    assert not material_referral(data, GOAL, '提交材料最晚是什么时候？')
    assert not material_referral(data, GOAL, QUESTION.replace('2027', '2028'))
    assert not material_referral(data, dict(GOAL, department=dict(value='法学院')), QUESTION)


@pytest.mark.parametrize('bad', [
    '重复', '换校', '换届', '失效', '换网址', '截断', '摘要', '专项', '隐私', '正文变化', '已有答复', '多校',
])
def test_referral_rejects_conflicts(bad):
    data = fixture([REFERRAL])
    doc, card = data['documents'][0], data['cards'][0]
    if bad == '重复':
        data = fixture([REFERRAL, REFERRAL])
    elif bad in ('换校', '换届', '失效', '专项'):
        old, new = dict(换校=('河北大学', '河南大学'), 换届=('2027', '2026'),
                       失效=('通知', '通知（作废）'), 专项=('通知', '专项通知'))[bad]
        doc['title'] = card['title'] = doc['title'].replace(old, new)
    elif bad == '换网址':
        doc['url'] = card['url'] = 'https://example.tju.edu.cn/notice'
    elif bad == '截断':
        doc['text_truncated'] = card['text_truncated'] = True
    elif bad == '摘要':
        doc['retrieval_method'] = card['retrieval_method'] = 'official_index'
    elif bad == '隐私':
        data = fixture(['学号：12121212', REFERRAL])
    elif bad == '正文变化':
        card['read_text'] += '已失效'
    elif bad == '已有答复':
        data['answer_blocks'] = [dict(text='已查到')]
    else:
        data['cards'] *= 2
    assert not material_referral(data, GOAL, QUESTION)


def test_already_cited_items_replace_dangling_summary_only():
    for quotes, text, question, expected in [
        (CONDITIONS, '通知列出两项申请条件。', '申请条件是什么？', '申请条件\n1.学习成绩优秀。\n2.已取得推免资格。'),
        (MATERIALS, '上述材料须按要求提交。', QUESTION, MATERIALS[0].removeprefix('2.材料提交。')),
    ]:
        data = fixture(quotes, text)
        before = deepcopy(data)
        restore_cited_details(data, GOAL, question)
        before['answer_blocks'][0]['text'] = expected
        assert data == before


@pytest.mark.parametrize('change', [
    '遗漏', '插入限制', '错序', '链接变化', '混合引用', '不完整引用', '摘要', '重复', '答复已有内容',
])
def test_citation_repair_never_expands_beyond_the_exact_passage(change):
    data = fixture(CONDITIONS, '通知列出两项申请条件。')
    card, block = data['cards'][0], data['answer_blocks'][0]
    if change == '遗漏':
        card['read_text'] += '\n3.满足外语条件。'
    elif change == '插入限制':
        card['read_text'] = card['read_text'].replace('2.', '以下仅限专项。\n2.')
    elif change == '错序':
        data['synthesis_materials']['d']['evidence'].reverse()
    elif change == '链接变化':
        card['url'] += '?updated'
    elif change == '混合引用':
        block['citations'][-1]['doc_id'] = 'other'
    elif change == '不完整引用':
        block['citations'].pop()
    elif change == '摘要':
        card['retrieval_method'] = 'official_index'
    elif change == '重复':
        card['read_text'] *= 2
    else:
        block['text'] = '需学习成绩优秀并取得推免资格。'
    before = deepcopy(data)
    restore_cited_details(data, GOAL, '申请条件是什么？')
    assert data == before
