"""Smoke and failure-path checks with synthetic faculty and review records."""
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from update_mentor_kb import CLASSIFICATION, MASTER, REVIEWS, SOURCES, apply_batch, read_jsonl


class OfflineToolsTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.files = (MASTER, CLASSIFICATION, REVIEWS, SOURCES)
        for name in self.files:
            (self.folder / name).touch()
        self.batch = self.folder / "discoveries.jsonl"
        self.db = self.folder / "official.sqlite3"
        self.identity = {"institution": "示例大学", "name": "示例教师"}
        self.profile = "https://example.org/profiles/1"
        seed = f"{self.identity['institution']}|{self.identity['name']}|{self.profile}"
        self.mentor_id = "N" + hashlib.sha256(seed.encode()).hexdigest()[:12]
        self.mentor = {
            **self.identity, "type": "mentor", "department": "示例院系", "source_url": self.profile,
        }
        self.review = {
            **self.identity, "mentor_id": self.mentor_id, "type": "review", "source": "example.org",
            "source_teacher_id": "teacher-1", "source_review_id": "review-1",
            "source_url": "https://example.org/reviews/1",
        }
        connection = sqlite3.connect(self.db)
        try:
            connection.execute("""CREATE TABLE official_directory_teachers (
                school TEXT, teacher_name TEXT, department TEXT, official_url TEXT,
                discipline TEXT, directory_url TEXT, checked_on TEXT
            )""")
            connection.execute("INSERT INTO official_directory_teachers VALUES (?, ?, ?, ?, ?, ?, ?)", (
                self.identity["institution"], self.identity["name"], self.mentor["department"],
                self.profile, "材料", "https://example.org/directory", "2026-01-01",
            ))
            connection.commit()
        finally:
            connection.close()

    def write(self, *rows):
        self.batch.write_text(
            "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8"
        )

    def snapshot(self):
        return {name: (self.folder / name).read_bytes() for name in self.files}

    def test_preview_apply_retry_and_interrupted_write(self):
        self.write(self.mentor, self.review)
        before = self.snapshot()
        preview = apply_batch(self.folder, self.batch, check=True, official_db=self.db)
        self.assertEqual(set(preview["changed_files"]), set(self.files))
        self.assertEqual(self.snapshot(), before)
        apply_batch(self.folder, self.batch, check=False, official_db=self.db)
        after = self.snapshot()
        self.assertEqual(read_jsonl(self.folder / MASTER)[0]["id"], self.mentor_id)
        category = read_jsonl(self.folder / CLASSIFICATION)[0]
        self.assertEqual((len(category), category["discipline_tags"], category["review_index_count"]), (11, ["材料"], 1))
        order = (SOURCES, REVIEWS, MASTER, CLASSIFICATION)
        for cut in range(1, len(order)):
            for index, name in enumerate(order):
                (self.folder / name).write_bytes((after if index < cut else before)[name])
            apply_batch(self.folder, self.batch, check=False, official_db=self.db)
            self.assertEqual(self.snapshot(), after)
        self.assertEqual(apply_batch(self.folder, self.batch, check=False, official_db=self.db)["changed_files"], [])

    def test_bad_batch_never_writes(self):
        before = self.snapshot()
        self.write(self.mentor, {**self.review, "name": "身份冲突"})
        with self.assertRaisesRegex(ValueError, "导师 ID、姓名和机构"):
            apply_batch(self.folder, self.batch, check=False, official_db=self.db)
        self.assertEqual(self.snapshot(), before)
        self.batch.write_text('{"ignored": NaN}\n', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "JSON 不支持"):
            apply_batch(self.folder, self.batch, check=False, official_db=self.db)
        self.assertEqual(self.snapshot(), before)

    def test_xhs_preview_refuses_protected_output(self):
        snapshot = self.folder / "capture.json"
        snapshot.write_text("{}", encoding="utf-8")
        self.write(self.mentor)
        before = self.snapshot()
        script = Path(__file__).with_name("import_xhs_reviews.py")
        result = subprocess.run(
            [sys.executable, "-X", "utf8", str(script), str(snapshot), str(self.batch),
             str(self.folder / MASTER), "--data-dir", str(self.folder)],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("增量输出不能覆盖", result.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_verified_xhs_comment_import(self):
        self.write(self.mentor)
        apply_batch(self.folder, self.batch, check=False, official_db=self.db)
        snapshot = self.folder / "capture.json"
        note_id = "a" * 24
        approval = {
            **self.identity, "expansion_mentor_id": "example", "mentor_id": self.mentor_id,
            "note_id": note_id, "version": "v1", "source_comment_id": "comment-1",
        }
        payload = {
            "mentors": [{"id": "example", "name": self.identity["name"], "school": self.identity["institution"]}],
            "posts": [{"note_id": note_id, "versions": {"v1": {}}}],
            "mentor_sources": [{
                "mentor_id": "example", "note_id": note_id, "version": "v1",
                "comments": [{"source_comment_id": "comment-1", "text": "合成示例评论"}],
            }],
        }
        snapshot.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        self.write(approval)
        before = self.snapshot()
        command = [sys.executable, "-X", "utf8", str(Path(__file__).with_name("import_xhs_reviews.py")),
                   str(snapshot), str(self.batch), str(self.folder / "converted.jsonl"),
                   "--data-dir", str(self.folder)]
        preview = subprocess.run(command, check=True, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(json.loads(preview.stdout)["review_count"], 1)
        self.assertEqual(self.snapshot(), before)
        subprocess.run([*command, "--apply"], check=True, capture_output=True, text=True, encoding="utf-8")
        after = self.snapshot()
        self.assertEqual(read_jsonl(self.folder / REVIEWS)[0]["source_review_id"], f"{note_id}:comment-1")
        replay = subprocess.run([*command, "--apply"], check=True, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(json.loads(replay.stdout)["changed_files"], [])
        self.assertEqual(self.snapshot(), after)


if __name__ == "__main__":
    unittest.main()
