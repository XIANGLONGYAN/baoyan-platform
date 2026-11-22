"""Convert individually reviewed Xiaohongshu comments into a knowledge-base batch."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

from tempfile import NamedTemporaryFile

from update_mentor_kb import CLASSIFICATION, MASTER, REVIEWS, SOURCES, indexed, read_jsonl, reject_constant


def convert(snapshot, approvals):
    mentors = indexed(snapshot["mentors"], ("id",))
    posts = indexed(snapshot["posts"], ("note_id",))
    links = indexed(snapshot["mentor_sources"], ("mentor_id", "note_id", "version"))
    seen = set()
    for approval in approvals:
        expansion_id = approval["expansion_mentor_id"]
        note_id = approval["note_id"]
        version = approval["version"]
        comment_id = approval["source_comment_id"]
        mentor = mentors[(expansion_id,)]
        if (approval["name"], approval["institution"]) != (mentor["name"], mentor["school"]):
            raise ValueError("复核记录的姓名或机构与扩围导师不一致")
        if not re.fullmatch(r"[0-9a-f]{24}", note_id) or not re.fullmatch(r"[a-zA-Z0-9_-]+", comment_id):
            raise ValueError("原帖或评论的稳定 ID 无效")
        link = links[(expansion_id, note_id, version)]
        if version not in posts[(note_id,)]["versions"]:
            raise ValueError("原帖版本与评论归属记录不一致")
        matches = [row for row in link["comments"] if row["source_comment_id"] == comment_id]
        if len(matches) != 1 or not matches[0]["text"].strip():
            raise ValueError("找不到唯一对应且有正文的原始评论")
        key = note_id, comment_id
        if key in seen:
            raise ValueError("复核清单重复列入同一条评论")
        seen.add(key)
        yield {
            "type": "review",
            "mentor_id": approval["mentor_id"],
            "name": approval["name"],
            "institution": approval["institution"],
            "source": "xiaohongshu.com",
            "source_teacher_id": "mentor:" + approval["mentor_id"],
            "source_review_id": f"{note_id}:{comment_id}",
            "source_url": f"https://www.xiaohongshu.com/explore/{note_id}",
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, help="统一知识库核查样稿.json")
    parser.add_argument("approvals", type=Path, help="逐条核准的评论 JSONL")
    parser.add_argument("batch", type=Path, help="生成的标准增量 JSONL")
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--apply", action="store_true", help="默认预检，传此参数执行写入")
    args = parser.parse_args()
    try:
        destination = args.batch.resolve()
        protected = [args.snapshot, args.approvals, Path(__file__), Path(__file__).with_name("update_mentor_kb.py")]
        protected += [args.data_dir / name for name in (MASTER, REVIEWS, SOURCES, CLASSIFICATION, ".mentor-kb-update.lock")]
        if destination in {path.resolve() for path in protected}:
            raise ValueError("增量输出不能覆盖输入、知识库、脚本或写入锁")
        snapshot = json.loads(args.snapshot.read_text(encoding="utf-8-sig"), parse_constant=reject_constant)
        rows = list(convert(snapshot, read_jsonl(args.approvals)))
        if not rows:
            raise ValueError("复核清单中没有可投递的评论")
        with NamedTemporaryFile(dir=destination.parent, delete=False, mode="w", encoding="utf8", newline="\n") as file:
            temporary = Path(file.name)
            for row in rows:
                file.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
        try:
            temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"转换失败：{error}\n")
    command = [
        sys.executable, "-X", "utf8", str(Path(__file__).with_name("update_mentor_kb.py")),
        str(args.batch), "--data-dir", str(args.data_dir),
    ]
    if not args.apply:
        command.append("--check")
    raise SystemExit(subprocess.run(command).returncode)


if __name__ == "__main__":
    main()
