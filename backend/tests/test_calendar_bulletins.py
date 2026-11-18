"""Authenticated broadcast, per-user receipts and private calendar behavior."""
import asyncio
from uuid import UUID, uuid4
from test_web import HEADERS, signup, web
from baoyan.accounts import User

B = '/web-api/notices/platform'
C = '/web-api/applications/calendar'


def admin(client, user):
    # Exercise the real authenticated user lookup, not a replacement dependency.
    from sqlalchemy import update
    async def grant():
        async with client.app.state.accounts.sessions() as session:
            await session.execute(update(User).where(User.id == UUID(user['id'])).values(is_superuser=True))
            await session.commit()
    client.portal.call(grant)


def test_platform_admin_publication_receipts_are_private_and_withdrawal_hides(web):
    client, _, _, _, accounts, user = web
    payload = {'request_id': str(uuid4()), 'title': '合成平台通知', 'content': '仅用于隔离测试。\n第二行内容。'}
    assert client.post(B, json=payload, headers=HEADERS).status_code == 403
    assert client.post(B, json={**payload, 'is_superuser': True}, headers=HEADERS).status_code in (403,422)
    admin(client, user)
    created = client.post(B, json=payload, headers=HEADERS)
    assert created.status_code == 201, created.text
    identifier = created.json()['id']
    assert client.post(B, json=payload, headers=HEADERS).json()['id'] == identifier
    assert client.post(B, json={**payload, 'content':'changed'}, headers=HEADERS).status_code == 409
    before = client.get(B, headers=HEADERS).json()
    assert before['total'] == before['unread'] == 1 and before['can_publish']
    assert client.post(f'{B}/{identifier}/read', headers=HEADERS).status_code == 204
    first = client.get(B, headers=HEADERS).json()['items'][0]['read_at']
    assert first
    client.post(f'{B}/{identifier}/read', headers=HEADERS)
    assert client.get(B, headers=HEADERS).json()['items'][0]['read_at'] == first
    assert client.get(B+'?unread_only=true', headers=HEADERS).json()['items'] == []
    assert client.delete(f'{B}/{uuid4()}', headers=HEADERS).status_code == 404
    client.post('/web-api/auth/logout', headers=HEADERS)
    signup(client, accounts, 'bulletin-second@example.com')
    other = client.get(B, headers=HEADERS).json()
    assert other['unread'] == 1 and not other['can_publish'] and other['items'][0]['read_at'] is None
    assert client.delete(f'{B}/{identifier}', headers={**HEADERS,'X-User-Id':user['id']}).status_code == 403
    # Withdrawal by the actual admin is visible to every reader.
    admin(client, client.get('/web-api/auth/me',headers=HEADERS).json())
    assert client.delete(f'{B}/{identifier}', headers=HEADERS).status_code == 204
    assert client.get(B, headers=HEADERS).json()['items'] == []
    assert client.post(f'{B}/{identifier}/read', headers=HEADERS).status_code == 404
    client.cookies.clear()
    assert client.get(B, headers=HEADERS).status_code == 401


def test_calendar_crud_idempotency_conflicts_and_owner_isolation(web):
    client, _, _, _, accounts, user = web
    assert client.get('/calendar').status_code == 200
    body = {'request_id':str(uuid4()),'day':'2027-07-01','title':'准备材料','note':'私人计划','color':'amber','done':False}
    created = client.post(C+'/marks',json=body,headers=HEADERS)
    assert created.status_code == 201, created.text
    mark = created.json(); identifier=mark['id']
    assert 'owner' not in mark and mark['revision']==1
    assert client.post(C+'/marks',json=body,headers=HEADERS).json()==mark
    assert client.post(C+'/marks',json={**body,'title':'different'},headers=HEADERS).status_code==409
    month = client.get(C+'?year=2027&month=7',headers=HEADERS).json()
    assert month['marks']==[mark] and month['events']==[]
    assert client.get(C+'?year=2027&month=6',headers=HEADERS).json()['marks']==[]
    edit={key:value for key,value in body.items() if key!='request_id'}
    edit.update(expected_revision=1,done=True,day='2027-08-01')
    updated=client.patch(f'{C}/marks/{identifier}',json=edit,headers=HEADERS)
    assert updated.status_code==200 and updated.json()['done'] and updated.json()['revision']==2
    assert client.patch(f'{C}/marks/{identifier}',json=edit,headers=HEADERS).status_code==409
    assert client.delete(f'{C}/marks/{identifier}?expected_revision=1',headers=HEADERS).status_code==409
    # Replaying create returns its original receipt, not an edited version.
    assert client.post(C+'/marks',json=body,headers=HEADERS).json()==mark
    temporary={**body,'request_id':str(uuid4()),'title':'删除测试'}
    removable=client.post(C+'/marks',json=temporary,headers=HEADERS).json()
    assert client.delete(f"{C}/marks/{removable['id']}?expected_revision=1",headers=HEADERS).status_code==204
    # Retrying an already committed create must not recreate a deleted mark.
    assert client.post(C+'/marks',json=temporary,headers=HEADERS).json()==removable
    assert client.get(C+'?year=2027&month=7',headers=HEADERS).json()['marks']==[]
    client.post('/web-api/auth/logout',headers=HEADERS)
    signup(client,accounts,'calendar-second@example.com')
    assert client.get(C+'?year=2027&month=8',headers=HEADERS).json()['marks']==[]
    assert client.patch(f'{C}/marks/{identifier}',json={**edit,'expected_revision':2},headers=HEADERS).status_code==404
    assert client.delete(f'{C}/marks/{identifier}?expected_revision=2',headers=HEADERS).status_code==404
    client.cookies.clear();assert client.get(C+'?year=2027&month=8',headers=HEADERS).status_code==401


def test_calendar_all_projects_shanghai_day_and_archived_project_exclusion(web):
    from baoyan.modules.applications.schemas import Create, ProjectData, Edit
    client,_,_,_,_,user=web
    store=client.app.state.applications
    projects=[]
    for i in range(102):
        data=ProjectData(school=f'合成大学{i}',stage='submitted',deadline='2027-06-30T16:05:00Z',interview_at='2027-07-31T16:05:00Z',follow_up_at='2027-07-20T12:00:00+08:00',offer={'confirm_by':'2027-07-25T18:00:00+08:00'})
        projects.append(store.write(user['id'],Create(request_id=uuid4(),data=data),data,[],None))
    july=client.get(C+'?year=2027&month=7',headers=HEADERS).json()
    assert len(july['events'])==306
    assert len([e for e in july['events'] if e['day']=='2027-07-01'])==102
    assert {e['kind'] for e in july['events']}=={'application','follow_up','offer'}
    august=client.get(C+'?year=2027&month=8',headers=HEADERS).json()
    assert len(august['events'])==102 and all(e['day']=='2027-08-01' for e in august['events'])
    row=projects[0];archived=row.data.model_copy(update={'archived':True})
    store.write(user['id'],Edit(request_id=uuid4(),expected_revision=1,data=archived),archived,[],None,row.id)
    assert len(client.get(C+'?year=2027&month=7',headers=HEADERS).json()['events'])==303
    assert client.get(C+'?year=2027&month=13',headers=HEADERS).status_code==422


def test_operator_can_grant_and_revoke_existing_verified_account_only(web):
    from baoyan.accounts.cli import set_platform_admin
    client,_,_,_,_,user=web
    settings=client.app.state.accounts.settings
    assert not client.get(B,headers=HEADERS).json()['can_publish']
    client.portal.call(set_platform_admin,settings,user['email'],True)
    assert client.get(B,headers=HEADERS).json()['can_publish']
    client.portal.call(set_platform_admin,settings,user['email'],False)
    assert not client.get(B,headers=HEADERS).json()['can_publish']
    import pytest
    with pytest.raises(ValueError):client.portal.call(set_platform_admin,settings,'absent@example.com',True)
