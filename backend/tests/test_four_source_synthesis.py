"""Four independent source facts traverse retrieval, screening, synthesis, persistence and retry."""
import httpx
import pytest
from test_search_workflow import Fixture, body, setup
from baoyan.modules.information_search import diandian_turn
from baoyan.modules.information_search.api import SearchBlock, SearchResponse, Source


FACTS = {
    'official': ('https://faculty.example.edu.cn/one', '学院说明奖学金截止日为五月十日。'),
    'zhihu': ('https://www.zhihu.com/question/123/answer/456', '知乎答主曾先用项目复盘说明工程取舍。'),
    'wechat': ('https://mp.weixin.qq.com/s/fixture', '学院公众号建议提交单页研究计划。'),
    'xiaohongshu': ('https://www.xiaohongshu.com/explore/fixture', '有申请者在组会上先做英文自我介绍。'),
}
@pytest.mark.asyncio
@pytest.mark.parametrize('scenario',['initial','after_login','model_failure','official_error','wechat_error','zhihu_error','zhihu_excerpt','editorial_tail'])
async def test_distinct_source_evidence_survives_every_path(tmp_path,monkeypatch,scenario):
    monkeypatch.setenv('EXPERIENCE_XHS_SEARCH_MODE','diandian')
    fixture=Fixture()
    unavailable = scenario.removesuffix('_error') if scenario.endswith('_error') else None
    async def retrieve(payload,owner,**kwargs):
        platform=payload.sources[0]
        assert platform!='xiaohongshu'
        if platform == unavailable:
            raise RuntimeError('isolated channel unavailable')
        url, fact=FACTS[platform]
        if scenario == 'zhihu_excerpt' and platform == 'zhihu':
            hits = [Source(platform=platform,title='候选原文',url=href,read_status='excerpt_only',excerpt=fact)
                    for href in (url+'?utm_source=test',url,'https://www.zhihu.com/search?q=example','https://example.org/p/123')]
            return SearchResponse(blocks=[SearchBlock(status='no_evidence',sources=hits,blocked_sources=[],points=[])])
        source=Source(platform=platform,title=platform,url=url,read_status='readable',read_text=fact,excerpt=fact)
        return SearchResponse(blocks=[SearchBlock(status='evidence',sources=[source],blocked_sources=[],points=[])])
    fixture.execute=retrieve
    _,app,runtime=setup(tmp_path,fixture)
    async def diandian(owner,task,turn,question,*,store,retry=False):
        if scenario=='after_login' and not retry:
            return {'status':'unavailable','reason':'DIANDIAN_LOGIN_REQUIRED'}
        url,text=FACTS['xiaohongshu']
        if scenario == 'editorial_tail':
            text += '我在面试时先讲了个人项目。'
        return {'status':'ready','answer':text,'references':[{'url':url,'title':'点点所引笔记'}]}
    monkeypatch.setattr(diandian_turn,'query_for_workflow',diandian)
    async def runner(stage,d,choice,schema):
        if stage=='assess':
            items=[]
            for doc in d['documents_with_paragraph_ids']:
                para=doc['paragraphs'][0]
                items.append(dict(doc_id=doc['doc_id'],goal_id=d['goal']['goal_id'],decision='keep',
                    hard_match={'content':'match'},time_basis='unknown',source_type='personal_experience',coverage='complete',
                    evidence=[dict(evidence_id='e1',paragraph_id=para['paragraph_id'],quote=para['text'])],
                    contributions=[dict(text=para['text'], evidence_ids=['e1'])]))
            return {'items':items}
        if stage=='compose':
            if 'existing_cited_answers' not in d:
                m=d['approved_materials'][0]
                return {'answer_blocks':[dict(goal_id=m['goal_id'],text=m['contributions'][0]['text'],
                    citations=[dict(doc_id=m['doc_id'],evidence_id=m['evidence'][0]['evidence_id'])])]}
            assert choice=='deepseek-flash'
            materials=d['approved_materials']
            assert {'official','zhihu','wechat'} - {unavailable, 'zhihu' if scenario=='zhihu_excerpt' else None} <= {m['platform'] for m in materials}
            if scenario=='model_failure':
                return {'answer_blocks':[]}
            texts=[];refs=[]
            for m in materials:
                if 'answer' in m:
                    texts.append(m['answer']);refs.extend(m['references'])
                else:
                    texts.append(m['contributions'][0]['text'])
                    refs.append(dict(doc_id=m['doc_id'],evidence_id=m['evidence'][0]['evidence_id']))
            text = ' '.join(texts)
            if scenario == 'editorial_tail':
                text += ('\n\n小红书上有学生提到，面试常从个人项目说起。这些是个人整理的体验性转述，'
                         '未经学院官网逐一核实，其中招生名额、头衔等具体信息不宜直接采信，联系前建议以学院官网导师页确认。')
            return {'answer_blocks':[dict(goal_id='g1',text=text,citations=refs)]}
        return await fixture.model(stage,d,choice,schema)
    runtime.runner=runner
    req=body(question='请综合官网、公众号、知乎、小红书，整理学院申请信息并附原文。')
    path=f"/w/workflow/tasks/{req['task_id']}/turns/{req['turn_id']}"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
        v=(await c.post('/w/workflow/turns',json=req)).json()
        assert v['state']=='completed'
        if scenario=='after_login':
            assert FACTS['xiaohongshu'][1] not in ''.join(b['text'] for b in v['answer_blocks'])
            for platform in ('official','wechat','zhihu'):
                url,fact=FACTS[platform]
                assert any(fact in b['text'] and url in [x['url'] for x in b['citations']] for b in v['answer_blocks'])
            v=(await c.post(path+'/diandian/retry')).json()
        assert v['answer_blocks']==(await c.get(path)).json()['answer_blocks']
        if scenario == 'editorial_tail':
            assert len(v['answer_blocks']) == 1
            assert v['answer_blocks'][0]['text'].endswith('\n\n有学生提到，面试常从个人项目说起。')
        if scenario == 'model_failure':
            assert all(not block['text'].startswith('小红书点点：') for block in v['answer_blocks'])
        if scenario == 'zhihu_excerpt':
            assert v['zhihu_candidates'] == [{'title':'候选原文','url':FACTS['zhihu'][0],'read_status':'excerpt_only'}]
            assert (await c.get(path)).json()['zhihu_candidates'] == v['zhihu_candidates']
            assert all(card['platform'] != 'zhihu' for card in v['cards'])
        if unavailable:
            assert v['platform_status'][unavailable]=='unavailable'
        for platform,(url,fact) in FACTS.items():
            if platform == unavailable or (scenario == 'zhihu_excerpt' and platform == 'zhihu'):
                assert all(fact not in b['text'] and url not in [x['url'] for x in b['citations']] for b in v['answer_blocks'])
                continue
            if scenario == 'model_failure' and platform == 'xiaohongshu':
                assert all(fact not in b['text'] for b in v['answer_blocks'])
                assert any(url in [x['url'] for x in b['citations']] for b in v['answer_blocks'])
                continue
            assert any(fact in b['text'] and url in [x['url'] for x in b['citations']] for b in v['answer_blocks']), (scenario,fact,v['answer_blocks'])


@pytest.mark.parametrize('text', [
    '有学生提到，团队有海外合作。官网没有列出本年度具体招生名额。',
    '有学生提到，团队有海外合作。这些是个人整理的体验性转述，未经学院官网核实，后续学院确认该项目已结项。',
    '官网公告写明：“这些是个人整理的体验性转述，未经学院官网核实。”',
    '有学生提到，面试会讨论项目，但未提及接收推免生的数量。',
    '论文页列有引文。详见 https://scholar.google.com/citations?user=example。',
    '教程解释“原文依据见 citations 中列出的个人主页段落。”',
    '原文引用统计。见 citations 中列出的 2026 年引用次数。',
])
def test_answer_cleaner_preserves_specific_gaps_and_quotes(text):
    from baoyan.modules.information_search.workflow_model import clean_answer_text
    assert clean_answer_text(text) == text


@pytest.mark.parametrize('tail', ['原文依据见 citations 中列出的个人主页段落。', '出处详见citations。'])
def test_answer_cleaner_drops_only_internal_reference_instructions(tail):
    from baoyan.modules.information_search.workflow_model import clean_answer_text
    text = '该团队研究电催化材料的设计合成。'
    assert clean_answer_text(text + tail) == text


@pytest.mark.asyncio
@pytest.mark.parametrize('title,platform,goal_id,evidence_id,supported', [
    ('材料学院接收推荐免试生办法', 'official', 'g1', 'p1', True),
    ('材料学院统考复试办法', 'official', 'g1', 'p1', False),
    ('材料学院接收推荐免试生办法', 'official', 'g2', 'p1', False),
    ('材料学院接收推荐免试生办法', 'official', 'g1', 'p2', False),
    ('材料学院接收推荐免试生办法', 'xiaohongshu', 'g1', 'p1', False),
])
async def test_policy_only_from_cited_official_same_goal_track(title, platform, goal_id, evidence_id, supported):
    from baoyan.modules.information_search import workflow_model as model
    from baoyan.modules.information_search.workflow_models import Composition
    original = '通知原文：“英语考核占20%。考核时长5分钟。”'
    experience = '有学生提到，老师问过项目的难点。'
    async def runner(*_):
        return dict(answer_blocks=[dict(goal_id='g1', text=(
            original + '学院规定英语考核占20%。' + '官网写明：“外语成绩占60%。”' +
            '考研复试成绩构成为英语10%、专业课90%。' + experience),
            citations=[dict(doc_id='d1', evidence_id='p1'), dict(doc_id='story', evidence_id='p2')])])
    data = dict(question='继续说一下复试要求', goals=[dict(goal_id='g1', stage=dict(value='推免'))],
                approved_materials=[dict(goal_id=goal_id, platform=platform, title=title, doc_id='d1',
                                         evidence=[dict(evidence_id=evidence_id, quote='英语考核占20%。考核时长5分钟。')]),
                                    dict(goal_id='g1', platform='zhihu', doc_id='story',
                                         evidence=[dict(evidence_id='p2', quote='我在面试时，老师问过项目的难点。')])])
    result = await model.call('compose', data, 'deepseek-flash', Composition, model.Budget(), runner)
    block = result.answer_blocks[0]
    assert block.text == ((original + '学院规定英语考核占20%。') if supported else '') + experience
    assert block.citations[0].doc_id == 'd1'


@pytest.mark.asyncio
async def test_screenshot_policy_is_rejected_and_cited_experience_is_kept():
    from baoyan.modules.information_search import workflow_model as model
    from baoyan.modules.information_search.workflow_models import Composition
    experience = '有考生提到，抽签后用英语介绍课题，约3分钟。'
    fake = '通知原文：“口试占40%。”'
    calls = []
    async def runner(_, data, *_args):
        calls.append(data)
        return dict(answer_blocks=[dict(goal_id='g1', text=fake if len(calls)==1 else experience,
                                        citations=[dict(doc_id='dd', evidence_id='r1')])])
    data = dict(question='保研复试考什么？', approved_materials=[
        dict(goal_id='g1', doc_id='dd', platform='xiaohongshu',
             answer='截图上说口试占40%。我在面试时抽签后用英语介绍课题，约3分钟。',
             references=[dict(evidence_id='r1')])])
    result = await model.call('compose', data, 'deepseek-flash', Composition, model.Budget(), runner)
    assert len(calls) == 2 and 'previous_response_error' in calls[-1]
    assert result.answer_blocks[0].text == experience

    data['approved_materials'][0]['answer'] = '截图上说口试占40%。'
    assert not model._admission_answer(result.answer_blocks[0], data)


def test_admission_filter_keeps_science_facts_and_specific_gaps():
    from baoyan.modules.information_search.workflow_model import _admission_answer
    from baoyan.modules.information_search.workflow_models import AnswerBlock
    text = '实验测得效率提高20%。官网尚未公布今年的评分标准。'
    block = AnswerBlock(goal_id='g1', text=text, citations=[dict(doc_id='d', evidence_id='p')])
    assert _admission_answer(block, dict(question='保研选导师')) == text


@pytest.mark.parametrize('unsupported', [
    '根据学院发布的通知，口语题现场抽签。',
    '校方通知指出，所有人都要参加实验操作。',
    '学院规定英语必须抽签，但未提及考试地点。',
    '学院规定英语必须抽签但未提及考试地点。',
    '问答部分原文为：“汇报后，进行外语测试。随后抽题作答。”',
])
def test_anecdotes_cannot_establish_notice_text_on_a_followup(unsupported):
    from baoyan.modules.information_search.workflow_model import filter_admission_text
    goal = dict(content={'value': '推免复试考核形式'})
    story = '另有考生提到，线下面试约15—20分钟，抽签后翻译英文题。'
    assert filter_admission_text(unsupported + story, '再补几个例子', goal) == story


def test_citing_one_real_clause_does_not_validate_an_extra_requirement():
    from baoyan.modules.information_search.workflow_model import filter_admission_text
    evidence = [('学院推免复试通知', '考生须携带学生证。')]
    statement = '学院规定，除“考生须携带学生证”之外还要带两封推荐信。'
    assert not filter_admission_text(statement, '推免复试', {}, evidence)
    assert filter_admission_text('学院规定，考生须携带学生证。', '推免复试', {}, evidence)


@pytest.mark.parametrize('statement', [
    '学院规定，英语听说占复试总成绩的20%。',
    '问答部分原文为：“英语听说成绩占复试总成绩的20%。”',
    '据一名学长回忆，英文面试约5分钟。',
])
def test_same_track_evidence_survives_formatting_and_express_exclusion(statement):
    from baoyan.modules.information_search.workflow_model import filter_admission_text
    evidence = [('学院推免复试通知', '英语听说成绩占复试总成绩的 20 ％。本通知不适用于统考生。')]
    assert filter_admission_text(statement, '推免复试考什么？', {}, evidence) == statement
    assert not filter_admission_text('学院规定，英语听说占复试总成绩的30%。', '推免复试', {}, evidence)
    assert not filter_admission_text('学院规定，实验操作占复试总成绩的20%。', '推免复试', {}, evidence)
    assert not filter_admission_text('通知原文：“英语听说占复试总成绩的20%。”', '推免复试', {}, evidence)


@pytest.mark.asyncio
async def test_unsupported_policy_block_does_not_erase_other_admission_results():
    from baoyan.modules.information_search import workflow_model as model
    from baoyan.modules.information_search.workflow_models import Composition
    async def runner(*_):
        return dict(answer_blocks=[
            dict(goal_id='g1', text='考研复试英语成绩占40%。', citations=[dict(doc_id='dd', evidence_id='r1')]),
            dict(goal_id='g1', text='有学生提到，先自我介绍。', citations=[dict(doc_id='dd', evidence_id='r2')]),
        ])
    budget = model.Budget()
    report = dict(goal_id='g1', doc_id='dd', platform='xiaohongshu',
                  answer='我在面试时先做了自我介绍。',
                  references=[dict(evidence_id='r1'), dict(evidence_id='r2')])
    result = await model.call('compose', dict(question='推免英语面试', approved_materials=[report]),
                              'deepseek-flash', Composition, budget, runner)
    assert budget.calls == 1 and len(result.answer_blocks) == 1
    assert result.answer_blocks[0].citations[0].evidence_id == 'r2'


@pytest.mark.asyncio
async def test_notes_search_exposes_only_safe_unread_candidates(tmp_path, monkeypatch):
    monkeypatch.setenv('EXPERIENCE_XHS_SEARCH_MODE', 'notes')
    fixture = Fixture()
    base = 'https://www.xiaohongshu.com/explore/'
    unread = base + 'a' * 24 + '?xsec_token=valid_note_token&xsec_source=pc_search'
    read = base + 'b' * 24

    async def retrieve(payload, owner, **kwargs):
        assert payload.sources == ['xiaohongshu']
        candidates = [
            unread, unread.replace('/explore/', '/discovery/item/'),
            unread.replace('www.xiaohongshu.com', 'example.org'),
            unread.replace('https://', 'https://someone@'), read,
        ]
        sources = [Source(platform='xiaohongshu', title='待阅读笔记', url=url,
                          read_status='excerpt_only', excerpt='不可作为引用') for url in candidates]
        sources.append(Source(platform='xiaohongshu', title='已阅读笔记', url=read,
                              read_status='readable', read_text='访谈实录。', excerpt='访谈实录。'))
        return SearchResponse(blocks=[SearchBlock(status='evidence', sources=sources, blocked_sources=[], points=[])])

    fixture.execute = retrieve
    _, app, _ = setup(tmp_path, fixture)
    req = body(question='只搜索小红书的访谈实录。')
    path = f"/w/workflow/tasks/{req['task_id']}/turns/{req['turn_id']}"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        result = (await client.post('/w/workflow/turns', json=req)).json()
        assert result['state'] == 'completed'
        assert result['xiaohongshu_candidates'] == [
            {'title': '待阅读笔记', 'url': unread, 'read_status': 'excerpt_only'},
        ]
        assert [card['url'] for card in result['cards']] == [read]
        assert [link['url'] for block in result['answer_blocks'] for link in block['citations']] == [read]
        assert (await client.get(path)).json()['xiaohongshu_candidates'] == result['xiaohongshu_candidates']
