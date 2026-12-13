"""In-flight guidance must stay anchored to the same displayed documents and owner."""
import json
from uuid import uuid4

import pytest
from fastapi import HTTPException

from baoyan.modules.information_search.workflow_store import WorkflowStore
from baoyan.modules.information_search.workflow_models import TurnRequest, SteerRequest


@pytest.mark.parametrize('has_display', [True,False])
def test_consecutive_steers_keep_original_visible_page(tmp_path,has_display):
    store = WorkflowStore(tmp_path/'search.sqlite')
    task = uuid4()
    original = TurnRequest(task_id=task,turn_id=uuid4(),question='第一次查找',expected_scope_version=0)
    row,_ = store.start('alice',original)
    store.write('alice',task,original.turn_id,row['claim'],'completed',dict(
        cards=[dict(doc_id='first'),dict(doc_id='second')]))
    follow = TurnRequest(task_id=task,turn_id=uuid4(),expected_scope_version=0,question='请继续',
                         displayed_turn_id=original.turn_id if has_display else None,
                         displayed_doc_ids=['second','first'] if has_display else [])
    store.start('alice',follow)
    previous=follow.turn_id
    for text in ('只查其中的老师', '第一篇里提到的老师呢？'):
        payload = SteerRequest(turn_id=uuid4(),question=text)
        with pytest.raises(HTTPException) as denied:
            store.steer('bob',task,previous,payload)
        assert denied.value.status_code==404
        row,created=store.steer('alice',task,previous,payload)
        assert created and not store.steer('alice',task,previous,payload)[1]
        request=TurnRequest.model_validate_json(row['request'])
        assert request.displayed_turn_id==follow.displayed_turn_id
        assert request.displayed_doc_ids==follow.displayed_doc_ids
        assert json.loads(row['data'])['steering_context']['original_question']=='请继续'
        previous=payload.turn_id
