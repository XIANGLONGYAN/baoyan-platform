from uuid import uuid4
from fastapi import FastAPI, Header
from fastapi.testclient import TestClient
from baoyan.modules.applications.store import ApplicationStore
from baoyan.modules.applications.api import create_router

def test_message_import_is_confirmed_idempotent_and_private(tmp_path):
    store=ApplicationStore(tmp_path/'apps.sqlite');store.init()
    app=FastAPI()
    app.include_router(create_router(store,None,None,lambda x_owner=Header(default='alice'):x_owner))
    client=TestClient(app)
    body={'request_id':str(uuid4()),'confirmed':True,'data':{'school':'天津大学','department':'学院','program':'夏令营报名','source_url':'https://mp.weixin.qq.com/s/example'}}
    first=client.post('/web-api/applications/projects/from-message',json=body)
    assert first.status_code==200,first.text
    body['request_id']=str(uuid4());body['data']['department']='修改输入'
    body['data']['source_url'] += '?from=workbench#same-article'
    second=client.post('/web-api/applications/projects/from-message',json=body)
    assert second.json()['id']==first.json()['id']
    other=client.post('/web-api/applications/projects/from-message',json=body,headers={'x-owner':'bob'})
    assert other.json()['id']!=first.json()['id']
    assert client.get('/web-api/applications/projects/'+first.json()['id'],headers={'x-owner':'bob'}).status_code==404
    body['confirmed']=False
    assert client.post('/web-api/applications/projects/from-message',json=body).status_code==422
    del body['confirmed']
    assert client.post('/web-api/applications/projects/from-message',json=body).status_code==422
    body['confirmed']=True;body['data']['source_url']='https://example.com/news'
    assert client.post('/web-api/applications/projects/from-message',json=body).status_code==422
    body['data']['source_url']='https://mp.weixin.qq.com/mp/profile_ext'
    assert client.post('/web-api/applications/projects/from-message',json=body).status_code==422
    reopened=ApplicationStore(store.path)
    assert reopened.read('alice',first.json()['id']) is not None
