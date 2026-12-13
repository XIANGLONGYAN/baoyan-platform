"""A repeated follow-up may reuse the narrowed turn, not a superseded goal."""
import httpx
import pytest

from test_search_workflow import Fixture, Source, SearchBlock, SearchResponse, body, setup


@pytest.mark.asyncio
@pytest.mark.parametrize('field,original,new', [
    ('direction', 'AI for Science', 'AI + 电化学'),
    ('department', '材料学院', '能源学院'),
    ('school', '示例大学', '示例理工大学'),
])
async def test_repeated_followup_does_not_revive_a_previous_institution_or_direction(tmp_path, field, original, new):
    fixture = Fixture()
    fixture.cache_sufficient = True
    calls = []

    async def retrieve(payload, owner, **kwargs):
        calls.append(payload.query)
        label = original if len(calls) == 1 else new
        docs = [Source(platform='official', title=label, url=f'https://example.edu.cn/{len(calls)}',
                       read_status='readable', read_text=label+'教师简介。')]
        return SearchResponse(blocks=[SearchBlock(status='evidence', sources=docs, points=[], blocked_sources=[])])

    async def runner(stage, data, choice, schema):
        output = await fixture.model(stage, data, choice, schema)
        if stage == 'interpret':
            fields = {'platforms':['official'], 'school':'示例大学','department':'材料学院',
                      'content':'导师推荐','direction':'AI for Science'}
            if field == 'school':
                fields.pop('department')
            fields[field] = new if data['mode']=='followup' else original
            for key,value in fields.items():
                output['scope_patch']['goals.g1.'+key] = dict(
                    value=value, status='explicit', source='turn:' + data['turn_id'])
        if stage == 'queries':
            output['queries'][0]['query'] = '示例 教师查询'
        return output

    fixture.execute = retrieve
    _, app, runtime = setup(tmp_path, fixture)
    runtime.runner = runner
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        first = body(question='示例大学 AI for Science相关导师推荐' if field=='school' else '示例大学材料学院 AI for Science相关导师推荐')
        initial = (await client.post('/w/workflow/turns', json=first)).json()
        assert [c['title'] for c in initial['cards']] == [original]
        question = '有没有'+new+'相关的导师？'
        second = body(first['task_id'], initial['scope_version'], question)
        narrowed = (await client.post('/w/workflow/turns', json=second)).json()
        assert [c['title'] for c in narrowed['cards']] == [new]
        third = body(first['task_id'], narrowed['scope_version'], question)
        repeated = (await client.post('/w/workflow/turns', json=third)).json()
    assert [c['title'] for c in repeated['cards']] == [new]
    assert len(calls) == 2
