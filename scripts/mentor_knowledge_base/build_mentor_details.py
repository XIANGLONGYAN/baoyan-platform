"""Join mentor profiles and indexed reviews into a locally readable JSONL view."""
import argparse
from collections import defaultdict
import json
from pathlib import Path

from update_mentor_kb import MASTER, REVIEWS, indexed, publish, read_jsonl, render_jsonl

DETAILS = "导师详情.jsonl"


def build_details(data_dir):
    mentors = indexed(read_jsonl(data_dir / MASTER), ("id",))
    reviews = indexed(read_jsonl(data_dir / REVIEWS), ("source", "source_review_id"))
    by_mentor = defaultdict(list)
    for review in reviews.values():
        mentor_id = review["mentor_id"]
        if (mentor_id,) not in mentors:
            raise ValueError(f"评价关联了不存在的导师 ID：{mentor_id}")
        by_mentor[mentor_id].append(review)

    details = []
    for (mentor_id,), mentor in mentors.items():
        entries = by_mentor.get(mentor_id, [])
        if "reviews" in mentor:
            raise ValueError(f"主库记录已包含派生字段 reviews：{mentor_id}")
        summary = mentor["review_evidence"]
        if summary["indexed_review_count"] != len(entries):
            raise ValueError(f"导师评价摘要与评价索引条数不一致：{mentor_id}")
        details.append({**mentor, "reviews": entries})
    return details


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, required=True, help="Snapshot directory")
    args = parser.parse_args()
    target = args.data_dir / DETAILS
    try:
        details = build_details(args.data_dir)
        data = render_jsonl(details)
        changed = not target.is_file() or target.read_bytes() != data
        if changed:
            publish(target, data)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps({
        "file": DETAILS,
        "mentors": len(details),
        "reviews": sum(len(mentor["reviews"]) for mentor in details),
        "changed": changed,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
