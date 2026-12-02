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
