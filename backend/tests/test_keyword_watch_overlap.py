"""Only a retained, independently matching watch may recover overlap from a new keyword."""
import sqlite3

import pytest

from baoyan.modules.message_sources import scheduled as plans
from baoyan.web_sources import WebError


NOON = 14400
DAY = 86400
LINK = 'https://example.org/post'
SCHOOL = plans.Scope(school='示例大学', department='甲学院')


def rule(*words, scopes=(SCHOOL,), enabled=True):
    return plans.Rule(keywords=list(words), scopes=list(scopes), enabled=enabled, time_of_day='12:00')


def tick(path, collect, stamp, count=8):
    for _ in range(count):
        plans.dispatch(path, None, collect, clock=lambda:stamp, owner_active=lambda owner: True)


def notifications(path):
    with plans.connect(path) as db:
        return [tuple(row) for row in db.execute(
            'SELECT owner,title,received FROM keyword_deliveries ORDER BY rowid')]


@pytest.mark.parametrize('pause', [True, False])
def test_edit_both_keywords_and_schools_during_collection(tmp_path, pause):
    path = tmp_path / 'db'
    channel = 'zhihu'
    other = plans.Scope(school='新大学')
    first = rule('面试', '复试')
    changed = rule('面试', '报名', scopes=[other, SCHOOL])
    for owner in ('a', 'b'):
        plans.save(path, owner, channel, first, NOON - 600)
    edited = False

    async def collect(owner, source, scope, word):
        nonlocal edited
        if now < NOON:
            return []
        if owner == 'a' and not edited:
            edited = True
            if pause:
                plans.save(path, owner, channel, first.model_copy(update={'enabled': False}), now)
            plans.save(path, owner, channel, changed, now)
            return [('stale', '已失效', LINK + '/stale', '')]
        key = scope.school + word
        return [(key, key, LINK + key, '')]

    now = NOON - 600
    tick(path, collect, now)
    now = NOON
    tick(path, collect, now, count=12)
    expected = [('b', SCHOOL.school + w, now) for w in first.keywords]
    if not pause:
        expected.append(('a', SCHOOL.school + '面试', now))
    assert sorted(notifications(path)) == sorted(expected)
    tick(path, collect, now + DAY, count=12)
    assert sorted(notifications(path)) == sorted(expected)


@pytest.mark.parametrize('during_check', [True, False])
def test_inherited_school_change_keeps_current_watch_and_rejects_removed_school(tmp_path, monkeypatch, during_check):
    path = tmp_path / 'db'
    added = plans.Scope(school='新大学')
    removed = plans.Scope(school='旧大学')
    scopes = [removed, SCHOOL]
    monkeypatch.setattr(plans, 'scopes_for', lambda notices, owner: list(scopes))
    plans.save(path, 'a', 'zhihu', plans.Rule(enabled=True, keywords=['面试'], time_of_day='12:00'), NOON - 600)

    async def collect(owner, source, scope, word):
        if now < NOON:
            return []
        if during_check and scope == removed:
            scopes[:] = [added, SCHOOL]
        return [(scope.school, scope.school, LINK + scope.school, '')]

    now = NOON - 600
    tick(path, collect, now)
    if not during_check:
        scopes[:] = [added, SCHOOL]
    now = NOON
    tick(path, collect, now)
    assert notifications(path) == [('a', SCHOOL.school, now)]
    now += DAY
    scopes[:] = [removed, SCHOOL]
    tick(path, collect, now)
    assert notifications(path) == [('a', SCHOOL.school, NOON)]


@pytest.mark.parametrize('channel', ['web', 'zhihu', 'xiaohongshu', 'diandian'])
@pytest.mark.parametrize('edit', ['extend', 'reorder', 'drop', 'replace'])
def test_school_edits_only_prepare_new_groups(tmp_path, channel, edit):
    path = tmp_path / 'db'
    added = plans.Scope(school='另一所大学', department='甲学院')
    dropped = plans.Scope(school=SCHOOL.school, department='乙学院')
    after = {'extend': [SCHOOL, dropped, added], 'reorder': [dropped, SCHOOL],
             'drop': [SCHOOL], 'replace': [added, SCHOOL]}[edit]
    calls = []

    async def collect(owner, source, scope, word):
        calls.append(scope)
        if now < NOON - 300:
            return []
        key = scope.school + scope.department
        return [(key, key, LINK + key, '')]

    now = NOON - 600
    plans.save(path, 'a', channel, rule('推免', scopes=[SCHOOL, dropped]), now)
    tick(path, collect, now)
    calls.clear()
    now = NOON - 300
    plans.save(path, 'a', channel, rule('推免', scopes=after), now)
    tick(path, collect, now)
    assert calls == ([added] if added in after else [])
    assert not notifications(path)
    calls.clear()
    now = NOON
    tick(path, collect, now)
    assert calls == after
    assert notifications(path) == [('a', s.school + s.department, NOON) for s in after if s != added]
    with plans.connect(path) as db:
        groups = {row[0] for row in db.execute('SELECT scope_key FROM keyword_baselines')}
        assert groups == {plans._group(s, '推免') for s in after}
    before = notifications(path)
    tick(path, collect, now + DAY)
    assert notifications(path) == before


@pytest.mark.parametrize('channel', ['web', 'zhihu', 'xiaohongshu', 'diandian'])
@pytest.mark.parametrize('new_word_first', [True, False])
def test_overlap_requires_independent_match_and_survives_restart(tmp_path, channel, new_word_first):
    path = tmp_path/'db'
    old_words = ['推免', '面试']
    plans.save(path, 'a', channel, rule(*old_words), NOON-600)
    new_words = ['夏令营', *old_words] if new_word_first else [*old_words, '夏令营']
    calls = []

    async def collect(owner, source, scope, word):
        calls.append(word)
        if now < NOON-300:
            return []
        key, url = 'key', LINK
        if channel in plans.XHS_PEERS:
            note = 'a'*24
            key = '/explore/'+note if word == '夏令营' else note
            slug = 'explore' if word == '夏令营' else 'discovery/item'
            url = 'https://www.xiaohongshu.com/'+slug+'/'+note+'?theme='+word
        return [(key, word, url, '')]*2

    now = NOON-600
    tick(path, collect, now)
    now = NOON-300
    plans.save(path, 'a', channel, rule(*new_words), now)
    tick(path, collect, now)
    assert calls == [*old_words, '夏令营'] and not notifications(path)
    # Reopen the durable database with no in-memory state and a different order.
    plans.save(path, 'a', channel, rule(*reversed(new_words)), NOON-60)
    now = NOON+60
    tick(path, collect, now)
    assert notifications(path) == [('a', '面试', now)]
    with plans.connect(path) as db:
        assert db.execute('SELECT count(*) FROM keyword_overlaps').fetchone()[0] == 0
        assert db.execute('SELECT count(*) FROM keyword_seen').fetchone()[0] == 1
        db.execute('DELETE FROM keyword_deliveries')
    tick(path, collect, now+DAY)
    assert not notifications(path)  # deleting a delivered alert doesn't opt in to a replay


@pytest.mark.parametrize('action', [
    'first', 'partial', 'old_seen', 'drop_original', 'drop_new', 'pause', 'other_scope', 'no_match', 'old_db',
])
def test_overlap_never_backfills_old_or_revoked_results(tmp_path, action):
    path = tmp_path/'db'
    other = plans.Scope(school=SCHOOL.school, department='乙学院')
    scopes = [SCHOOL, other] if action == 'other_scope' else [SCHOOL]
    first = rule('推免', scopes=scopes)
    extended = rule('夏令营', '推免', scopes=scopes)
    if action == 'first':
        first = extended
    if action == 'partial':
        first = rule('推免', '待检查')
    plans.save(path, 'a', 'web', first, NOON-600)
    async def collect(owner, source, scope, word):
        if now < NOON-300 and action not in ('old_seen', 'first'):
            return []
        if action == 'other_scope' and (scope == SCHOOL) != (word == '夏令营'):
            return []
        if action == 'no_match' and now == NOON and word == '推免':
            return []
        return [('same', word, LINK, '')]

    now = NOON-600
    tick(path, collect, now, 1 if action=='partial' else 4)
    now = NOON-300
    plans.save(path, 'a', 'web', extended, now)
    tick(path, collect, now)
    if action == 'old_db':
        # A legacy DB has global seen keys but no evidence of a pending overlap.
        with sqlite3.connect(path) as db:
            db.execute('DROP TABLE IF EXISTS keyword_overlaps')
    if action in ('drop_original','drop_new','pause'):
        revised = rule('夏令营' if action == 'drop_original' else '推免', enabled=action!='pause')
        plans.save(path, 'a', 'web', revised, now+60)
        plans.save(path, 'a', 'web', extended, now+120)
        tick(path, collect, now+150)
    for now in (NOON, NOON+DAY):
        tick(path, collect, now)
    assert not notifications(path)
    with plans.connect(path) as db:
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='keyword_overlaps'").fetchone():
            assert not db.execute('SELECT * FROM keyword_overlaps').fetchall()


@pytest.mark.parametrize('missed', [1, 3])
def test_owner_and_channel_isolation_while_waiting_for_login(tmp_path, missed):
    path = tmp_path/'db'
    for owner, source in [('a','web'),('a','diandian'),('b','diandian')]:
        plans.save(path, owner, source, rule('推免'), NOON-600)

    async def collect(owner, source, scope, word):
        if (owner,source) == ('a','diandian'):
            if now < NOON-300:
                return []
            if now == NOON:
                raise WebError('DIANDIAN_LOGIN_REQUIRED')
        return [('shared', word, LINK, '')]

    now = NOON-600
    tick(path, collect, now)
    now = NOON-300
    plans.save(path, 'a', 'diandian', rule('推免','夏令营'), now)
    tick(path, collect, now)
    now = NOON
    tick(path, collect, now)
    assert not notifications(path)
    now = NOON+missed*DAY
    tick(path, collect, now)
    tick(path, collect, now+DAY)
    assert notifications(path) == ([('a','推免',now)] if missed == 1 else [])



def test_web_adapter_overlap_and_retry_after_transaction_failure(tmp_path, monkeypatch):
    from functools import partial
    from baoyan.modules.message_sources import scheduled_sources as sources

    path = tmp_path/'db'
    plans.save(path, 'a', 'web', rule('推免'), NOON-600)
    monkeypatch.setattr(sources.NativeSettings, 'from_env', lambda: sources.NativeSettings('test','test'))
    title = SCHOOL.school + SCHOOL.department + '夏令营与推免安排'

    async def fake_web(_self, method, body):
        assert method == 'search'
        assert body['query'].endswith(('推免', '夏令营'))
        if now < NOON-300:
            return {'results':[]}
        return {'results':[{'title':title,'url':LINK,'snippet':body['query']}]}

    monkeypatch.setattr(sources.NativeWeb, 'post', fake_web)
    collect = partial(sources.collect, None)
    now = NOON-600
    tick(path, collect, now)
    now = NOON-300
    plans.save(path, 'a', 'web', rule('推免','夏令营'), now)
    tick(path, collect, now)
    assert not notifications(path)
    with plans.connect(path) as db:
        db.execute("""CREATE TRIGGER blocked BEFORE INSERT ON keyword_deliveries
                      BEGIN SELECT RAISE(ABORT,'synthetic storage error'); END""")
    now = NOON
    with pytest.raises(sqlite3.IntegrityError, match='synthetic storage error'):
        tick(path, collect, now)
    assert not notifications(path)
    with plans.connect(path) as db:
        db.execute('DROP TRIGGER blocked')
    now = NOON+121
    tick(path, collect, now)
    assert notifications(path) == [('a',title,now)]
    with plans.connect(path) as db:
        assert db.execute('SELECT excerpt FROM keyword_deliveries').fetchone()[0].endswith('推免')
