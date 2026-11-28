"""Progressive consumption of an already fetched body; no extra platform access."""
import httpx
import pytest
from test_search_workflow import Fixture, setup, body
from baoyan.modules.information_search.api import SearchResponse, SearchBlock, Source

FACT = 'Applicants must submit a research proposal.'

class ReadingFixture(Fixture):
    def __init__(self, mode):
        super().__init__()
        self.mode=mode
        self.windows=[]
    async def model(self, stage, data, choice, schema):
        result=await super().model(stage,data,choice,schema)
        if stage=='interpret':
            result['scope_patch']['goals.g1.platforms']={'value':['official'],'status':'explicit','source':data['source_turn_ref']}
        if stage=='assess':
            doc=data['documents_with_paragraph_ids'][0]
            self.windows.append([p['paragraph_id'] for p in doc['paragraphs']])
            found=next((p for p in doc['paragraphs'] if FACT in p['text']),None)
            item=result['items'][0]
            item['evidence'][0]['quote']=''
            item.update(read_priority='high',coverage='complete' if found else 'partial',satisfies_goal=bool(found) or self.mode=='sufficient',next_read_segments=[] if found else ['p40'])
            if found:
                item['evidence'][0].update(paragraph_id=found['paragraph_id'],quote=FACT)
                item['contributions'][0]['text']='Applicants must submit a research proposal.'
        return result
    async def execute(self,payload,owner,**kwargs):
        self.searches.append((owner,payload.query,payload.sources))
        if self.mode=='restricted':
            return SearchResponse(blocks=[SearchBlock(status='source_blocked',sources=[],blocked_sources=['official'],points=[])])
        text='Short verified interview material.' if self.mode=='sufficient' else '\n'.join([f'Section {i} '+('Background information. '*55) for i in range(1,40)]+[FACT])
        return SearchResponse(blocks=[SearchBlock(status='evidence',sources=[Source(platform='official',title='Interview instructions',url='https://example.edu.cn/notice',read_status='readable',read_text=text)],blocked_sources=[],points=[])])

@pytest.mark.asyncio
@pytest.mark.parametrize('mode',['valuable_tail','sufficient','restricted'])
async def test_progressive_body_window_respects_value_and_access(tmp_path,mode):
    f=ReadingFixture(mode);owner,app,runtime=setup(tmp_path,f)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        request=body();response=await client.post('/w/workflow/turns',json=request)
        assert response.status_code==200,response.text
        result=response.json()
        assert result['state']=='completed',runtime.store.turn('alice',request['task_id'],request['turn_id'])
        assert len(f.searches)==1  # Extra body assessment never re-searches a restricted platform.
        if mode=='valuable_tail':
            assert len(f.windows)==2 and 'p40' not in f.windows[0] and 'p40' in f.windows[1]
            assert FACT in result['cards'][0]['summary']
        elif mode=='sufficient':assert len(f.windows)==1
        else:assert f.windows==[] and result['cards']==[]


@pytest.mark.asyncio
async def test_progressive_window_stops_at_existing_active_budget(tmp_path,monkeypatch):
    from baoyan.modules.information_search import workflow_model
    f=ReadingFixture('valuable_tail');owner,app,runtime=setup(tmp_path,f)
    original=workflow_model.Budget.remaining
    monkeypatch.setattr(workflow_model.Budget,'remaining',lambda budget:4 if f.windows else original(budget))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        response=await client.post('/w/workflow/turns',json=body())
        assert response.json()['state']=='completed'
        assert len(f.windows)==1 and len(f.searches)==1
        assert all(FACT not in card['summary'] for card in response.json()['cards'])


@pytest.mark.asyncio
async def test_unread_segment_heading_cannot_be_used_as_body_evidence(tmp_path):
    f=ReadingFixture('valuable_tail');original=f.model
    async def fabricate(stage,data,choice,schema):
        result=await original(stage,data,choice,schema)
        if stage=='assess':
            result['items'][0]['evidence'][0].update(paragraph_id='p40',quote=FACT)
        return result
    f.model=fabricate
    owner,app,runtime=setup(tmp_path,f)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        response=await client.post('/w/workflow/turns',json=body())
        assert response.json()['state']=='failed' and response.json()['cards']==[]
        assert len(f.searches)==1 and all('p40' not in window for window in f.windows)
