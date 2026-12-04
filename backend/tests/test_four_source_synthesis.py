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
    'xiaohongshu': ('https://www.xiaohongshu.com/explore/fixture', '点点转述有申请者在组会上先做英文自我介绍。'),
}
@pytest.mark.asyncio
@pytest.mark.parametrize('scenario',['initial','after_login','model_failure'])
async def test_distinct_source_evidence_survives_every_path(tmp_path,monkeypatch,scenario):
    monkeypatch.setenv('EXPERIENCE_XHS_SEARCH_MODE','diandian')
    fixture=Fixture()
    async def retrieve(payload,owner,**kwargs):
        platform=payload.sources[0]
        assert platform!='xiaohongshu'
        url, fact=FACTS[platform]
        source=Source(platform=platform,title=platform,url=url,read_status='readable',read_text=fact,excerpt=fact)
        return SearchResponse(blocks=[SearchBlock(status='evidence',sources=[source],blocked_sources=[],points=[])])
    fixture.execute=retrieve
    _,app,runtime=setup(tmp_path,fixture)
    async def diandian(owner,task,turn,question,*,store,retry=False):
        if scenario=='after_login' and not retry:
            return {'status':'unavailable','reason':'DIANDIAN_LOGIN_REQUIRED'}
        url,text=FACTS['xiaohongshu']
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
            assert {'official','zhihu','wechat'} <= {m['platform'] for m in materials}
            if scenario=='model_failure':
                return {'answer_blocks':[]}
            texts=[];refs=[]
            for m in materials:
                if 'answer' in m:
                    texts.append(m['answer']);refs.extend(m['references'])
                else:
                    texts.append(m['contributions'][0]['text'])
                    refs.append(dict(doc_id=m['doc_id'],evidence_id=m['evidence'][0]['evidence_id']))
            return {'answer_blocks':[dict(goal_id='g1',text=' '.join(texts),citations=refs)]}
        return await fixture.model(stage,d,choice,schema)
    runtime.runner=runner
    req=body(question='请综合官网、公众号、知乎、小红书，整理学院申请信息并附原文。')
    path=f"/w/workflow/tasks/{req['task_id']}/turns/{req['turn_id']}"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
        v=(await c.post('/w/workflow/turns',json=req)).json()
        assert v['state']=='completed'
        if scenario=='after_login':
            assert FACTS['xiaohongshu'][1] not in ''.join(b['text'] for b in v['answer_blocks'])
            v=(await c.post(path+'/diandian/retry')).json()
        assert v['answer_blocks']==(await c.get(path)).json()['answer_blocks']
        for url,fact in FACTS.values():
            assert any(fact in b['text'] and url in [x['url'] for x in b['citations']] for b in v['answer_blocks']), (scenario,fact,v['answer_blocks'])
