"""Offline HTML identity contract for public account lookup, not body reading."""
import json
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from baoyan.modules.message_sources import wechat, wechat_search
from baoyan.modules.information_search import follow_api
from baoyan.modules.information_search.follows import Store
from baoyan.web_sources import WebError

BIZ='MTIzNDU2Nzg='
URL=f'https://mp.weixin.qq.com/s?__biz={BIZ}&mid=1&idx=1'
HEAD=f'''<head><script>var biz = "{BIZ}";
var mid = "1";
var idx = "1";</script></head><h1 id="activity-name">标题测试</h1><a id="js_name">任意未预设号</a>'''

def parse(markup, url=URL, **kwargs):
    return wechat.parse_article(markup.encode(),url,include_publisher=True,**kwargs)

def test_metadata_accepts_missing_body_and_never_extracts_existing_body():
    for tail in ('','<div id="js_content"></div>','<div id="js_content">SECRET正文 截止今晚</div>'):
        result=parse(HEAD+tail,metadata_only=True)
        assert result['text']=='' and result['deadline_excerpts']==[]
        assert result['publisher_id']==BIZ and result['article_key']==(BIZ,'1','1')
        assert 'SECRET' not in str(result)
    assert parse(HEAD+'<div id="js_content">完整正文</div>')['text']=='完整正文'
    with pytest.raises(ValueError):parse(HEAD)

@pytest.mark.parametrize('html',[
    HEAD.replace('<a id="js_name">任意未预设号</a>',''),
    HEAD.replace(f'var biz = "{BIZ}";',''),
    HEAD.replace('var mid = "1";',''),
    HEAD.replace(f'var biz = "{BIZ}";',f'var biz = "{BIZ}";\nvar biz = "another01";'),
    HEAD.replace('<a id="js_name">任意未预设号</a>','<div id="js_content"><a id="js_name">伪发布者</a></div>'),
    HEAD.replace('<h1 id="activity-name">标题测试</h1>','<div id="js_content"><h1 id="activity-name">伪标题</h1></div>'),
    HEAD.replace('<head><script>','<div id="js_content"><script>').replace('</script></head>','</script></div>'),
])
def test_metadata_requires_outside_body_publisher_and_trusted_script_identity(html):
    with pytest.raises(ValueError):parse(html,metadata_only=True)

def test_metadata_captcha_has_priority_even_with_complete_header():
    with pytest.raises(WebError,match='VERIFICATION_REQUIRED'):
        parse(HEAD+'<div id="js_verify">验证码</div>',metadata_only=True)

def test_short_link_canonical_must_agree():
    html=HEAD.replace('<head>',f'<head><meta property="og:url" content="{URL}">')
    assert parse(html,'https://mp.weixin.qq.com/s/short',metadata_only=True)['article_key']==(BIZ,'1','1')
    with pytest.raises(ValueError,match='MESSAGE_ARTICLE_ID_MISMATCH'):
        parse(html.replace('mid=1&idx','mid=2&idx'),'https://mp.weixin.qq.com/s/short',metadata_only=True)

@pytest.mark.parametrize('target',[
    'https://mp.weixin.qq.com/mp/wappoc_appmsgcaptcha',
    f'https://mp.weixin.qq.com/s?__biz={BIZ}&mid=2&idx=1',
    'https://evil.invalid/s/article',
])
def test_metadata_download_redirect_checks_unchanged(monkeypatch,target):
    def download(url,domains,**kwargs):
        kwargs['check_redirect'](target)
        return target,'text/html',HEAD.encode()
    monkeypatch.setattr(wechat,'download',download)
    with pytest.raises((WebError,ValueError)):wechat.read_article(URL,include_publisher=True,metadata_only=True)

def test_lookup_and_follow_route_use_metadata_no_body_saved(monkeypatch,tmp_path):
    def download(url,domains,**kwargs):return url,'text/html',HEAD.encode()
    monkeypatch.setattr(wechat,'download',download)
    class Web:
        def __init__(self,*args,**kwargs):pass
        async def search(self,query):return [{'url':URL,'title':'标题测试'}]
    monkeypatch.setattr(wechat_search,'NativeWeb',Web)
    monkeypatch.setattr(wechat_search.NativeSettings,'from_env',lambda:object())
    # Route uses the actual search/parser, with only transport replaced offline.
    store=Store(tmp_path/'follows.db');app=FastAPI()
    app.include_router(follow_api.create_router(store,None,lambda:'owner'))
    with TestClient(app) as client:
        for query,mode in [('任意未预设号','account'),('标题测试','article'),(URL,'account')]:
            result=client.post('/wechat-account-lookup',json={'query':query,'mode':mode})
            assert result.status_code==200,result.text
            assert result.json()[0]['publisher_id']==BIZ
        saved=client.post('/wechat-article-follows',json={'url':URL,'expected_publisher_id':BIZ,'enable_on_create':False})
        assert saved.status_code==200,saved.text
    row,=store.list('owner')
    assert json.loads(row['criteria'])['unlisted_publisher'] and not row['enabled']
    assert row['evidence'][0]['excerpt']==''
    assert row['evidence'][0]['title']=='标题测试'


def test_metadata_public_urls_clean_response_cache_lease_and_seed(monkeypatch,tmp_path):
    from contextlib import contextmanager
    from baoyan.modules.information_search import wechat_search_cache as cache
    private = URL+'&sn='+'a'*32+'&uin=SECRET_UIN&key=SECRET_KEY&exportkey=SECRET_EXPORT&pass_ticket=SECRET_TICKET#private'
    clean = wechat.public_article_url(private)
    calls=[]
    def download(url,domains,**kwargs):
        calls.append(url)
        return url,'text/html',HEAD.encode()
    monkeypatch.setattr(wechat,'download',download)
    class Web:
        def __init__(self,*args,**kwargs):pass
        async def search(self,query):return [{'url':private,'title':'标题测试'}]
    monkeypatch.setattr(wechat_search,'NativeWeb',Web)
    monkeypatch.setattr(wechat_search.NativeSettings,'from_env',lambda:object())
    leased=[]; original_lease=cache.lease
    @contextmanager
    def lease(store,owner,operation,term):
        leased.append((operation,term))
        with original_lease(store,owner,operation,term):yield
    monkeypatch.setattr(cache,'lease',lease)
    store=Store(tmp_path/'clean.db');app=FastAPI()
    app.include_router(follow_api.create_router(store,None,lambda:'owner'))
    # A previous namespace entry must never be replayed as a metadata lookup.
    cache.read(store,'owner','lookup:account',clean)
    cache.write(store,'owner','lookup:account',clean,[{'bad':'SECRET_OLD'}])
    with TestClient(app) as client:
        for query,mode in [(private,'account'),('标题测试','article')]:
            response=client.post('/wechat-account-lookup',json={'query':query,'mode':mode})
            assert response.status_code==200,response.text
            assert response.json()[0]['url']==clean
            assert 'SECRET' not in response.text
        response=client.post('/wechat-article-follows',json={'url':private,'expected_publisher_id':BIZ})
        assert response.status_code==200,response.text
        assert client.post('/wechat-account-lookup',json={'query':private.replace('#private','&mid=2')}).status_code==422
    assert leased[0]==('lookup:metadata-v1:account',clean)
    assert all('SECRET' not in term for _,term in leased)
    with store.database() as db:
        rows=db.execute("SELECT query,body FROM wechat_active_search_cache WHERE operation LIKE 'lookup:metadata-v1:%'").fetchall()
        assert rows and all('SECRET' not in str(tuple(row)) for row in rows)
        evidence=db.execute('SELECT url,excerpt FROM follow_evidence').fetchall()
        assert all(row['url']==clean and row['excerpt']=='' for row in evidence)
    for secret in ('uin=','key=','exportkey=','pass_ticket='):
        assert secret not in json.dumps(leased)


def test_metadata_short_query_stripped_and_critical_duplicates_rejected():
    assert wechat.public_article_url('https://mp.weixin.qq.com/s/short?uin=SECRET&key=SECRET#fragment')=='https://mp.weixin.qq.com/s/short'
    for extra in ('&mid=2','&idx=2','&__biz=other001','&sn=a&sn=b'):
        with pytest.raises(ValueError):parse(HEAD,URL+extra,metadata_only=True)
    raw=URL+'&uin=SECRET'
    # Full reader mode remains compatible and does not inherit metadata URL policy.
    assert parse(HEAD+'<div id="js_content">Body</div>',raw)['url']==raw


def test_public_reference_matching_uses_same_clean_url_as_metadata_hit(monkeypatch,tmp_path):
    private=URL+'&uin=SECRET'
    monkeypatch.setattr(wechat,'download',lambda url,*args,**kwargs:(url,'text/html',HEAD.encode()))
    class Web:
        def __init__(self,*args,**kwargs):pass
        async def search(self,query):return []
    monkeypatch.setattr(wechat_search,'NativeWeb',Web)
    monkeypatch.setattr(wechat_search.NativeSettings,'from_env',lambda:object())
    async def references(name):
        return {private:('https://test.edu.cn/source','测试大学','化工学院')}
    monkeypatch.setattr(follow_api,'university_article_links',references)
    app=FastAPI();app.include_router(follow_api.create_router(Store(tmp_path/'refs.db'),None,lambda:'owner'))
    with TestClient(app) as client:
        result=client.post('/wechat-account-lookup',json={'query':'测试大学化工学院'})
        assert result.status_code==200,result.text
        assert result.json()[0]['discovery_url']=='https://test.edu.cn/source'
        assert 'SECRET' not in result.text
