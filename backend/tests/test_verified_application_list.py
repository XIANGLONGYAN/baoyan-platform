from copy import deepcopy

import pytest

from baoyan.modules.information_search import admission_checklist_answer as answer, official
from baoyan.modules.information_search.workflow_models import Assessment, Contribution, Evidence
from baoyan.modules.information_search.workflow_runtime import paragraphs, validate_assessment


SCHOOL = '示例大学'
TITLE = '2027年接收推荐免试硕士研究生报名公告'
URL = 'https://yz.example.edu.cn/info/123/456.htm'
QUESTION = '请查官网、微信公众号、知乎和小红书，示例大学预推免报名需要哪些材料？不限学院，不限年份。'
LIST = ('四、报名须提交材料\n\n（一）《示例大学2027年接收推免硕士研究生申请表》；\n\n'
        '（二）盖章的本科成绩单；\n\n（三）本人学生证；\n\n（四）论文不作为必须提供材料。')
MASTERS = ('（1）申请推免硕士生须提交以下材料\n\n1.《示例大学2027年硕士推免生申请表》。\n\n'
           '2.历年成绩单。\n\n3.本人身份证。')


def sample(monkeypatch, *, masters=False, replace=None):
    monkeypatch.setitem(official.SCHOOL_DOMAINS, SCHOOL, 'example.edu.cn')
    goal = dict(goal_id='g1', school=dict(value=SCHOOL, status='explicit'),
                content=dict(value='预推免报名材料', status='explicit'))
    first = '本校推免生可在校内招生系统报名。'
    body = first + '\n\n' + ((MASTERS + '\n\n（2）申请直博生须提交以下材料\n\n1.博士研究计划。')
                             if masters else (LIST + '\n\n五、关于拟录取\n\n请及时确认。'))
    if replace:
        body = body.replace(*replace)
    doc = dict(doc_id='d1', goal_id='g1', platform='official', url=URL, title=TITLE, publisher='',
               body=body, paragraphs=paragraphs(body), retrieval_method='browser', text_truncated=False)
    item = Assessment(doc_id='d1', goal_id='g1', decision='keep', hard_match=dict(school='match', content='match'),
                      time_basis='unknown', source_type='official', coverage='partial',
                      evidence=[Evidence(evidence_id='e1', paragraph_id='p1', quote=first)],
                      contributions=[Contribution(text=first, evidence_ids=['e1'])])
    block = dict(text=first, goal_id='g1', citations=[dict(doc_id='d1', evidence_id='e1', url=URL, label=TITLE)])
    return goal, [(doc, item)], [block]


@pytest.mark.parametrize('masters', [True, False])
def test_recover_literal_only_from_accepted_current_school(monkeypatch, masters):
    goal, approved, blocks = sample(monkeypatch, masters=masters)
    blocks.append(dict(blocks[0], text='直博申请需要博士研究计划。'))
    data = {}
    answer.preserve(QUESTION, goal, approved, blocks, data)
    assert len(blocks) == 1
    expected = MASTERS if masters else LIST
    assert blocks[0]['text'] == expected
    ref, = blocks[0]['citations']
    doc, item = approved[0]
    assert validate_assessment(item, doc, goal)
    assert ref['url'] == URL
    for materials in [item.model_dump(), data['synthesis_materials']['d1']]:
        assert [e['quote'] for e in materials['evidence'] if e['evidence_id'] == ref['evidence_id']] == [expected]


@pytest.mark.parametrize(('old', 'new'), [
    (SCHOOL, '其他大学'), ('2027年', '2026年'), ('本人学生证', '博士申请表'),
    ('本人学生证', '附件：考生名单'), ('本人学生证', '报名号：AB123456'),
    ('本人学生证', '仅限专项申请者'), ('本人学生证', '已撤销'), ('（三）', '（二）'),
    ('本人学生证', '《其他大学推荐表》'), ('硕士', '博士'), ('本人学生证', '已作废'),
])
def test_ambiguous_or_mismatched_list_not_promoted(monkeypatch, old, new):
    goal, approved, blocks = sample(monkeypatch, replace=(old, new))
    original = deepcopy(blocks)
    data = {}
    answer.preserve(QUESTION, goal, approved, blocks, data)
    assert blocks == original and not data


@pytest.mark.parametrize('question', [
    '示例大学推免申请流程？', '示例大学推免报名需要哪些材料和流程？', '示例大学直博申请需要哪些材料？',
    '其他大学和示例大学推免申请需要哪些材料？', '示例大学2026年推免申请需要哪些材料？',
    '不要看示例大学推免申请材料。', '示例大学化学学院推免申请需要哪些材料？', '示例大学今年推免申请要哪些材料？',
    '示例大学考研需要哪些材料？', '示例大学预推免材料什么时候截止？', '示例大学跨专业推免申请要哪些材料？',
])
def test_other_goals_not_changed(monkeypatch, question):
    goal, approved, blocks = sample(monkeypatch)
    original = deepcopy(blocks)
    data = {}
    answer.preserve(question, goal, approved, blocks, data)
    assert blocks == original and not data


@pytest.mark.parametrize('case', ['uncited', 'unapproved', 'foreign', 'clipped', 'student', 'article', 'social',
                                  'year', 'other-school', 'department', 'duplicate', 'unread', 'changed', 'cap',
                                  'foreign-title', 'unrelated', 'camp', 'invalid-id', 'stale', 'model-reject'])
def test_no_scope_or_visibility_expansion(monkeypatch, case):
    goal, approved, blocks = sample(monkeypatch)
    doc, item = approved[0]
    if case == 'uncited':
        blocks[0]['citations'][0]['doc_id'] = 'd2'
    if case == 'unapproved':
        item.decision = 'discard'
    if case == 'foreign':
        doc['url'] = 'https://www.someother.edu.cn/info/123/456.htm'
    if case == 'clipped':
        doc['text_truncated'] = True
    if case == 'student':
        item.source_type = 'personal_experience'
    if case == 'article':
        doc['title'] = '示例大学法学院' + TITLE
    if case == 'foreign-title':
        doc['title'] = '其他大学' + TITLE
    if case == 'camp':
        doc['title'] = '夏令营' + TITLE
    if case == 'unrelated':
        doc['title'] = '招生导航'
    if case == 'invalid-id':
        item.doc_id = 'unrelated'
    if case == 'model-reject':
        from baoyan.modules.information_search import workflow_model
        monkeypatch.setattr(workflow_model, 'filter_admission_text', lambda *args: '')
    if case == 'social':
        doc['platform'] = 'zhihu'
    if case == 'year':
        goal['time_range'] = dict(value='2026年', status='explicit')
    if case == 'department':
        goal['department'] = dict(value='计算机学院', status='explicit')
    if case in ('other-school', 'duplicate', 'stale'):
        extra = deepcopy(doc)
        extra['doc_id'] = 'd2'
        if case == 'other-school':
            extra['url'] = 'https://www.another.edu.cn/2027/abc.htm'
        if case == 'stale':
            extra['body'] = '修订稿'
        approved.append((extra, item.model_copy(update={'doc_id':'d2'})))
    if case == 'unread':
        doc['paragraphs'].append(dict(paragraph_id='p100', text='例' * 8500))
    if case == 'changed':
        doc['paragraphs'][1]['text'] = '更改后的清单'
    if case == 'cap':
        item.evidence.extend(Evidence(evidence_id=f'p{i}', paragraph_id='p1', quote=doc['paragraphs'][0]['text'])
                             for i in range(11))
    original = deepcopy(blocks), deepcopy(approved)
    data = {}
    answer.preserve(QUESTION, goal, approved, blocks, data)
    assert (blocks, approved) == original and not data


def test_keep_independent_source_and_cross_major_condition(monkeypatch):
    goal, approved, blocks = sample(monkeypatch)
    blocks[0]['text'] = '跨专业申请需另交说明。'
    blocks.append(dict(text='其他经验', goal_id='g1', citations=[dict(doc_id='d2',evidence_id='x')]))
    original = deepcopy(blocks)
    answer.preserve(QUESTION, goal, approved, blocks, {})
    assert blocks[0]['text'] == LIST and blocks[1:] == original


def test_other_verified_notices_keep_their_own_attribution(monkeypatch):
    goal, approved, blocks = sample(monkeypatch)
    doc, item = approved[0]
    extra = dict(doc, doc_id='d2', title='校内直博流程说明', url='https://yz.example.edu.cn/other.htm')
    approved.append((extra, item.model_copy(update={'doc_id': 'd2'})))
    separate = dict(text='此规定不适用于直博。', goal_id='g1', citations=[dict(doc_id='d2', evidence_id='e1')])
    blocks.append(separate)
    answer.preserve(QUESTION, goal, approved, blocks, {})
    assert blocks[0]['text'] == LIST and blocks[1:] == [separate]


@pytest.mark.asyncio
@pytest.mark.parametrize('masters', [False, True])
async def test_workflow_persists_and_cites_the_checklist(tmp_path, monkeypatch, masters):
    import json
    from uuid import uuid4

    from baoyan.modules.information_search.api import SearchBlock, SearchResponse, Source
    from baoyan.modules.information_search.workflow_models import TurnRequest
    from baoyan.modules.information_search.workflow_runtime import Workflow

    _, approved, _ = sample(monkeypatch, masters=masters)
    doc, _ = approved[0]
    expected = MASTERS if masters else LIST
    seen = []

    async def run(stage, payload, choice, schema):
        seen.append(stage)
        if stage == 'interpret':
            fields = dict(school=SCHOOL, platforms=['official'], content='预推免报名材料')
            return dict(action='ready', scope_patch={
                'goals.g1.' + key: dict(value=value, status='explicit', source='turn:' + payload['turn_id'])
                for key, value in fields.items()})
        if stage == 'queries':
            return dict(queries=[dict(goal_id='g1', platform='official', query=SCHOOL + '推免报名材料')])
        if stage == 'assess':
            entry, = payload['documents_with_paragraph_ids']
            assert expected in [x['text'] for x in entry['paragraphs']]
            original = entry['paragraphs'][0]
            return dict(items=[dict(doc_id=entry['doc_id'], goal_id='g1', decision='keep',
                         hard_match={k:'match' for k in ('time','department','stage','school','content')},
                         coverage='complete', source_type='official', time_basis='unknown',
                         evidence=[dict(evidence_id='e1', paragraph_id=original['paragraph_id'])],
                         contributions=[dict(text=original['text'], evidence_ids=['e1'])])])
        if stage == 'compose':
            entry, = payload['approved_materials']
            return dict(answer_blocks=[dict(goal_id='g1', text=entry['contributions'][0]['text'],
                        citations=[dict(doc_id=entry['doc_id'], evidence_id='e1')])])
        raise AssertionError(stage)

    async def execute(payload, owner, **kwargs):
        assert payload.sources == ['official']
        source = Source(platform='official', title=TITLE, url=URL, read_status='readable', read_text=doc['body'],
                        excerpt='招生通知', retrieval_method='browser')
        return SearchResponse(blocks=[SearchBlock(status='evidence', sources=[source], blocked_sources=[], points=[])])

    workflow = Workflow(tmp_path/'turn.sqlite', execute, runner=run)
    request = TurnRequest(task_id=uuid4(), turn_id=uuid4(), expected_scope_version=0,
                          question=SCHOOL+'预推免报名需要哪些材料？')
    view = await workflow.start('local', request)
    assert view.state == 'completed' and view.answer_blocks, seen
    block = view.answer_blocks[0]
    assert block.text == expected and block.citations[0].url == URL
    row = workflow.store.turn('local', request.task_id, request.turn_id)
    evidence = json.loads(row['data'])['assessments'][0]['evidence']
    assert [e['quote'] for e in evidence if e['evidence_id'] == block.citations[0].evidence_id] == [expected]
