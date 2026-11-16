import importlib.util
import json
import sys
from pathlib import Path


examples = Path(__file__).parents[1] / "examples"
sys.path.insert(0, str(examples))
spec = importlib.util.spec_from_file_location("comment_workflow", examples / "comment_workflow.py")
workflow = importlib.util.module_from_spec(spec)
spec.loader.exec_module(workflow)


def test_manifest_deduplicates_repeated_posts_and_prioritizes_reviewed(tmp_path):
    captures = tmp_path / "captures"
    captures.mkdir()
    first, second = "a" * 24, "b" * 24
    roster = {"mentors": {
        "one": {"school": "school", "name": "A", "posts": [
            {"note_id": first, "status": "target_identity_unconfirmed"},
            {"note_id": second, "status": "evaluated"},
        ]},
        "two": {"school": "school", "name": "B", "posts": [
            {"note_id": second, "status": "evaluated"},
        ]},
    }}
    source = tmp_path / "roster.json"
    source.write_text(json.dumps(roster), encoding="utf-8")
    assert [r["note_id"] for r in workflow.candidates(source, captures, 30)] == [second, first]
    assert len(workflow.candidates(source, captures, 1)) == 1
    (captures / f"{second}.json").write_text("{}")
    assert [r["note_id"] for r in workflow.candidates(source, captures, 30)] == [first]
