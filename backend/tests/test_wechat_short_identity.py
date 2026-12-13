"""Keep literal plus signs when matching previously verified WeChat identities."""
import json
from urllib.parse import urlsplit

import pytest

from baoyan.modules.information_search import follows, wechat_delivery, wechat_preferences
from baoyan.modules.message_sources.wechat_search import WeChatHit


@pytest.mark.parametrize('query,valid', [
    ('__biz=fixture+01&mid=101&idx=1', True),
    ('__biz=fixture%2B01&mid=101&idx=1', True),
    ('__biz=fixture%2001&mid=101&idx=1', False),
    ('__biz=fixture+01&__biz=fixture%2B01', False),
    ('__biz=fixture+01&idx=2', False),
    ('__biz=fixture+01&mid=102', False),
])
def test_short_share_parameters_match_private_publisher_tuple(tmp_path, query, valid):
    store = follows.Store(tmp_path / 'test.sqlite3')
    path = '/s/seed'
    article = 'https://mp.weixin.qq.com' + path
    url = article + '?' + query
    publisher = 'fixture+01'
    identity = (publisher, '101', '1')
    key = json.dumps(identity)
    criteria = {'publisher_id': publisher, 'name': '示例'}
    first = store.add('alice', 'wechat', 'biz:' + publisher, '示例', criteria,
                      seed=(key, '原文', article, ''), seed_publisher=publisher)
    other = store.add('bob', 'wechat', 'biz:' + publisher, '示例', criteria)
    with store.database() as db:
        match = follows.verified_evidence_key(db, first, json.dumps(path), url, publisher)
        assert match == (key if valid else json.dumps(path))
        assert follows.verified_evidence_key(db, other, json.dumps(path), url, publisher) == json.dumps(path)
    assert follows.same_original(urlsplit(url), path, identity) is valid
    assert wechat_delivery.same_short_url(url, article, identity) is valid
    assert wechat_preferences.same_short_original(url, path, identity) is valid


def test_personal_read_and_rating_merge_once_for_confirmed_plus_publisher(tmp_path):
    publisher = 'fixture+01'
    identity = (publisher, '101', '1')
    key, old = json.dumps(identity), json.dumps('/s/seed')
    url = 'https://mp.weixin.qq.com/s/seed?__biz=fixture+01&mid=101&idx=1'
    target = 'biz:' + publisher
    hit = WeChatHit(title='合成资料', url=url, publisher='示例', read_status='readable',
                    bucket='selected', follow_account=target)
    hit._article_key = identity
    hit._publisher_id = publisher
    store = wechat_preferences.PersonalStore(tmp_path / 'personal.sqlite3')
    with store.database() as db:
        for owner, article_key, read, rating, revision in [
            ('alice', old, 1, 'helpful', 5), ('alice', key, 0, 'less', 2),
            ('bob', old, 0, 'neutral', 1),
        ]:
            identifier = db.execute("""INSERT INTO personal_wechat_articles
                (owner,source_key,target,label,title,url,excerpt,found,is_read)
                VALUES(?,?,?,?,?,?,?,?,?) RETURNING id""",
                (owner, article_key, target, '示例', '示例文章', url, '摘要', 1, read)).fetchone()[0]
            db.execute('INSERT INTO personal_wechat_ratings VALUES(?,?,?)', (identifier, rating, revision))
        for _ in range(2):
            assert wechat_preferences.reconcile_verified_short_link(db, 'alice', hit)
            records = [tuple(row) for row in db.execute("""
                SELECT a.owner, a.source_key, a.is_read, r.rating, r.revision
                FROM personal_wechat_articles a JOIN personal_wechat_ratings r ON r.article=a.id
                ORDER BY a.owner""")]
            assert records == [('alice', key, 1, 'helpful', 5), ('bob', old, 0, 'neutral', 1)]
