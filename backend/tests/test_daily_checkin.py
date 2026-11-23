from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import random
import json
import os
import stat
import pytest
from pathlib import Path
from baoyan.modules.daily_checkin.service import draw, CONFLICTS
from baoyan.modules.daily_checkin.store import CheckinStore
from test_web import web, signup, HEADERS


def test_actual_web_routes_and_account_isolation(web):
    client, _, _, _, account_dir, _ = web
    url = '/web-api/daily-checkin'
    response = client.get(url + '/today', headers=HEADERS)
    assert response.status_code == 200
    assert response.json()['card'] is None
    first = client.post(url, headers=HEADERS)
    assert first.status_code == 200
    assert first.headers['cache-control'] == 'no-store'
    assert first.json()['total_days'] == first.json()['streak_days'] == 1
    assert client.post(url, headers=HEADERS).json() == first.json()
    assert client.get(url + '/today', headers=HEADERS).json() == first.json()
    client.post('/web-api/auth/logout', headers=HEADERS)
    assert client.get(url + '/today', headers=HEADERS).status_code == 401
    assert client.post(url, headers=HEADERS).status_code == 401
    signup(client, account_dir, 'checkin-other@example.com')
    assert client.get(url + '/today', headers=HEADERS).json()['total_days'] == 0
    assert client.post(url, headers=HEADERS).json()['total_days'] == 1
    assert client.get('/', headers=HEADERS).status_code == 200


def test_midnight_streak_gap_and_concurrent_replay(tmp_path):
    store = CheckinStore(tmp_path / 'cards.sqlite3')
    before = datetime(2026, 11, 21, 15, 59, tzinfo=timezone.utc)
    after = datetime(2026, 11, 21, 16, 1, tzinfo=timezone.utc)
    with ThreadPoolExecutor(max_workers=8) as pool:
        cards = list(pool.map(lambda _: store.today('one', checkin=True, now=before), range(16)))
    assert all(card == cards[0] for card in cards)
    assert cards[0].total_days == 1
    assert store.today('one', now=after).card is None
    next_day = store.today('one', checkin=True, now=after)
    assert next_day.total_days == next_day.streak_days == 2
    gap = datetime(2026, 11, 24, tzinfo=timezone.utc)
    assert store.today('one', now=gap).streak_days == 0
    assert store.today('one', checkin=True, now=gap).streak_days == 1
    assert store.today('one', now=gap).total_days == 3


def test_content_categories_conflicts_and_snapshot(tmp_path, monkeypatch):
    content = json.loads((Path(__file__).parents[1] / 'src/baoyan/modules/daily_checkin/content.json').read_text(encoding='utf-8'))
    categories = {item['id']: item['category'] for item in content['activities']}
    for seed in range(500):
        card = draw(datetime.now(timezone.utc), random.Random(seed))
        assert len(card.good) == len(card.bad) == 2
        ids = {item.id for item in card.good + card.bad}
        assert len(ids) == 4
        assert len({categories[identifier] for identifier in ids}) == 4
        assert all(len(group & ids) <= 1 for group in CONFLICTS)
        assert all(item.reason for item in card.good + card.bad)
    store = CheckinStore(tmp_path / 'cards.sqlite3')
    first = store.today('one', checkin=True)
    monkeypatch.setattr('baoyan.modules.daily_checkin.store.draw', lambda _: (_ for _ in ()).throw(AssertionError('redraw')))
    assert store.today('one', checkin=True) == first


def test_private_path_and_database_permissions(tmp_path, monkeypatch):
    store = CheckinStore(tmp_path / 'private' / 'cards.sqlite3')
    store.today('one', checkin=True)
    if os.name != 'nt':
        assert stat.S_IMODE(store.path.stat().st_mode) == 0o600
    original = Path.is_symlink
    monkeypatch.setattr(Path, 'is_symlink', lambda path: path == store.path or original(path))
    with pytest.raises(ValueError):
        store.today('one')
