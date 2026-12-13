"""A preview behind a verification gate must not become a delivery receipt."""
import pytest

from baoyan.modules.message_sources import wechat
from baoyan.web_sources import WebError

URL = 'https://mp.weixin.qq.com/s/article01'


def read(title='报名通知', document_title='报名通知', before='', body='已读正文'):
    data = f"""<html><head><title>{document_title}</title><script>var biz = "testpub01";
var mid = "123";
var idx = "1";
var ct = "1796800000";
</script></head><body>{before}<a id="js_name">保研人</a>
<h1 id="activity-name">{title}</h1><div id="js_content">{body}</div></body></html>"""
    return wechat.parse_article(data.encode(), URL, include_publisher=True)


@pytest.mark.parametrize('document_title', ['安全验证', '环境异常'])
def test_verification_with_preview_is_not_readable(document_title):
    with pytest.raises(WebError) as caught:
        read(document_title=document_title, before='<div id="js_verify">请完成安全验证</div>')
    assert caught.value.code == 'VERIFICATION_REQUIRED'


def test_blank_or_body_supplied_title_is_not_article_evidence():
    with pytest.raises(ValueError, match='MESSAGE_ARTICLE_UNREADABLE'):
        read(title=' ')
    with pytest.raises(ValueError, match='MESSAGE_ARTICLE_UNREADABLE'):
        wechat.parse_article(b'<div id="js_content"><h1 id="activity-name">inside</h1>preview</div>', URL)


def test_article_may_discuss_verification_or_have_empty_placeholder():
    article = read('安全验证', '安全验证', body='<span id="js_verify">请完成安全验证</span>')
    assert article['article_key'] == ('testpub01', '123', '1')
    assert read(before='<div id="js_verify"></div>')['title'] == '报名通知'
