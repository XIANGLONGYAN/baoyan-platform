import pytest

from baoyan.modules.xiaohongshu.library.public_article_body import parse_public_article, read_public_article

WX='https://mp.weixin.qq.com/s/sample'
ZH='https://www.zhihu.com/question/101/answer/202'
COLUMN='https://zhuanlan.zhihu.com/p/303'


@pytest.mark.parametrize('kind,url,html,expected', [
    ('wechat',WX,'<h1 id="activity-name">夏令营</h1><div id="js_content">材料要求<script>ignored</script></div>',('夏令营','材料要求')),
    ('wechat',WX,'<title>安全验证</title><h1 id="activity-name">文</h1><div id="js_content">验证</div>',None),
    ('zhihu',COLUMN,'<article><h1>报名</h1><div class="Post-RichText">原文</div></article>',('报名','原文')),
    ('zhihu',ZH,'<h1>经验</h1><div class="AnswerItem" data-answer-id="111"><div class="RichContent-inner">无关</div></div>',None),
    ('zhihu',ZH,'<h1>经验</h1><div class="AnswerItem" data-answer-id="202"><div class="RichContent is-collapsed"><div class="RichContent-inner">摘要</div></div></div>',None),
])
def test_public_html(kind,url,html,expected):
    assert parse_public_article(kind,url,url,html)==expected


def test_answer_bound_to_own_card_and_conflicting_metadata_rejected():
    unrelated='<div class="AnswerItem" data-answer-id="111"><div class="RichContent-inner">其他回答</div></div>'
    target='<div class="AnswerItem" data-zop=\'{"itemId":202}\'><meta itemprop="url" content="'+ZH+'"><div class="RichContent-inner"><span class="RichText">目标回答</span></div></div>'
    markup='<h1>面经</h1>'+unrelated+target
    assert parse_public_article('zhihu',ZH,ZH,markup)==('面经','目标回答')
    assert parse_public_article('zhihu',ZH,ZH,markup.replace('itemId":202','itemId":999')) is None
    assert parse_public_article('zhihu',ZH,ZH.replace('/202','/111'),markup) is None


def test_transport_encoding_and_foreign_redirect(monkeypatch):
    markup='<h1 id="activity-name">招生公告</h1><div id="js_content">请提交材料</div>'
    monkeypatch.setattr('baoyan.modules.xiaohongshu.library.public_article_body.download',
                        lambda *_, **options:(WX,'text/html; charset=GBK',markup.encode('gbk')))
    assert read_public_article('wechat',WX)==('招生公告','请提交材料')
    assert parse_public_article('wechat',WX,'https://mp.weixin.qq.com/s/another',markup) is None

@pytest.mark.parametrize('limit,oversize', [(2*1024**2, True), (6*1024**2, False), (6*1024**2, True)])
def test_download_size_boundary(monkeypatch, limit, oversize):
    from unittest.mock import Mock
    from baoyan.modules.official_notices import reader
    connection = Mock()
    response = connection.getresponse.return_value
    response.status = 200
    response.getheader.return_value = 'text/html'
    response.read.return_value = b'x' * (limit + int(oversize))
    monkeypatch.setattr(reader, 'public_addresses', lambda *_: ['93.184.216.34'])
    monkeypatch.setattr(reader.socket, 'create_connection', Mock())
    monkeypatch.setattr(reader.http.client, 'HTTPConnection', Mock(return_value=connection))
    options = {} if limit == reader.MAX_BYTES else {'max_bytes':limit}
    args = ('http://example.org/article', ('example.org',))
    if oversize:
        with pytest.raises(reader.WebError, match='OFFICIAL_PAGE_TOO_LARGE'):
            reader.download(*args, **options)
    else:
        assert len(reader.download(*args, **options)[2]) == limit
    response.read.assert_called_once_with(limit + 1)


def test_hidden_article_and_login_page_fail_closed():
    hidden = '<h1 id="activity-name">标题</h1><div hidden><div id="js_content">预览</div></div>'
    assert parse_public_article('wechat', WX, WX, hidden) is None
    markup = '<h1>标题</h1><div class="SignFlowModal"></div><div class="Post-RichText">摘要</div>'
    assert parse_public_article('zhihu', COLUMN, COLUMN, markup) is None
