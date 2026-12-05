import json
import pytest

from baoyan.modules.information_search import mentor_answer, workflow_model
from baoyan.modules.information_search.workflow_store import WorkflowStore


@pytest.mark.asyncio
async def test_selected_history_uses_deepseek_and_keeps_source_and_input(tmp_path, monkeypatch):
    store = WorkflowStore(tmp_path / 'turn.db')
    original = [{'text': '以下内容来自点点。甲研究化学。', 'citations': [{'url': 'https://example.edu.cn/faculty', 'label': '原文'}]}]
    request = json.dumps({'question': '导师推荐'})
    data = json.dumps({'answer_blocks': original, 'diandian_reports': [{'answer': '原始回答'}]})
    with store.db() as db:
        for owner in ['me', 'other']:
            db.execute("INSERT INTO search_turns(owner,task,id,request,state,data) VALUES(?,?,?,?,'completed',?)",
                       (owner, 't', 'r', request, data))
    async def call(stage, payload, choice, schema, *, prompt_override):
        assert choice == 'deepseek-flash' and stage == 'compose'
        assert '甲研究化学' in payload['answers'][0]['text'] and '首句' in prompt_override
        return {'texts': ['甲研究化学。']}
    monkeypatch.setattr(workflow_model, 'model_json', call)
    assert await mentor_answer.revise_saved(store, 'me', 't', 'r') == 'revised'
    assert await mentor_answer.revise_saved(store, 'me', 't', 'r') == 'already_revised'
    row = store.turn('me', 't', 'r')
    updated = json.loads(row['data'])
    assert updated['answer_blocks'][0]['citations'] == original[0]['citations']
    assert updated['mentor_answer_before_revision'] == original and row['request'] == request
    assert updated['diandian_reports'] == [{'answer': '原始回答'}]
    assert store.turn('other', 't', 'r')['data'] == data
