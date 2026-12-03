"""Cookie identity bridge preserves independent MCP and revocable group scope."""
import json
import pytest

from test_web import HEADERS, signup, web
from baoyan.modules.message_sources.inbox import database, deliver

BASE = '/web-api/information-messages'


def test_cookie_identity_text_subscription_and_reads_survive_relogin(web, monkeypatch):
    client, _, _, _, accounts, user = web
    monkeypatch.setenv('BAOYAN_MESSAGE_USER','unrelated-stdio-owner')
    assert client.post(BASE+'/imports/text',headers=HEADERS,json={'text':'夏令营'}).json()['reason'] == 'no_subscription'
    assert client.put(BASE+'/subscriptions',headers=HEADERS,json={'source':'wechat','keywords':['夏令营','报名']}).status_code == 200
    # Not all keywords match. No alert and no automatic retrospective matching.
    assert client.post(BASE+'/imports/text',headers=HEADERS,json={'text':'夏令营消息'}).json()['reason'] == 'no_match'
    body={'text':'【合成转入】夏令营报名截至六月，请本人核对。'}
    assert client.post(BASE+'/imports/text',headers=HEADERS,json=body).json()['created'] == 1
    assert client.post(BASE+'/imports/text',headers=HEADERS,json=body).json()['reason'] == 'duplicate'
    alerts=client.get(BASE+'/alerts',headers=HEADERS).json()
    assert alerts['unread']==1 and alerts['total']==1
    identifier=alerts['items'][0]['id']
    assert client.post(BASE+f'/alerts/{identifier}/read',headers=HEADERS).status_code==204
    first_read=client.get(BASE+'/alerts',headers=HEADERS).json()['items'][0]['read_at']
    assert client.post(BASE+f'/alerts/{identifier}/read',headers=HEADERS).status_code==204
    assert client.get(BASE+'/alerts?unread_only=true',headers=HEADERS).json()['total']==0
    assert client.get(BASE+'/alerts',headers=HEADERS).json()['items'][0]['read_at']==first_read
    import os
    assert os.environ['BAOYAN_MESSAGE_USER']=='unrelated-stdio-owner'
    client.post('/web-api/auth/logout',headers=HEADERS)
    assert client.get(BASE+'/alerts',headers=HEADERS).status_code==401
    signup(client,accounts,'message-other@example.com')
    assert client.get(BASE+'/alerts',headers=HEADERS).json()['total']==0
    assert client.post(BASE+f'/alerts/{identifier}/read',headers=HEADERS).status_code==404
    assert client.put(BASE+'/subscriptions',headers=HEADERS,json={'source':'wechat','keywords':['报名'],'owner':user['id']}).status_code==422


def test_qq_retirement_preserves_rows_and_disables_all_message_endpoints(web, monkeypatch):
    client, _, _, _, accounts, user = web
    path = client.app.state.message_path
    group = 'qq:sandbox-g'
    monkeypatch.setenv('BAOYAN_QQ_GROUPS', json.dumps({user['id']: ['sandbox-g']}))
    monkeypatch.setenv('BAOYAN_QQ_PILOT_GROUPS', '{"sandbox-g":"Sandbox"}')
    monkeypatch.setenv('BAOYAN_QQ_APP_ID', 'previous-app')
    monkeypatch.setenv('BAOYAN_QQ_SECRET', 'previous-secret')
    with database(path) as db:
        identifier = db.execute(
            "INSERT INTO alerts(owner,source,event,content) VALUES(?,?,?,?)",
            (user['id'], group, 'old', 'private historical notice'),
        ).lastrowid
        db.execute("INSERT INTO subscriptions VALUES(?,?,?)", (user['id'], group, '["notice"]'))
        db.execute("""CREATE TABLE qq_bindings (
            owner TEXT, group_id TEXT, member TEXT, paused INTEGER, tested_at INTEGER,
            PRIMARY KEY(owner,group_id))""")
        db.execute("INSERT INTO qq_bindings VALUES(?,?,?,0,NULL)", (user['id'], 'sandbox-g', 'member'))
    archived = f'/alerts/{identifier}'
    assert client.get(BASE+'/sources', headers=HEADERS).json()['available'] == ['wechat']
    assert client.get(BASE+'/alerts', headers=HEADERS).json()['total'] == 0
    assert client.get(BASE+archived, headers=HEADERS).status_code == 404
    assert client.post(BASE+archived+'/read', headers=HEADERS).status_code == 404
    assert client.put(BASE+'/subscriptions', headers=HEADERS, json={'source': group, 'keywords': ['notice']}).status_code == 422
    assert client.delete(BASE+'/subscriptions', headers=HEADERS, params={'source': group}).status_code == 422
    for method, route in [('GET', '/qq/connections'), ('PUT', '/qq-monitoring'),
                          ('POST', '/qq/connections/sandbox-g/challenge'), ('PUT', '/qq/connections/sandbox-g')]:
        assert client.request(method, BASE+route, headers=HEADERS).status_code == 404
    assert client.post('/qq/events', json={'op': 13}).status_code == 404
    assert deliver(group, 'new', 'notice', path=path) == 0
    client.post('/web-api/auth/logout', headers=HEADERS)
    signup(client, accounts, 'qq-retirement-other@example.com')
    assert client.get(BASE+archived, headers=HEADERS).status_code == 404
    with database(path) as db:
        assert [tuple(row) for row in db.execute('SELECT event,content FROM alerts')] == [('old', 'private historical notice')]
        assert [row[0] for row in db.execute('SELECT source FROM subscriptions')] == [group]
        assert [tuple(row) for row in db.execute('SELECT owner,group_id,member FROM qq_bindings')] == [
            (user['id'], 'sandbox-g', 'member'),
        ]
        assert db.execute('SELECT count(*) FROM alert_reads').fetchone()[0] == 0


def test_article_bridge_matches_own_subscription_and_rejects_other_hosts(web,monkeypatch):
    client,*_=web
    from baoyan.modules.message_sources import wechat
    calls=[]
    def fetch(url, domains, *, max_bytes, check_redirect):
        calls.append(url)
        return url, 'text/html', '<h1 id="activity-name">合成招生</h1><div id="js_content">报名截止六月。<script>不执行</script></div>'.encode()
    monkeypatch.setattr(wechat,'download',fetch)
    client.put(BASE+'/subscriptions',headers=HEADERS,json={'source':'wechat','keywords':['招生','报名']})
    bad=client.post(BASE+'/imports/article',headers=HEADERS,json={'url':'https://mp.weixin.qq.com.evil.invalid/s/a'})
    assert bad.status_code==422 and calls==[]
    body={'url':'https://mp.weixin.qq.com/s/synthetic'}
    first=client.post(BASE+'/imports/article',headers=HEADERS,json=body)
    assert first.status_code==200, first.text
    assert first.json()['created']==1 and '截止' in first.json()['deadline_excerpts'][0]
    assert client.post(BASE+'/imports/article',headers=HEADERS,json=body).json()['created']==0


def test_text_import_retains_optional_wechat_article_link_without_fetching(web, monkeypatch):
    client, _, _, _, accounts, _ = web
    from baoyan.modules.message_sources import wechat

    def unexpected_fetch(*args, **options):
        raise AssertionError('A user-supplied excerpt does not require a network request.')

    monkeypatch.setattr(wechat, 'download', unexpected_fetch)
    client.put(BASE+'/subscriptions', headers=HEADERS, json={'source':'wechat', 'keywords':['夏令营']})
    url = 'https://mp.weixin.qq.com/s/linked-article'
    payload = {'text':'夏令营开始报名。', 'url':url+'#fragment'}
    denied = client.post(BASE+'/imports/text', headers=HEADERS, json={**payload, 'url':'https://mp.weixin.qq.com.invalid/s/a'})
    assert denied.status_code == 422
    response = client.post(BASE+'/imports/text', headers=HEADERS, json=payload)
    assert response.status_code == 200
    assert response.json()['created'] == 1 and response.json()['url'] == url
    assert response.json()['provenance'] == 'user_text'
    assert client.post(BASE+'/imports/text', headers=HEADERS, json={**payload, 'url':url}).json()['created'] == 0
    alert = client.get(BASE+'/alerts', headers=HEADERS).json()['items'][0]
    assert alert['content'] == payload['text'] and alert['url'] == url

    client.post('/web-api/auth/logout', headers=HEADERS)
    signup(client, accounts, 'other-source-owner@example.com')
    assert client.get(BASE+'/alerts', headers=HEADERS).json()['total'] == 0


@pytest.mark.parametrize('manual_first', [True, False])
def test_linked_text_and_article_read_keep_separate_provenance(web, monkeypatch, manual_first):
    client, *_ = web
    from baoyan.modules.message_sources import wechat

    url = 'https://mp.weixin.qq.com/s/linked-article'
    read_calls = []

    def read_article(link):
        read_calls.append(link)
        return {'url': link, 'title': '夏令营公告', 'text': '经读取的文章正文。', 'deadline_excerpts': []}

    monkeypatch.setattr(wechat, 'read_article', read_article)
    client.put(BASE+'/subscriptions', headers=HEADERS, json={'source':'wechat', 'keywords':['夏令营']})
    article = ('article', {'url':url}, 'article')
    paste = ('text', {'text':'手工转入夏令营摘要。', 'url':url}, 'user_text')
    for endpoint, body, provenance in (paste, article) if manual_first else (article, paste):
        count = len(read_calls)
        response = client.post(BASE+'/imports/'+endpoint, headers=HEADERS, json=body)
        assert response.json()['created'] == 1 and response.json()['provenance'] == provenance
        assert len(read_calls) == count + (endpoint == 'article')
        assert client.post(BASE+'/imports/'+endpoint, headers=HEADERS, json=body).json()['created'] == 0
    alternate = client.post(BASE+'/imports/text', headers=HEADERS, json={**paste[1], 'text':'不同的夏令营摘要。'})
    assert alternate.json()['created'] == 1

    alerts = client.get(BASE+'/alerts', headers=HEADERS).json()['items']
    assert all(alert['url'] == url for alert in alerts)
    assert sorted(alert['provenance'] for alert in alerts) == ['article', 'user_text', 'user_text']
    assert any(alert['provenance'] == 'article' and '经读取的文章正文' in alert['content'] for alert in alerts)


def test_unsubscribe_and_pagination_are_private(web):
    client,*_=web
    client.put(BASE+'/subscriptions',headers=HEADERS,json={'source':'wechat','keywords':['报名']})
    for i in range(22):
        client.post(BASE+'/imports/text',headers=HEADERS,json={'text':f'报名 合成{i}'})
    first=client.get(BASE+'/alerts',headers=HEADERS).json()
    second=client.get(BASE+'/alerts?offset=20&limit=20',headers=HEADERS).json()
    assert first['total']==22 and len(first['items'])==20 and len(second['items'])==2
    assert first['items'][0]['id']>second['items'][0]['id']
    assert client.delete(BASE+'/subscriptions?source=wechat',headers=HEADERS).status_code==204
    assert client.post(BASE+'/imports/text',headers=HEADERS,json={'text':'报名 新输入不提醒'}).json()['created']==0
    assert client.get(BASE+'/alerts',headers=HEADERS).json()['total']==22


def test_unicode_text_import_respects_character_and_browser_byte_limits(web):
    client,*_=web
    client.put(BASE+'/subscriptions',headers=HEADERS,json={'source':'wechat','keywords':['报名']})
    payload={'text':'报名'+('合成'*14999)}
    response=client.post(BASE+'/imports/text',headers=HEADERS,json=payload)
    assert response.status_code==200 and response.json()['created']==1
    assert client.post(BASE+'/imports/text',headers=HEADERS,json={'text':'合'*50001}).status_code==422


def test_manual_wechat_import_reports_platform_verification(web, monkeypatch):
    from baoyan.modules.message_sources import wechat
    from baoyan.web_sources import WebError
    def verification(*args, **kwargs):
        raise WebError('VERIFICATION_REQUIRED')
    monkeypatch.setattr(wechat, 'read_article', verification)
    client, *_ = web
    response = client.post(BASE+'/imports/article', headers=HEADERS,json={'url':'https://mp.weixin.qq.com/s/fixture'})
    assert response.status_code == 422 and response.json()['detail']['code'] == 'VERIFICATION_REQUIRED'
