import json
from uuid import uuid4

import httpx
import pytest

from baoyan.modules.xiaohongshu.library import organization
from baoyan.web import LIBRARY_TEXT_BODY_BYTES, MAX_BODY_BYTES
from test_web import HEADERS, web


BASE = "/web-api/information-library"
JSON_HEADERS = {**HEADERS, "Content-Type": "application/json"}


def send(client, method, path, data, streamed):
    async def chunks():
        yield data[:32001]
        yield data[32001:]

    async def send_stream():
        # Sync TestClient joins iterables before emitting an ASGI request event.
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=client.app),
            base_url=str(client.base_url),
            cookies=dict(client.cookies),
        ) as sender:
            return await sender.request(
                method, BASE + path, headers=JSON_HEADERS, content=chunks()
            )

    if streamed:
        response = client.portal.call(send_stream)
        assert response.request.headers["transfer-encoding"] == "chunked"
    else:
        response = client.request(
            method, BASE + path, headers=JSON_HEADERS, content=data
        )
    assert ("content-length" in response.request.headers) == (not streamed)
    return response


@pytest.mark.parametrize("streamed", [False, True])
def test_full_length_library_text_round_trips_on_both_routes(
    web, monkeypatch, streamed
):
    client = web[0]
    monkeypatch.setattr(organization, "read_public_link", lambda snapshot: snapshot)
    for char, escaped in [("研", False), ("𠀀", False), ("𠀀", True)]:

        def encode(payload):
            return json.dumps(payload, ensure_ascii=escaped).encode()

        url = "https://mp.weixin.qq.com/s/" + uuid4().hex
        text = char * 40000
        too_long = send(
            client,
            "POST",
            "/links",
            encode({"url": url, "text": text + char}),
            streamed,
        )
        assert too_long.status_code == 422
        saved = send(
            client, "POST", "/links", encode({"url": url, "text": text}), streamed
        )
        assert saved.status_code == 200
        item = saved.json()
        assert (
            client.get(BASE + "/items/" + item["id"], headers=HEADERS).json()[
                "snapshot"
            ]["text"]
            == text
        )

        empty = client.post(
            BASE + "/links", headers=HEADERS, json={"url": url + "a"}
        ).json()
        path = "/items/" + empty["id"] + "/body"
        assert (
            send(
                client,
                "PATCH",
                path,
                encode({"expected_revision": empty["revision"], "text": text + char}),
                streamed,
            ).status_code
            == 422
        )
        updated = send(
            client,
            "PATCH",
            path,
            encode({"expected_revision": empty["revision"], "text": text}),
            streamed,
        )
        assert updated.status_code == 200
        entry = client.get(BASE + "/items/" + empty["id"], headers=HEADERS).json()
        assert (
            entry["snapshot"]["text"] == text
            and entry["revision"] == empty["revision"] + 1
        )


@pytest.mark.parametrize("streamed", [False, True])
def test_library_text_byte_exception_is_limited_to_two_routes(web, streamed):
    identifier = str(uuid4())
    body_path = f"/items/{identifier}/body"
    for method, path in [("POST", "/links"), ("PATCH", body_path)]:
        assert (
            send(
                web[0], method, path, b" " * (LIBRARY_TEXT_BODY_BYTES + 1), streamed
            ).status_code
            == 413
        )
    for method, path in [
        ("PATCH", "/links"),
        ("POST", body_path),
        ("POST", "/links-other"),
        ("PATCH", f"/items/{identifier}"),
        ("PATCH", body_path + "/extra"),
        ("PATCH", "/items/not-a-uuid/body"),
        ("POST", "/items"),
        ("POST", "/folders"),
    ]:
        assert (
            send(
                web[0], method, path, b" " * (MAX_BODY_BYTES + 1), streamed
            ).status_code
            == 413
        )

@pytest.mark.parametrize("streamed", [False, True])
def test_maximum_batch_move_and_rollback(web, streamed):
    from baoyan.web import LIBRARY_MOVE_BODY_BYTES

    client = web[0]
    store = client.app.state.information_library
    owner = web[-1]["id"]
    folder = client.post(BASE + "/folders", headers=HEADERS, json={"name": "batch"}).json()["id"]
    ids = [str(uuid4()) for _ in range(2000)]
    with store.db() as db:
        db.executemany(
            "INSERT INTO information_items VALUES(?, ?, ?, 'wechat', '{}', 1, 1, '[]', '', '', '', '')",
            [(identifier, owner, identifier) for identifier in ids],
        )

    def move(batch, destination):
        return send(client, "POST", "/move", json.dumps({"ids": batch, "folder_id": destination}).encode(), streamed)

    assert move(ids, folder).status_code == 204
    assert move(ids + [str(uuid4())], None).status_code == 422
    assert move(ids[:-1] + [str(uuid4())], None).status_code == 409
    with store.db() as db:
        assert {r[0] for r in db.execute("SELECT item_id FROM library_placements WHERE folder_id=?", (folder,))} == set(ids)
    assert send(client, "POST", "/move", b" " * (LIBRARY_MOVE_BODY_BYTES + 1), streamed).status_code == 413
    assert send(client, "PATCH", "/move", b" " * (MAX_BODY_BYTES + 1), streamed).status_code == 413
