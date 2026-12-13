"""Model and digest copies of an official notice can omit contact data."""
from datetime import datetime, timedelta, timezone

import baoyan.accounts as accounts
from baoyan.modules.official_notices import following, service, store as storage
from baoyan.modules.official_notices.schemas import PageExtraction
from test_official_notices import TEXT, data, source


def test_scheduled_notice_keeps_original_and_limits_contact_copy(tmp_path, monkeypatch):
    clock = datetime(2026, 8, 31, 4, tzinfo=timezone.utc)
    monkeypatch.setattr(storage, 'now', lambda: clock.isoformat())
    monkeypatch.setattr(following, 'now', lambda: clock.isoformat())
    monkeypatch.setattr(accounts, 'can_run_background_job', lambda owner: owner == 'one')
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'offline')
    store = storage.NoticeStore(tmp_path / 'private.sqlite3')
    store.init()
    index = source()['url']
    target = following.FollowTarget(school='合成大学', department='合成院系', source_url=index)
    following.add_verified(store, 'one', target)
    url = index + '/notice'
    contacts = ['user@example.edu.cn', '139 0000 0000', '010-55555555', '（021）66666666', 'QQ群：123456789']
    raw = TEXT + '\n合成院系，专业代码080501，联系方式：' + '，'.join(contacts)
    links = []

    class Web:
        async def read(self, link):
            if link == index:
                return source() | {'_discovery': dict(kind='section', identity_text='合成大学合成院系', links=links)}
            assert link == url
            return source(raw) | {'url': link}

    async def model(config, criteria, article, refs, facts):
        assert not refs and not any(item in article['text'] for item in contacts)
        assert '080501' in article['text'] and '2026年9月25日17:00' in article['text']
        result = data()
        result.summary = '报名安排 ' + contacts[2]
        result.title += ' ' + contacts[0]
        return PageExtraction(notice=result, follow_refs=[]), {}, 'synthetic'

    def check():
        task = following.dispatch_due(store, lambda _: None, instant=clock)
        service.execute(task, store, engine=lambda job, db: service.run(job, db, web=Web(), model=model))
        job = store.get(task)
        assert job['status'] == ('succeeded' if links else 'partial')
        assert not job['warnings'] and not job['error']
        following.finish(store, job)
        return following.feed(store, 'one')

    assert not check().total
    clock += timedelta(days=1)
    links.append(dict(role='detail', url=url, label=source()['title']))
    feed = check()
    assert feed.total == 1 and not any(item in feed.model_dump_json() for item in contacts)
    record = feed.items[0].notice
    assert record.data.deadline_time == '17:00'
    assert store.notice('one', record.id)['source']['text'] == raw
    assert not store.notice('other', record.id)
