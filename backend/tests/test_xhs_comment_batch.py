import json

import pytest

from baoyan.modules.xiaohongshu.connector.comment_batch import Paused, classify, collect, comment_metrics


FIRST, SECOND = "a" * 24, "b" * 24


def detail(note_id, *, end=True, replies=1):
    return {
        "note": {"noteId": note_id},
        "commentEndReached": end,
        "comments": {"hasMore": not end, "list": [
            {"content": "thread", "subCommentCount": str(replies),
             "subComments": [{"content": "reply"}]},
        ]},
    }


class FakeCollector:
    def __init__(self, pause_on=None):
        self.requests = 0
        self.searched = []
        self.pause_on = pause_on

    def __call__(self, route, payload=None):
        self.requests += 1
        if route == "login/status":
            return {"is_logged_in": True}
        if route == "feeds/search":
            note_id = payload["keyword"]
            self.searched.append(note_id)
            if note_id == self.pause_on:
                raise Paused("verification_required")
            return {"feeds": [{"id": note_id, "xsecToken": "dummy"}]}
        assert route == "feeds/detail"
        config = payload["comment_config"]
        assert config["max_comment_items"] == config["max_replies_threshold"] == -1
        assert config["click_more_replies"] is True
        return {"data": detail(payload["feed_id"])}


def test_verification_pauses_batch_and_restart_skips_completed_note(tmp_path):
    targets = [{"note_id": note_id, "query": note_id} for note_id in (FIRST, SECOND)]
    first_run = collect(targets, FakeCollector(pause_on=SECOND), tmp_path, 2)
    assert first_run["status"] == "verification_required"
    assert first_run["active_note"] == SECOND
    assert json.loads((tmp_path / f"{FIRST}.json").read_text())["result"]["replies"] == 1
    assert not (tmp_path / f"{SECOND}.json").exists()

    resumed = FakeCollector()
    result = collect(targets, resumed, tmp_path, 2)
    assert resumed.searched == [SECOND]
    assert result["skipped_completed"] == 1
    assert result["pending"] == 0
    assert collect(targets, FakeCollector(), tmp_path, 2)["requests"] == 0


def test_unconfirmed_end_and_missing_replies_are_not_complete():
    with pytest.raises(Paused, match="comment_end_unconfirmed"):
        comment_metrics(detail(FIRST, end=False), FIRST)
    assert comment_metrics(detail(FIRST, replies=2), FIRST)["reply_gaps"] == 1


@pytest.mark.parametrize(("status", "body", "expected"), [
    (500, {"error": "需要进行安全验证"}, "verification_required"),
    (500, {"error": "请先登录"}, "login_required"),
    (429, {}, "rate_limited"),
    (403, {}, "access_restricted"),
])
def test_distinguishes_platform_failures(status, body, expected):
    assert classify(status, body) == expected


def test_long_read_timeout_is_distinct_from_connection_failure(monkeypatch):
    from baoyan.modules.xiaohongshu.connector import comment_batch
    def timeout(request, *, timeout):
        assert timeout == 600
        raise TimeoutError()
    monkeypatch.setattr(comment_batch, "urlopen", timeout)
    client = comment_batch.Collector(18173, "synthetic", 10)
    with pytest.raises(Paused, match="collector_request_timeout"):
        client("feeds/detail", {"feed_id": FIRST})
