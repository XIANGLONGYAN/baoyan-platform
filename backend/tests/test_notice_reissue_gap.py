from baoyan.modules.official_notices import following
from test_notice_reissue_series import A, run, setup, row
from test_notice_quota import FIRST, BASE, TITLE, host


def test_pending_reissue_absent_then_relisted_recovers_once(host, monkeypatch):
    setup(host, monkeypatch)
    assert run(host, A, limited=True)['error'] == 'MODEL_QUOTA'
    provisional = tuple(row(host))
    assert run(host, (FIRST, TITLE + '往期', '2026-08-15'), advance=True)['status'] == 'succeeded'
    assert tuple(row(host)) == provisional and not host.daily()
    assert run(host, A, advance=True)['status'] == 'succeeded'
    assert not row(host) and not host.daily()
    assert following.feed(host.store, 'one').total == 1 and not host.daily('two')
    assert host.store.notice('one', None, url=BASE)['data']['title'] == A[1]
    assert run(host, A)['status'] == 'succeeded'
    assert host.calls == [BASE, BASE]


def test_pending_mark_without_owner_receipt_does_not_allow_old_content(host, monkeypatch):
    setup(host, monkeypatch)
    assert run(host, A, limited=True)['error'] == 'MODEL_QUOTA'
    assert run(host, (FIRST, TITLE + '往期', '2026-08-15'), advance=True)['status'] == 'succeeded'
    with host.store.db() as db:
        db.execute("UPDATE notice_listing_alerts SET owner='two' WHERE owner='one'")
        db.commit()
    assert run(host, A, advance=True)['warnings']
    assert not host.daily() and not host.store.notice('one', None, url=BASE)
    assert host.calls == [BASE] and following.feed(host.store, 'one').total == 0
