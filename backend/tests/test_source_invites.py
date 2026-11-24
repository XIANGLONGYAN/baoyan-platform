import pytest
from fastapi import FastAPI, Header
from fastapi.testclient import TestClient
from baoyan.modules.information_search.api import Invitation, Source
from baoyan.modules.information_search.follows import Store
from baoyan.modules.information_search.invites import Invitations
from baoyan.modules.information_search.official import notice_invitation
from baoyan.modules.official_notices import following
from baoyan.modules.official_notices.store import NoticeStore


def test_invitation_owner_bound_explicit_idempotent(tmp_path, monkeypatch):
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
    other = Source(platform='wechat', title='转载报名通知', url='https://mp.weixin.qq.com/s/example',
                   read_status='readable', invitation=Invitation(kind='wechat',label='非官方资讯',account='Abcdefgh'))
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS','["Abcdefgh"]')
    invites.prepare('one',[first,other])
    assert not following.read(notices,'one')['targets'] and not follows.list('one')
    for source in [first, other]:
        path = '/source-invitations/'+source.invitation.id+'/confirm'
        assert client.post(path,headers={'user':'two'}).status_code==404
        for _ in range(2): assert client.post(path,headers={'user':'one'}).status_code==204
    state=following.read(notices,'one')
    entry, = state['targets']
    assert state['revision']==1 and entry['school']=='上海交通大学' and entry['department']=='机械与动力工程学院'
    assert entry['source_url']=='' and state['enabled']
    source,=follows.list('one')
    assert source['enabled'] and source['label']=='非官方资讯'
    invites.prepare('one',[first,other])
    assert all(s.invitation.subscribed for s in (first,other))
    assert not following.read(notices,'two')['targets'] and not follows.list('two')


def test_school_name_in_article_does_not_establish_issuer():
    page={'url':'https://elsewhere.edu.cn/notice/1','text':'上海交通大学机械与动力工程学院'}
    assert notice_invitation(page, [], '上海交通大学', '机械与动力工程学院') is None

@pytest.mark.asyncio
async def test_partial_other_publisher_does_not_pause_verified_account(monkeypatch):
    from baoyan.modules.information_search import follow_runner
    from baoyan.modules.message_sources.wechat_search import WeChatHit, WeChatResults
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS','["Abcdefgh"]')
    blocked=WeChatHit(title='其他未知作者',url='https://mp.weixin.qq.com/s/other',read_status='verification_required')
    own=WeChatHit(title='申请通知',url='https://mp.weixin.qq.com/s/ours',bucket='selected',
                  follow_account='biz:Abcdefgh',read_status='readable')
    unrelated=own.model_copy(update={'follow_account':'biz:Other001','url':'https://mp.weixin.qq.com/s/theirs'})
    items=[own,unrelated,blocked]
    async def search(_):
        return WeChatResults(items=items)
    monkeypatch.setattr(follow_runner,'search_wechat',search)
    follow={'platform':'wechat','label':'示例资讯','criteria':{'publisher_id':'Abcdefgh'}}
    evidence,error=await follow_runner.collect(follow, task_store=None,xhs_enabled=False)
    assert [item[2] for item in evidence] == [own.url] and error is None
    items.remove(own)
    evidence,error=await follow_runner.collect(follow, task_store=None,xhs_enabled=False)
    assert not evidence and error=='FOLLOW_TEMPORARILY_UNAVAILABLE'
