from concurrent.futures import ThreadPoolExecutor
import pytest
from baoyan.modules.message_sources import scheduled as plans
from baoyan.web_sources import WebError

T = 14400
DAY = 86400


@pytest.fixture
def lab(tmp_path):
    class Lab:
        path = tmp_path / "jobs.sqlite"
        calls = []
        mode = "ok"
        now = T
        active = True
        dispatch = staticmethod(plans.dispatch)

        def add(self, user="a", channel="diandian", words=("招生",), calendar=True):
            r = plans.Rule(
                enabled=True,
                keywords=list(words),
                scopes=[plans.Scope(school="示例大学")],
                time_of_day="12:00" if calendar else None,
            )
            plans.save(self.path, user, channel, r, T - 600 if calendar else T - DAY)
            return r

        def tick(self, now, fn=None):
            active = self.active

            async def collect(user, channel, scope, word):
                self.calls.append((user, channel, now, word))
                if self.mode == "crash":
                    raise RuntimeError("simulated worker stop")
                if self.mode != "ok":
                    raise WebError(self.mode)
                if now < T:
                    return []
                url = (
                    "https://www.xiaohongshu.com/explore/"
                    + "a" * 24
                    + "?source="
                    + str(now)
                )
                return [("a" * 24, "示例大学通知", url, "消息")]

            (fn or self.dispatch)(
                self.path,
                None,
                collect,
                clock=lambda: now,
                owner_active=lambda _: active,
                lane="xiaohongshu",
            )

        def check(self, user="a"):
            with plans.connect(self.path) as db:
                r = db.execute(
                    "select * from keyword_watches where owner=? and due is not null",
                    (user,),
                ).fetchone()
                n = db.execute(
                    "select count(*) from keyword_deliveries where owner=?", (user,)
                ).fetchone()[0]
                return n, r["due"], r["error"]

        def fail(self, user="a", channel="diandian", calendar=True):
            rule = self.add(user, channel, calendar=calendar)
            self.tick(T - 600 if calendar else T - DAY)
            self.mode = "DIANDIAN_LOGIN_REQUIRED"
            self.tick(T)
            self.mode = "ok"
            assert self.check(user) == (0, T + DAY, "DIANDIAN_LOGIN_REQUIRED")
            return rule

    return Lab()


@pytest.mark.parametrize("source", ["diandian", "xiaohongshu"])
@pytest.mark.parametrize("calendar", [True, False])
def test_baseline_and_resume(lab, source, calendar):
    lab.fail(channel=source, calendar=calendar)
    lab.tick(T + 60, plans.dispatch)
    assert len(lab.calls) == 2 and lab.check()[0] == 0
    assert not plans.resume_after_login(lab.path, "other", now=T + 60)
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert (
            sum(
                pool.map(
                    lambda _: plans.resume_after_login(lab.path, "a", now=T + 90),
                    range(12),
                )
            )
            == 1
        )
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(lambda _: lab.tick(T + 120), range(3)))
    assert lab.check() == (1, T + DAY, None) and len(lab.calls) == 3
    assert not plans.resume_after_login(lab.path, "a", now=T + 121)
    lab.tick(T + DAY)
    assert lab.check() == (1, T + 2 * DAY, None)


def test_different_owners(lab):
    lab.add("a")
    lab.add("b")
    for _ in range(2):
        lab.tick(T - 600)
    lab.mode = "DIANDIAN_LOGIN_REQUIRED"
    for _ in range(2):
        lab.tick(T)
    lab.mode = "ok"
    assert plans.resume_after_login(lab.path, "a", now=T + 30)
    lab.tick(T + 60)
    lab.tick(T + 60)
    assert lab.check("a") == (1, T + DAY, None)
    assert lab.check("b") == (0, T + DAY, "DIANDIAN_LOGIN_REQUIRED")
    assert plans.resume_after_login(lab.path, "b", now=T + 90)
    lab.tick(T + 120)
    assert lab.check("b") == (1, T + DAY, None)


def test_crash_lease_expiry(lab):
    lab.fail()
    assert plans.resume_after_login(lab.path, "a", now=T + 30)
    lab.mode = "crash"
    with pytest.raises(RuntimeError):
        lab.tick(T + 60)
    assert not plans.resume_after_login(lab.path, "a", now=T + 100)
    lab.mode = "ok"
    lab.tick(T + 359)
    assert lab.check()[0] == 0
    lab.tick(T + 360, plans.dispatch)
    lab.tick(T + 360)
    assert lab.check() == (1, T + DAY, None) and len(lab.calls) == 4


def test_new_slot_resets_incomplete_recovery(lab):
    lab.add(words=["招生", "推免"])
    for i in range(2):
        lab.tick(T - 600 + i * 60)
    lab.mode = "DIANDIAN_LOGIN_REQUIRED"
    lab.tick(T)
    assert plans.resume_after_login(lab.path, "a", now=T + DAY - 120)
    lab.mode = "ok"
    lab.tick(T + DAY - 60)
    lab.tick(T + DAY)
    lab.tick(T + DAY + 60)
    assert [s[-1] for s in lab.calls if s[2] >= T + DAY] == ["招生", "推免"]
    assert lab.check() == (1, T + 2 * DAY, None)


def test_lock_change_during_write(lab):
    rule = lab.fail()
    assert plans.resume_after_login(lab.path, "a", now=T + 30)

    async def collect(*_):
        plans.save(
            lab.path,
            "a",
            "diandian",
            rule.model_copy(update={"enabled": False}),
            T + 61,
        )
        return [
            (
                "late",
                "过时消息",
                "https://www.xiaohongshu.com/explore/" + "c" * 24,
                "消息",
            )
        ]

    lab.dispatch(
        lab.path,
        None,
        collect,
        clock=lambda: T + 60,
        owner_active=lambda _: True,
        lane="xiaohongshu",
    )
    with plans.connect(lab.path) as db:
        assert not db.execute("select 1 from keyword_deliveries").fetchone()
        assert not db.execute("select 1 from keyword_login_resume").fetchone()


def test_settled_then_second_real_failure(lab):
    lab.fail()
    assert plans.resume_after_login(lab.path, "a", now=T + 30)
    lab.tick(T + 60)
    lab.mode = "DIANDIAN_LOGIN_REQUIRED"
    lab.tick(T + DAY)
    assert plans.resume_after_login(lab.path, "a", now=T + DAY + 30)
    lab.mode = "ok"
    lab.tick(T + DAY + 60)
    assert lab.check() == (1, T + 2 * DAY, None)


def test_slow_recovery_does_not_eat_next_slot(lab):
    lab.fail()
    assert plans.resume_after_login(lab.path, "a", now=T + DAY - 90)
    times = iter([T + DAY - 60, T + DAY + 30])

    async def slow(*_):
        return []

    lab.dispatch(
        lab.path,
        None,
        slow,
        clock=lambda: next(times),
        owner_active=lambda _: True,
        lane="xiaohongshu",
    )
    assert lab.check() == (0, T + DAY, None)
    lab.tick(T + DAY + 60)
    assert lab.check() == (1, T + 2 * DAY, None)


@pytest.mark.parametrize("near_slot", [False, True])
def test_busy_and_deadline(lab, near_slot):
    lab.fail()
    now = T + DAY - 120 if near_slot else T + 120
    assert plans.resume_after_login(lab.path, "a", now=now - 10)
    lab.mode = "DIANDIAN_AUTH_WINDOW_OPEN"
    lab.tick(now)
    assert not plans.resume_after_login(lab.path, "a", now=now + 20)
    lab.mode = "ok"
    at = min(now + 300, T + DAY)
    lab.tick(at - 1)
    assert len(lab.calls) == 3
    lab.tick(at)
    lab.tick(at)
    assert lab.check() == (1, T + DAY * (2 if near_slot else 1), None)


@pytest.mark.parametrize(
    "error",
    [
        "DIANDIAN_LOGIN_REQUIRED",
        "DIANDIAN_VERIFICATION_REQUIRED",
        "DIANDIAN_ACCOUNT_RESTRICTED",
    ],
)
def test_no_loop_on_rejected_recovery(lab, error):
    lab.fail()
    assert plans.resume_after_login(lab.path, "a", now=T + 15)
    lab.mode = error
    lab.tick(T + 60)
    for i in range(5):
        assert not plans.resume_after_login(lab.path, "a", now=T + 120 + i)
        lab.tick(T + 120 + i)
    assert lab.check() == (0, T + DAY, error)
    lab.mode = "ok"
    lab.tick(T + DAY)
    assert lab.check() == (1, T + 2 * DAY, None)


@pytest.mark.parametrize("action", ["pause", "switch", "inactive"])
def test_revocation(lab, action):
    rule = lab.fail()
    assert plans.resume_after_login(lab.path, "a", now=T + 5)
    if action == "pause":
        plans.save(
            lab.path,
            "a",
            "diandian",
            rule.model_copy(update={"enabled": False}),
            T + 10,
        )
    if action == "switch":
        plans.save(lab.path, "a", "xiaohongshu", rule, T + 10)
    if action == "inactive":
        lab.active = False
    lab.tick(T + 60)
    with plans.connect(lab.path) as db:
        assert not db.execute("select 1 from keyword_deliveries").fetchone()


def test_multiple_keywords(lab):
    lab.add(words=["招生", "推免", "直博"])
    for i in range(3):
        lab.tick(T - 600 + i * 60)
    lab.mode = "DIANDIAN_LOGIN_REQUIRED"
    lab.tick(T)
    assert plans.resume_after_login(lab.path, "a", now=T + 35)
    lab.mode = "ok"
    for i in range(4):
        lab.tick(T + 60 + i * 60)
    assert lab.check() == (1, T + DAY, None)
    assert [r[-1] for r in lab.calls[4:]] == ["招生", "推免", "直博"]


def test_failed_first_baseline_cannot_import_old_articles(lab):
    lab.add()
    lab.mode = "DIANDIAN_LOGIN_REQUIRED"
    lab.tick(T - 600)
    assert plans.resume_after_login(lab.path, "a", now=T - 550)
    assert not plans.resume_after_login(lab.path, "a", now=T - 549)

    async def prior(*_):
        return [
            (
                "a" * 24,
                "历史文章",
                "https://www.xiaohongshu.com/explore/" + "a" * 24,
                "消息",
            )
        ]

    lab.dispatch(
        lab.path,
        None,
        prior,
        clock=lambda: T - 530,
        owner_active=lambda _: True,
        lane="xiaohongshu",
    )
    assert lab.check() == (0, T, None)
    lab.mode = "ok"
    lab.tick(T)
    lab.tick(T + DAY)
    assert lab.check()[0] == 0


def test_partial_preparation_skips_ready_words_until_scheduled(lab):
    lab.add(words=["招生", "推免"])
    lab.tick(T - 600)
    lab.mode = "DIANDIAN_LOGIN_REQUIRED"
    lab.tick(T - 540)
    assert plans.resume_after_login(lab.path, "a", now=T - 480)
    lab.mode = "ok"
    lab.tick(T - 420)
    lab.tick(T - 360)
    assert [c[-1] for c in lab.calls] == ["招生", "推免", "推免"]
    assert lab.check() == (0, T, None)
    lab.tick(T)
    lab.tick(T + 60)
    assert lab.check() == (1, T + DAY, None)


def test_preparation_failure_after_login_cannot_busy_loop(lab):
    lab.add(words=["招生", "推免"])
    lab.tick(T - 600)
    lab.mode = "DIANDIAN_LOGIN_REQUIRED"
    lab.tick(T - 540)
    assert plans.resume_after_login(lab.path, "a", now=T - 480)
    lab.tick(T - 420)
    assert not plans.resume_after_login(lab.path, "a", now=T - 360)
    lab.tick(T - 300)
    assert len(lab.calls) == 3


def test_long_held_authorization_can_only_wake_after_confirmed_close(lab):
    lab.add()
    lab.tick(T - 600)
    lab.mode = "DIANDIAN_AUTH_WINDOW_OPEN"
    lab.tick(T)
    lab.tick(T + 300)
    assert not plans.resume_after_login(lab.path, "a", now=T + 310)
    assert plans.resume_after_login(lab.path, "a", now=T + 320, window_closed=True)
    lab.mode = "ok"
    lab.tick(T + 360)
    assert lab.check() == (1, T + DAY, None)


def test_upgrade_wakes_old_interrupted_scan_once(lab):
    lab.fail()
    with plans.connect(lab.path) as db:
        db.execute("DROP TABLE keyword_login_resume")
        db.execute("DROP TABLE keyword_login_signals")
    assert plans.resume_after_login(lab.path, "a", now=T + 10)
    lab.mode = "DIANDIAN_LOGIN_REQUIRED"
    lab.tick(T + 60)
    assert not plans.resume_after_login(lab.path, "a", now=T + 70)
    assert lab.check() == (0, T + DAY, "DIANDIAN_LOGIN_REQUIRED")


@pytest.mark.parametrize("reason,expected", [
    ("DIANDIAN_LOGIN_REQUIRED", 1), ("DIANDIAN_AUTH_WINDOW_OPEN", 1),
    ("DIANDIAN_VERIFICATION_REQUIRED", 0), ("DIANDIAN_ACCOUNT_RESTRICTED", 0),
])
def test_login_before_worker_returns_only_applies_to_that_claim(lab, reason, expected):
    lab.add()
    lab.tick(T - 600)

    async def finish_late(*_):
        plans.resume_after_login(lab.path, "a", now=T + 1, window_closed=True)
        raise WebError(reason)

    lab.dispatch(lab.path, None, finish_late, clock=lambda: T, owner_active=lambda _: True)
    lab.tick(T + 60)
    assert lab.check()[0] == expected
    lab.mode = "DIANDIAN_LOGIN_REQUIRED"
    lab.tick(T + DAY)
    count = len(lab.calls)
    lab.tick(T + DAY + 60)
    assert len(lab.calls) == count
