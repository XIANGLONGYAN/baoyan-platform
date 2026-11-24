from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from fastapi import FastAPI
from fastapi.testclient import TestClient
from uuid import uuid4

from test_web import HEADERS, web, signup
from baoyan.jobs import build_queue
from baoyan.modules.interview import video
from baoyan.modules.interview.schemas import Start
from baoyan.modules.interview.store import InterviewStore
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.model_api import ModelError

URL = '/web-api/interview/video/follow-up'


def body():
    return dict(session_id=str(uuid4()), request_id=str(uuid4()), attempt=1, focus='数据质量', track='research',
                turns=[{'question':'你负责什么？', 'answer':'我负责清洗数据。'}])


def broker(client):
    path = client.app.state.interviews.path
    return build_queue(Settings(path.parent, 'synthetic-queue-test-token'))[0]


def fill_text(store, n):
    for i in range(n):
        store.create(str(uuid4()), Start(request_id=uuid4(), profile_revision=1), {})


def test_full_text_queue_refuses_video(web):
    client = web[0]
    fill_text(client.app.state.interviews, 20)
    response = client.post(URL, json=body(), headers=HEADERS)
    assert response.status_code == 429
    assert response.json()['detail']['code'] == 'INTERVIEW_LIMIT_REACHED'
    assert broker(client).dequeue() is None


def test_two_instances_compete_for_last_shared_slot(tmp_path):
    path = tmp_path/'interviews.sqlite3'
    first = InterviewStore(path)
    first.init()
    fill_text(first, 19)
    gate = Barrier(2)
    enqueued = []
    clients = []
    for _ in range(2):
        app = FastAPI()
        app.include_router(video.create_router(InterviewStore(path), lambda: 'video-user', enqueued.append))
        clients.append(TestClient(app))
    def submit(client):
        gate.wait()
        return client.post('/video/follow-up', json=body()).status_code
    try:
        with ThreadPoolExecutor(2) as workers:
            assert sorted(workers.map(submit, clients)) == [202, 429]
        assert len(enqueued) == 1
    finally:
        for client in clients:
            client.close()
    assert len(first.queued_ids()) == 20


def test_video_receipt_lost_reply_and_worker_redelivery(web, monkeypatch):
    client, _, _, _, accounts, _ = web
    queue = broker(client)
    calls = []
    async def model(payload):
        calls.append(payload)
        return video.SpokenQuestion(question='你如何验证清洗结果？')
    monkeypatch.setattr(video, 'generate', model)
    payload = body()
    post = lambda data: client.post(URL, json=data, headers=HEADERS)
    receipt = post(payload).json()
    assert receipt['status'] == 'queued' and not calls
    assert post(payload).json() == receipt
    task = queue.dequeue()
    assert task is not None and queue.dequeue() is None
    queue.execute(task)
    queue.execute(task)
    done = post(payload).json()
    assert done == client.get(URL+'/'+receipt['id'], headers=HEADERS).json()
    assert done['status'] == 'done' and done['question'] == '你如何验证清洗结果？'
    assert post({**payload,'request_id':str(uuid4())}).json() == done
    assert post({**payload,'focus':'changed'}).status_code == 409
    assert len(calls) == 1 and queue.dequeue() is None
    payload2 = {**payload,'request_id':str(uuid4()),'turns':[*payload['turns'],{'question':done['question'],'answer':'比较缺失率'}]}
    assert post(payload2).json()['status'] == 'queued'
    queue.execute(queue.dequeue())
    assert len(calls) == 2 and calls[-1]['turns'] == payload2['turns']
    client.post('/web-api/auth/logout', headers=HEADERS)
    assert client.get(URL+'/'+receipt['id'],headers=HEADERS).status_code == 401
    signup(client, accounts, 'other-video@example.com')
    assert client.get(URL+'/'+receipt['id'],headers=HEADERS).status_code == 404
    assert post(payload).json()['id'] != done['id']


def test_persistent_attempt_budget_and_conflicting_payload(web, monkeypatch):
    client = web[0]
    queue = broker(client)
    calls = []
    async def fail(payload):
        calls.append(payload)
        raise ModelError('MODEL_UNAVAILABLE')
    monkeypatch.setattr(video, 'generate', fail)
    payload = body()
    for attempt in (1, 2, 3):
        payload.update(attempt=attempt, request_id=str(uuid4()))
        receipt = client.post(URL,json=payload,headers=HEADERS).json()
        assert receipt['status'] == 'queued' and receipt['attempt'] == attempt
        queue.execute(queue.dequeue())
        failed = client.post(URL,json=payload,headers=HEADERS).json()
        assert failed['status'] == 'failed' and failed['error'] == 'MODEL_UNAVAILABLE'
        reopened = InterviewStore(client.app.state.interviews.path)
        assert reopened.video_receipt(web[-1]['id'],receipt['id']) == failed
        assert client.post(URL,json={**payload,'request_id':str(uuid4()),'focus':'换内容'},headers=HEADERS).status_code == 409
    assert client.post(URL,json={**payload,'attempt':4,'request_id':str(uuid4())},headers=HEADERS).status_code == 422
    assert client.post(URL,json={**payload,'request_id':str(uuid4()),'attempt':1},headers=HEADERS).json()['status'] == 'failed'
    assert len(calls) == 3 and queue.dequeue() is None


def test_restart_preserves_running_attempt_and_recovered_budget(tmp_path):
    from baoyan.modules.interview.service import execute
    path = tmp_path/'state.db'
    store = InterviewStore(path)
    store.init()
    owner = 'fixture'
    store.create(owner, Start(request_id=uuid4(),profile_revision=1), {})
    payload = body()
    command, _ = store.submit_video(owner,video.FollowUpRequest(**payload))
    # The same owner already has one text command and one video command.
    from pytest import raises
    from baoyan.modules.interview.store import Conflict
    with raises(Conflict,match='INTERVIEW_LIMIT_REACHED'):
        store.submit_video(owner,video.FollowUpRequest(**body()))
    assert store.claim(command)
    store.fail_video_dispatch(command)
    assert store.video_receipt(owner,command)['status'] == 'running'
    reopened = InterviewStore(path)
    assert reopened.recover() == 1
    execute(command,reopened)
    assert reopened.video_receipt(owner,command)['error'] == 'INTERVIEW_INTERRUPTED'
    payload.update(attempt=2,request_id=str(uuid4()))
    retry, queued = reopened.submit_video(owner,video.FollowUpRequest(**payload))
    assert queued and reopened.video_receipt(owner,retry)['attempt'] == 2
