import json
from baoyan.modules.information_search import topic
from fastapi import FastAPI, Header
from fastapi.testclient import TestClient
from baoyan.modules.information_search.api import Invitation, Source
from baoyan.modules.information_search.follows import Store
from baoyan.modules.information_search.invites import Invitations
from baoyan.modules.information_search.official import notice_invitation
from baoyan.modules.official_notices import following
from baoyan.modules.official_notices.store import NoticeStore


def test_invitation_owner_bound_explicit_idempotent(tmp_path):
    notices = NoticeStore(tmp_path/'notices.db')
    notices.init()
    follows = Store(tmp_path/'follows.db')
    invites = Invitations(follows, notices)
    api = FastAPI()
    api.include_router(invites.router(lambda user=Header(...): user))
    client = TestClient(api)
    first = Source(platform='official', title='报名通知', url='https://me.sjtu.edu.cn/YanJS/mainnotice/7524.html',
                   read_status='readable')
    first.invitation = Invitation(**notice_invitation({'url': first.url}, [], '', ''))
    invites.prepare('one',[first])
    assert not following.read(notices,'one')['targets']
    # Old notice invitations could come from a university social account or a website.
    legacy = first.invitation.model_dump(exclude={'id','subscribed'})
    for account in ['one', 'two']:
        with follows.database() as db:
            db.execute('INSERT INTO source_invitations VALUES(?,?,?)', (account,'legacy',json.dumps(legacy)))
    assert client.post('/source-invitations/legacy/confirm',headers={'user':'one'}).status_code == 409
    assert not following.read(notices,'one')['targets']
    path = '/source-invitations/'+first.invitation.id+'/confirm'
    assert client.post(path,headers={'user':'two'}).status_code==404
    for _ in range(2): assert client.post(path,headers={'user':'one'}).status_code==204
    state=following.read(notices,'one')
    entry, = state['targets']
    assert state['revision']==1 and entry['school']=='上海交通大学' and entry['department']=='机械与动力工程学院'
    assert entry['source_url']=='' and state['enabled']
    invites.prepare('one',[first])
    assert first.invitation.subscribed
    assert client.post('/source-invitations/legacy/confirm',headers={'user':'one'}).status_code == 409
    assert following.read(notices,'one') == state
    assert not following.read(notices,'two')['targets'] and not follows.list('two')


def test_school_name_in_article_does_not_establish_issuer():
    page={'url':'https://elsewhere.edu.cn/notice/1','text':'上海交通大学机械与动力工程学院'}
    assert notice_invitation(page, [], '上海交通大学', '机械与动力工程学院') is None


def test_combined_version_cached_articles_keep_content_without_invites(tmp_path):
    path = tmp_path/'cache.db'
    with topic.database(path) as db:
        for kind in ('wechat','notice'):
            url = 'https://mp.weixin.qq.com/s/'+kind
            article = dict(platform='wechat',title='夏令营',url=url,read_status='readable',
                           invitation=dict(kind=kind,label='旧邀请'))
            db.execute('INSERT INTO pages VALUES(?,?,?,?,?,?)',
                       ('one','wechat','夏令营',url,json.dumps(article),1))
    plan = topic.plan(path,'one','夏令营',['wechat'],False,False,None)
    assert len(plan.cached) == 2
    assert all(hit.source.title == '夏令营' and hit.source.invitation is None for hit in plan.cached)
