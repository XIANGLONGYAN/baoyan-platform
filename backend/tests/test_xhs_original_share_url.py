"""Keep the exact caller-supplied share URL in a link-read result."""
import asyncio
from baoyan.modules.information_search.xhs_queue import run_link_task
from baoyan.modules.xiaohongshu.library import xhs_link_body


def test_link_task_retains_original_share_query(monkeypatch):
    url = "https://www.xiaohongshu.com/explore/" + "a" * 24 + "?xsec_source=pc_share&share_id=synthetic%2Bvalue&empty="
    observed = []

    async def collect(address, *, owner, recovery_hint):
        assert address == url and owner == "alice"
        return "verified title", "verified body"

    async def progress(stage, result):
        observed.append((stage, result.sources[0].source_url))

    monkeypatch.setattr(xhs_link_body, "collect_link", collect)
    result = asyncio.run(run_link_task(url, None, owner="alice", store=object(), on_progress=progress))
    assert result.status == "succeeded"
    assert result.result.sources[0].source_url == url
    assert observed == [("collecting", url)]
