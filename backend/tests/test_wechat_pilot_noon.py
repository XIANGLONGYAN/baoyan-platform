"""One scheduled companion cycle with real account auth, API and SQLite, replayed UI."""
from datetime import datetime, timedelta
from pathlib import Path
import sys

from baoyan.modules.information_search.follow_runner import run_daily_wechat
from baoyan.modules.information_search.follows import Store
from test_web import HEADERS, web

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'scripts'))
import wechat_desktop_companion as companion


def test_due_verified_owner_then_incremental_receipt(web,tmp_path,monkeypatch):
    client,_,_,_,_,owner = web
    path = tmp_path/'data/information-follows.sqlite3'
    store = Store(path)
    noon = datetime(2026,12,2,12,tzinfo=companion.CHINA)
    base, later = int(noon.timestamp()), int(noon.timestamp())+86400
    stamp = [base]
    monkeypatch.setattr('baoyan.modules.information_search.wechat_desktop_links.time.time',lambda:stamp[0])
    config = dict(owner_id=owner['id'], account_name='测试号', expected_biz='MTIzNDU2Nzg=',
                  profile_username='gh_012345abcdef',workbench_origin='http://localhost:18441')
    ledger = tmp_path/'ledger.json'
    def url(n):
        return 'https://mp.weixin.qq.com/s?__biz=MTIzNDU2Nzg%3D&mid='+str(n)+'&idx=1&sn='+'a'*32
    class Transport(companion.Workbench):
        def __init__(self):
            self.config=config
        def request(self,path,payload=None):
            headers={**HEADERS,'X-Workspace-User':config['owner_id']}
            reply=(client.get('/web-api'+path,headers=headers) if payload is None else
                   client.post('/web-api'+path,json=payload,headers=headers))
            reply.raise_for_status()
            return reply.json()
    class UI:
        def busy(self): return False
        def profile(self): return companion.Profile('WeChatAppEx.exe','RootWebArea','Document',
            'weixin://resourceid/SubscriptionProfile/profile.html?userName=gh_012345abcdef',config['account_name'])
        def cards(self,limit):
            return [companion.Card(str(i),'标题'+str(i)) for i in ([1] if stamp[0]==base else [1,2])]
        def open_article(self,card):
            n=int(card.handle)
            return companion.Article(card.handle,url(n),card.title,config['account_name'],base-600 if n==1 else later-600)
        def close_article(self,token): return True
    http=Transport()
    ui=UI()
    assert companion.run_once(config,ledger,ui,http,send=True,scheduled=True,now=noon,register=True)==('submitted',1)
    assert store.list(owner['id'])[0]['error'] is None
    day2=noon+timedelta(days=1)
    stamp[0]=later
    run_daily_wechat(store,now=later,owner_active=lambda _:True)
    assert store.list(owner['id'])[0]['error']=='FOLLOW_DESKTOP_SYNC_REQUIRED'
    assert companion.run_once(config,ledger,ui,http,send=True,scheduled=True,now=day2)==('submitted',2)
    assert store.list(owner['id'])[0]['error'] is None
    assert companion.run_once(config,ledger,ui,http,send=True,scheduled=True,now=day2)==('not_due',0)
    replay=http.submit([{'url':url(2),'title':'标题2','published_at':later-600}])
    assert replay['inbox_added']==0
    with store.database() as db:
        assert [r[0] for r in db.execute('SELECT title FROM wechat_inbox WHERE owner=?',(owner['id'],))]==['标题2']
