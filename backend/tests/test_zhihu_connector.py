import asyncio

import httpx2
import pytest

from baoyan.modules.zhihu.connector import ZhihuSearch, ZhihuSearchError


ANSWER = {
    "Title": "化工夏令营面经",
    "ContentType": "Answer",
    "ContentID": "42",
    "ContentText": "知乎搜索返回的摘要",
    "Url": "https://www.zhihu.com/question/1/answer/42?utm_medium=openapi_platform",
    "AuthorName": "示例作者",
    "CreateTime": 1720000000,
    "EditTime": 1730000000,
}


def _response(data):
    return httpx2.Response(200, json={"Code": 0, "Data": data})


def _quota(remaining=1):
    return _response([{"APIID": "zhihu_search", "RemainingQuota": remaining}])


def _source(handler):
    return ZhihuSearch("synthetic-secret", transport=httpx2.MockTransport(handler))


@pytest.mark.asyncio
async def test_search_keeps_attribution_and_labels_only_indexed_excerpt():
    requests = []

    def handler(request):
        assert request.url.host == "developer.zhihu.com"
        assert request.headers["Authorization"] == "Bearer synthetic-secret"
        assert request.headers["X-Request-Timestamp"].isdigit()
        assert request.method == "GET"
        requests.append(request)
        if request.url.path == "/api/v1/quota":
            assert dict(request.url.params) == {"APIIDs": "zhihu_search"}
            return _quota()
        assert request.url.path == "/api/v1/content/zhihu_search"
        assert dict(request.url.params) == {"Query": "化工 夏令营", "Count": "2"}
        return _response({"Items": [
            {**ANSWER, "ContentID": "ignored", "Url": "https://www.zhihu.com@elsewhere.test/question/1"},
            ANSWER,
            ANSWER,
            {**ANSWER, "ContentType": "Article", "ContentID": "43", "Url": "https://zhuanlan.zhihu.com/p/43"},
            {**ANSWER, "ContentID": "44", "Url": "https://www.zhihu.com/question/1/answer/44"},
        ]})

    records = await _source(handler).search("  化工 夏令营 ", count=2)
    assert len(requests) == 2
    assert [hit.id for hit in records] == ["zhihu:answer:42", "zhihu:article:43"]
    first = records[0]
    assert first.url == ANSWER["Url"]
    assert first.author == ANSWER["AuthorName"]
    assert first.excerpt == ANSWER["ContentText"]
    assert (first.created_at, first.edited_at) == (1720000000, 1730000000)
    assert first.evidence_level == "search_excerpt" and first.detail_read is False


@pytest.mark.asyncio
@pytest.mark.parametrize("remaining", [0, -1, True, "1", None])
async def test_unknown_or_spent_quota_never_triggers_search(remaining):
    def handler(request):
        assert request.url.path == "/api/v1/quota"
        return _quota(remaining)

    with pytest.raises(ZhihuSearchError, match="ZHIHU_FREE_QUOTA_UNAVAILABLE"):
        await _source(handler).search("化工")


@pytest.mark.asyncio
async def test_authentication_error_discards_provider_message():
    def handler(request):
        assert request.url.path == "/api/v1/quota"
        return httpx2.Response(200, json={"Code": 20001, "Message": "provider detail synthetic-secret"})

    with pytest.raises(ZhihuSearchError, match=r"^ZHIHU_API_20001$"):
        await _source(handler).search("化工")


@pytest.mark.asyncio
async def test_redirect_cannot_send_secret_outside_official_host():
    def handler(request):
        assert request.url.host == "developer.zhihu.com"
        return httpx2.Response(307, headers={"Location": "https://elsewhere.test/quota"})

    with pytest.raises(ZhihuSearchError, match=r"^ZHIHU_HTTP_307$"):
        await _source(handler).search("化工")


@pytest.mark.asyncio
@pytest.mark.parametrize("query,count", [("", 1), ("字" * 201, 1), ("化工", 11), ("化工", 0), ("化工", True)])
async def test_rejects_out_of_bounds_before_network(query, count):
    def handler(request):
        pytest.fail("invalid request used the network")

    with pytest.raises(ValueError):
        await _source(handler).search(query, count=count)


@pytest.mark.asyncio
async def test_concurrent_searches_precheck_one_at_a_time():
    remaining = 1

    async def handler(request):
        nonlocal remaining
        if request.url.path == "/api/v1/quota":
            return _quota(remaining)
        await asyncio.sleep(0)
        remaining -= 1
        return _response({"Items": [ANSWER]})

    search = _source(handler)
    outcome = await asyncio.gather(search.search("化工"), search.search("面经"), return_exceptions=True)
    assert len(outcome[0]) == 1
    assert isinstance(outcome[1], ZhihuSearchError)
    assert str(outcome[1]) == "ZHIHU_FREE_QUOTA_UNAVAILABLE"
    assert remaining == 0


def test_source_is_optional(monkeypatch):
    monkeypatch.delenv("ZHIHU_ACCESS_SECRET", raising=False)
    assert ZhihuSearch.from_environment() is None
    monkeypatch.setenv("ZHIHU_ACCESS_SECRET", "synthetic-secret")
    assert isinstance(ZhihuSearch.from_environment(), ZhihuSearch)
