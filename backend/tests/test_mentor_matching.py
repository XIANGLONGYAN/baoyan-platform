"""The public mentor gateway owns user authorization and never returns Node credentials."""
from uuid import uuid4

from test_web import HEADERS, signup, web
from test_profile_intake import submission
from baoyan.modules.mentor_matching.api import Gateway

BASE="/web-api/mentor-matching"


def test_mentor_start_uses_saved_profile_and_hides_runtime_token(web,monkeypatch):
    client,*_=web
    saved=client.post("/web-api/profile-intake/confirm",headers=HEADERS,json=submission()).json()
    calls=[]
    node_id=str(uuid4())
    def call(self,action,body):
        calls.append((action,body))
        if action=="start":
            assert body["profile"]["student_profile"]["background"]["school"]=="合成测试大学"
            assert body["submission_id"]==saved["submission_id"]
            return {"id":node_id,"token":"synthetic-private-runtime-token","duplicate":False}
        if action=="run":return {"id":node_id,"status":"complete","trace":[],"report":{"candidates":[]}}
        if action=="chat-history":return {"messages":[],"total_tokens":0,"billing_enabled":False}
        return {"id":node_id}
    monkeypatch.setattr(Gateway,"call",call)
    started=client.post(BASE+"/start",headers=HEADERS,json={"profile_revision":1})
    assert started.status_code==200,started.text
    assert "token" not in started.text
    public_id=started.json()["id"]
    reopened=client.post(BASE+"/start",headers=HEADERS,json={"profile_revision":1})
    assert reopened.json()=={"id":public_id,"profile_revision":1,"duplicate":True}
    assert len(calls)==1
    assert public_id!=node_id
    response=client.get(BASE+"/runs/"+public_id,headers=HEADERS)
    assert response.status_code==200 and response.json()["id"]==public_id
    assert "synthetic-private-runtime-token" not in response.text
    assert calls[-1][1]["token"]=="synthetic-private-runtime-token"
    assert client.get(BASE+"/runs/"+public_id+"/chat",headers=HEADERS).json()["messages"]==[]
    assert client.post(BASE+"/start",headers=HEADERS,json={"profile_revision":1,"profile":{}}).status_code==422


def test_mentor_runs_remain_account_scoped(web,monkeypatch):
    client,_,_,_,directory,_=web
    client.post("/web-api/profile-intake/confirm",headers=HEADERS,json=submission())
    node_id=str(uuid4())
    monkeypatch.setattr(Gateway,"call",lambda self,action,body:{"id":node_id,"token":"private-runtime-token","duplicate":False})
    public_id=client.post(BASE+"/start",headers=HEADERS,json={"profile_revision":1}).json()["id"]
    client.post("/web-api/auth/logout",headers=HEADERS)
    signup(client,directory,"mentor-other@example.com")
    assert client.get(BASE+"/runs/"+public_id,headers=HEADERS).status_code==404
    assert client.post(BASE+"/runs/"+public_id+"/retry",headers=HEADERS,json={}).status_code==404
    assert client.post(BASE+"/start",headers=HEADERS,json={"profile_revision":1}).status_code==404


def test_mentor_requires_session_and_refuses_unknown_actions(web):
    client,*_=web
    client.cookies.clear()
    assert client.post(BASE+"/start",headers=HEADERS,json={"profile_revision":1}).status_code==401
    assert client.get(BASE+"/config",headers=HEADERS).status_code==401
