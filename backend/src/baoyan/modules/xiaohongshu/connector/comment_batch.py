"""Collect exact notes with the isolated, patched XHS collector; no model required."""

import argparse
import json
import math
import re
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

NOTE_ID = re.compile(r"[0-9a-f]{24}")


class Paused(Exception):
    """A safe, public reason for stopping the batch."""


def classify(status, payload):
    # Inspect upstream errors only. Success bodies may contain these words in comments.
    raw = json.dumps(payload, ensure_ascii=False).lower()
    if any(s in raw for s in ("安全验证", "captcha", "verification_required", "verify your identity")):
        return "verification_required"
    if status == 401 or any(s in raw for s in ("未登录", "login_required", "请先登录")):
        return "login_required"
    if status == 429 or any(s in raw for s in ("限流", "too many requests", "操作频繁", "rate_limit")):
        return "rate_limited"
    if status == 403:
        return "access_restricted"
    return "collector_error"


class Collector:
    def __init__(self, port, token, gap):
        self.url = f"http://127.0.0.1:{port}/api/v1/"
        self.token = token
        self.gap = gap
        self.last_end = None
        self.requests = 0

    def __call__(self, route, payload=None):
        if self.last_end is not None:
            time.sleep(max(0, self.gap - (time.monotonic() - self.last_end)))
        request = Request(
            self.url + route,
            data=None if payload is None else json.dumps(payload).encode(),
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
        )
        self.requests += 1
        try:
            with urlopen(request, timeout=600) as response:
                result = json.load(response)
        except HTTPError as exc:
            try:
                failure = json.load(exc)
            except (ValueError, UnicodeError):
                failure = {}
            # A rejected collector bearer is distinct from an expired site session.
            if exc.code == 401 and "unauthorized" in str(failure).lower():
                raise Paused("collector_auth_failed") from None
            raise Paused(classify(exc.code, failure)) from None
        except TimeoutError:
            raise Paused("collector_request_timeout") from None
        except URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise Paused("collector_request_timeout") from None
            raise Paused("collector_unreachable") from None
        except (ValueError, UnicodeError):
            raise Paused("invalid_response") from None
        finally:
            self.last_end = time.monotonic()
        if not isinstance(result, dict):
            raise Paused("invalid_response")
        if result.get("success") is not True:
            raise Paused(classify(None, result))
        if not isinstance(result.get("data"), dict):
            raise Paused("invalid_response")
        return result["data"]


def comment_metrics(detail, note_id):
    note = detail.get("note")
    if not isinstance(note, dict) or note.get("noteId") != note_id:
        raise Paused("note_identity_unconfirmed")
    comments = detail.get("comments")
    if (detail.get("commentEndReached") is not True
            or not isinstance(comments, dict) or comments.get("hasMore") is not False):
        raise Paused("comment_end_unconfirmed")
    items = comments.get("list")
    if items is None:
        items = []
    if not isinstance(items, list):
        raise Paused("invalid_response")
    reply_count = reply_gaps = 0
    for thread in items:
        if not isinstance(thread, dict) or not isinstance(thread.get("content"), str):
            raise Paused("invalid_response")
        replies = thread.get("subComments")
        if replies is None:
            replies = []
        if not isinstance(replies, list) or any(
            not isinstance(reply, dict) or not isinstance(reply.get("content"), str)
            for reply in replies
        ):
            raise Paused("invalid_response")
        reply_count += len(replies)
        reply_gaps += str(thread.get("subCommentCount")) != str(len(replies))
    return {"comments": len(items), "replies": reply_count, "reply_gaps": reply_gaps}


def atomic_json(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def collect(targets, client, directory, limit):
    """Write one checkpoint per note; on restart skip validated completed files."""
    pending = []
    completed = 0
    for target in targets:
        note_id = target["note_id"]
        path = directory / f"{note_id}.json"
        if path.exists():
            try:
                cached = json.loads(path.read_text(encoding="utf-8"))
                if comment_metrics(cached["detail"], note_id)["reply_gaps"] == 0:
                    completed += 1
                    continue
            except (ValueError, KeyError, TypeError, AttributeError, Paused):
                pass
        pending.append((path.stat().st_mtime if path.exists() else 0, target))
    # Give unattempted notes a turn even when an earlier note stays unavailable.
    pending.sort(key=lambda pair: pair[0])
    report = {"skipped_completed": completed, "collected": [], "pending": len(pending)}
    try:
        if pending and client("login/status").get("is_logged_in") is not True:
            raise Paused("login_required")
        for _, target in pending[:limit]:
            note_id = target["note_id"]
            report["active_note"] = note_id
            data = client("feeds/search", {"keyword": target["query"]})
            feeds = data.get("feeds")
            if feeds is None and data.get("count") == 0:
                feeds = []
            if not isinstance(feeds, list):
                raise Paused("invalid_response")
            token = next((feed.get("xsecToken") for feed in feeds
                          if isinstance(feed, dict) and feed.get("id") == note_id
                          and isinstance(feed.get("xsecToken"), str) and feed["xsecToken"]), None)
            if token is None:
                # This note may be inaccessible or absent from the current search page.
                result = {"note_id": note_id, "status": "target_not_in_search"}
                path = directory / f"{note_id}.json"
                if path.exists():
                    path.touch()
                else:
                    atomic_json(path, {"result": result})
                report["collected"].append(result)
                continue
            started = time.monotonic()
            response = client("feeds/detail", {
                "feed_id": note_id, "xsec_token": token,
                "load_all_comments": True,
                "comment_config": {
                    "click_more_replies": True, "max_replies_threshold": -1,
                    "max_comment_items": -1, "scroll_speed": "normal",
                },
            })
            detail = response.get("data")
            if not isinstance(detail, dict):
                raise Paused("invalid_response")
            metrics = comment_metrics(detail, note_id)
            status = "reply_coverage_incomplete" if metrics["reply_gaps"] else "complete"
            result = {"note_id": note_id, "status": status, **metrics,
                      "seconds": round(time.monotonic() - started, 2)}
            atomic_json(directory / f"{note_id}.json", {"result": result, "detail": detail})
            report["collected"].append(result)
            if status == "complete":
                report["pending"] -= 1
        report.pop("active_note", None)
        report["status"] = "batch_finished"
    except Paused as exc:
        report["status"] = str(exc)
    report["requests"] = client.requests
    atomic_json(directory / "batch-status.json", report)
    return report


def load_targets(path):
    targets = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(targets, list) or not targets:
        raise ValueError("expected a nonempty JSON array")
    unique = {}
    for row in targets:
        if (not isinstance(row, dict) or not isinstance(row.get("note_id"), str)
                or not NOTE_ID.fullmatch(row["note_id"]) or not isinstance(row.get("query"), str)
                or not row["query"].strip()):
            raise ValueError("each target needs a valid note_id and nonempty query")
        unique.setdefault(row["note_id"], row)
    return list(unique.values())


def main():
    import fcntl  # Runs next to the isolated Linux/WSL collector.
    import os

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("targets", type=Path)
    parser.add_argument("--session-dir", type=Path, required=True, help="Private directory containing token")
    parser.add_argument("--port", type=int, default=18173)
    parser.add_argument("--gap", type=float, default=10, help="Seconds between collector requests")
    parser.add_argument("--limit", type=int, default=3, help="Maximum pending notes this run")
    args = parser.parse_args()
    if not math.isfinite(args.gap) or args.gap <= 0 or args.limit <= 0 or not 0 < args.port < 65536:
        parser.error("provide a positive gap and limit and a valid port")
    try:
        targets = load_targets(args.targets)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    os.umask(0o077)
    session = args.session_dir.resolve()
    token = (session / "token").read_text(encoding="utf-8").strip()
    if not token:
        parser.error("the collector token file is empty")
    directory = session / "comment-batch"
    directory.mkdir(mode=0o700, exist_ok=True)
    with (directory / "batch.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(json.dumps({"status": "batch_already_running"}))
            return 2
        report = collect(targets, Collector(args.port, token, args.gap), directory, args.limit)
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["status"] == "batch_finished" and not report["pending"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
