import importlib.util
from pathlib import Path
import pytest

spec = importlib.util.spec_from_file_location(
    "comment_loop", Path(__file__).parents[1] / "examples" / "comment_agent_loop.py"
)
loop = importlib.util.module_from_spec(spec)
spec.loader.exec_module(loop)


def test_ten_comment_cap_counts_nested_replies_in_order():
    rows = loop.select_comments([
        {"content": "parent", "subComments": [{"content": str(i)} for i in range(15)]},
        {"content": "next"},
    ])
    assert len(rows) == 10
    assert rows[0]["texts"] == ["parent"]
    assert rows[-1]["texts"] == ["8"]
    assert rows[-1]["parent_context"] == "parent"


def test_quotes_cannot_be_invented_to_promote_student():
    rows = [{"id": 0, "texts": ["good teacher"]}]
    result = {"items": [{"id": 0, "label": "student", "quote": "I was their student",
                         "firsthand_quote": "my supervisor", "target_basis": "claimed"}]}
    out = loop.audit(result, rows)
    assert out["items"][0]["label"] == "lead"
    assert out["items"][0]["quote_valid"] is False


def test_model_must_classify_every_read_comment():
    with pytest.raises(ValueError):
        loop.audit({"items": []}, [{"id": 0, "texts": ["comment"]}])


def test_search_verification_error_is_classified(monkeypatch, tmp_path):
    import io
    import urllib.error
    (tmp_path / "token").write_text("synthetic-token")
    monkeypatch.setattr(loop, "PRIVATE", tmp_path)
    body = '{"code":"SEARCH_FAILED","error":"安全验证"}'.encode()
    error = urllib.error.HTTPError("http://local", 500, "error", {}, io.BytesIO(body))
    def fail(*args, **kwargs):
        raise error
    monkeypatch.setattr(loop.urllib.request, "urlopen", fail)
    with pytest.raises(urllib.error.HTTPError) as exc:
        loop.xhs("feeds/search", {"keyword": "学校 导师"})
    assert exc.value.verification_required
    assert exc.value.service_code == "SEARCH_FAILED"
