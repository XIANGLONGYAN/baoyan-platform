"""Compare initial and expanded comments on one exact Xiaohongshu note."""

import argparse
import asyncio
import json
import re
from time import perf_counter


async def verify(args, report):
    from baoyan.modules.xiaohongshu.connector import ConnectorError, XiaohongshuClient
    from baoyan.modules.xiaohongshu.connector.schemas import ReadNoteInput, SearchInput

    if not hasattr(XiaohongshuClient, "read_note_to_comment_end"):
        report["status"] = "connector_patch_missing"
        return
    try:
        async with XiaohongshuClient.from_env() as client:
            report["stage"] = "login"
            report["login"] = (await client.check_login())["status"]
            if report["login"] != "logged_in":
                report["status"] = "login_unconfirmed"
                return
            report["stage"] = "search"
            result = await client.search(SearchInput(keyword=f"{args.school} {args.mentor}", limit=20))
            note = next((n for n in result["notes"] if n["note_id"] == args.note_id), None)
            if not note or not note["can_read_detail"]:
                report["status"] = "target_not_readable_in_search_results"
                return
            ref = note["note_ref"]
            report["stage"] = "initial_read"
            start = perf_counter()
            initial = await client.read_note(
                ReadNoteInput(note_ref=ref, include_comments=True, comment_limit=20)
            )
            report["initial_count"] = len(initial["comments"])
            report["initial_seconds"] = round(perf_counter() - start, 2)
            report["stage"] = "expanded_read"
            start = perf_counter()
            expanded = (await client.read_note_to_comment_end(ref))["comments"]
            report["expanded_seconds"] = round(perf_counter() - start, 2)
            report["end_confirmed"] = True
            report["expanded_count"] = len(expanded)
            report["reply_count"] = sum(len(c["replies"]) for c in expanded)
            report["threads_with_unconfirmed_reply_coverage"] = sum(
                not c["replies_complete"] for c in expanded
            )
            report["status"] = (
                "pagination_verified" if len(expanded) > max(20, report["initial_count"])
                else "end_verified_sample_too_small"
            )
    except ConnectorError as exc:
        report["status"] = "connector_error"
        report["error_code"] = exc.code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("school", help="Full university name")
    parser.add_argument("mentor")
    parser.add_argument("note_id", help="Exact expected note ID, without URL parameters")
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9a-f]{24}", args.note_id):
        parser.error("note_id must be 24 lowercase hexadecimal characters")
    report = {"note_id": args.note_id, "end_confirmed": False, "model_calls": 0}
    asyncio.run(verify(args, report))
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["status"] == "pagination_verified" else 1


if __name__ == "__main__":
    raise SystemExit(main())
