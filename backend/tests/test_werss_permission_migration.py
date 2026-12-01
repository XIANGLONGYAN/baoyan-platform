"""Concurrent first-open migration must grant once, atomically with its marker."""
from concurrent.futures import ThreadPoolExecutor
import sqlite3
import threading
import time

import pytest

from baoyan.modules.information_search import follows
from test_werss import BIZ, MP


def legacy_store(tmp_path):
    store = follows.Store(tmp_path / 'legacy.sqlite3')
    first = store.add_provider('alice', BIZ, 'publisher', MP)
    second = store.add_provider('bob', BIZ, 'publisher', MP)
    with store.database() as db:
        db.execute('DELETE FROM wechat_delivery_permissions')
        db.execute('DELETE FROM follow_schema_migrations')
    return store, first, second


def test_simultaneous_migration_runs_once_and_does_not_regrant_after_revoke(tmp_path, monkeypatch):
    store, first, _ = legacy_store(tmp_path)
    original_connect = sqlite3.connect
    barrier = threading.Barrier(2)
    statements = []

    class SlowRead(sqlite3.Connection):
        def execute(self, sql, *args, **kwargs):
            statements.append(sql)
            result = super().execute(sql, *args, **kwargs)
            if 'SELECT 1 FROM follow_schema_migrations' in sql:
                time.sleep(.1)
            return result

    monkeypatch.setattr(follows.sqlite3, 'connect', lambda *a, **kw: original_connect(*a, factory=SlowRead, **kw))

    def open_store(_):
        barrier.wait(timeout=5)
        return follows.Store(store.path).list('alice')[0]['recurring_enabled']

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(open_store, range(2))) == [1, 1]
    assert sum("SELECT * FROM follows WHERE enabled=1 AND json_type" in sql for sql in statements) == 1
    store.toggle('alice', first, False)
    statements.clear()
    assert not follows.Store(store.path).list('alice')[0]['recurring_enabled']
    # The marker's ordinary read path takes no migration writer lock.
    assert 'BEGIN IMMEDIATE' not in statements


def test_migration_grants_and_marker_rollback_together(tmp_path, monkeypatch):
    store, _, _ = legacy_store(tmp_path)
    original = follows.wechat_delivery.can_enable
    calls = []

    def fail_midway(row):
        calls.append(row['id'])
        if len(calls) == 2:
            raise RuntimeError('synthetic interrupted migration')
        return original(row)

    monkeypatch.setattr(follows.wechat_delivery, 'can_enable', fail_midway)
    with pytest.raises(RuntimeError, match='interrupted migration'):
        store.list('alice')
    # Read directly so checking rollback does not itself retry the migration.
    with sqlite3.connect(store.path) as db:
        assert db.execute('SELECT COUNT(*) FROM wechat_delivery_permissions').fetchone()[0] == 0
        assert db.execute('SELECT COUNT(*) FROM follow_schema_migrations').fetchone()[0] == 0
    db.close()
    monkeypatch.setattr(follows.wechat_delivery, 'can_enable', original)
    assert follows.Store(store.path).list('alice')[0]['recurring_enabled']
    assert follows.Store(store.path).list('bob')[0]['recurring_enabled']
