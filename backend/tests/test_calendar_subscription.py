from uuid import uuid4
from test_web import HEADERS, signup, web


def test_private_subscription_refresh_scope_and_revocation(web):
    client, _, _, _, accounts, user = web
    base = '/web-api/applications'
    settings = base + '/calendar/subscription'
    def post(path, body):
        result = client.post(path, headers=HEADERS, json=body)
        assert result.is_success, result.text
        return result.json()
    project = post(base + '/projects', {'request_id':str(uuid4()), 'data':{
        'school':'合成大学','deadline':'2027-07-10T09:30:00+08:00','notes':'私有备注'}})
    post(base + '/tasks', {'request_id':str(uuid4()),'data':{'title':'准备复印件','due_day':'2027-07-08'}})
    post(base + '/calendar/marks', {'request_id':str(uuid4()),'day':'2027-07-09','title':'面试彩排','note':'隐藏的备注'})
    assert client.get(settings, headers=HEADERS).json() is None
    link = post(settings, {})['path']
    feed = client.get(link)
    assert feed.status_code == 200 and 'text/calendar' in feed.headers['content-type']
    assert 'DTSTART:20270710T013000Z' in feed.text and '私有备注' not in feed.text
    uid = next(line for line in feed.text.splitlines() if line.startswith('UID:'))
    assert '面试彩排' not in feed.text and '准备复印件' not in feed.text
    for tasks, marks in [(True,False),(False,True),(True,True)]:
        assert post(settings, {'include_tasks':tasks,'include_marks':marks})['path'] == link
        text = client.get(link).text
        assert ('DTSTART;VALUE=DATE:20270708' in text) == tasks
        assert ('面试彩排' in text) == marks and '隐藏的备注' not in text
    body = {'request_id':str(uuid4()),'expected_revision':1,'data':{**project['data'],'deadline':'2027-07-11T12:00:00+08:00'}}
    updated = client.patch(base+'/projects/'+project['id'],json=body,headers=HEADERS)
    assert updated.is_success, updated.text
    feed = client.get(link).text
    assert uid in feed and 'DTSTART:20270711T040000Z' in feed and '20270710T013000Z' not in feed
    client.post('/web-api/auth/logout',headers=HEADERS)
    assert client.get(link).status_code == 200
    assert client.get(settings,headers=HEADERS).status_code == 401
    signup(client,accounts,'second-sub@example.com')
    other = post(settings,{})['path']
    assert uid not in client.get(other).text
    assert client.post(settings+'/revoke',headers=HEADERS).status_code == 204
    assert client.get(other).status_code == 404 and client.get(link).status_code == 200
    assert post(settings,{})['path'] != other
