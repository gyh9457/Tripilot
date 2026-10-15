import json
from uuid import uuid4


async def _register_and_cookies(client) -> dict:
    email = f"user-{uuid4().hex[:8]}@example.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "password123"},
    )
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "password123"},
    )
    return {"access_token": login.cookies["access_token"]}


async def _new_conversation(client, cookies) -> str:
    """为每个测试 seed 一个独立会话，用于必填的 conversation_id。"""
    conv = await client.post("/api/v1/conversations", json={}, cookies=cookies)
    assert conv.status_code == 201
    return conv.json()["id"]


def _create_payload(conversation_id: str) -> dict:
    return {
        "destination": {"city": "东京", "country": "日本"},
        "date_range": {"start_date": "2026-09-01", "end_date": "2026-09-05"},
        "preferences": {"interests": ["美食"], "budget_level": "medium", "pace": "moderate"},
        "conversation_id": conversation_id,
    }


async def _create_trip(client, cookies, *, conv_id: str | None = None):
    if conv_id is None:
        conv_id = await _new_conversation(client, cookies)
    return await client.post(
        "/api/v1/trips", json=_create_payload(conv_id), cookies=cookies,
        headers={"Idempotency-Key": str(uuid4())}
    )


async def _all_events(resp) -> list[dict]:
    events = []
    data = None
    async for line in resp.aiter_lines():
        if line.startswith("data:"):
            data = json.loads(line[5:].strip())
        elif line == "" and data is not None:
            events.append(data)
            data = None
    return events


async def test_create_returns_planning_then_completes(client):
    cookies = await _register_and_cookies(client)

    resp = await _create_trip(client, cookies)
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "PLANNING"
    assert body["destination"]["city"] == "东京"
    assert body["days"] == []

    await client.queue.flush()  # 执行后台生成

    detail = await client.get(f"/api/v1/trips/{body['id']}", cookies=cookies)
    assert detail.status_code == 200
    assert detail.json()["status"] == "GENERATED"
    assert detail.json()["days"][0]["items"][0]["name"] == "浅草寺"


async def test_create_trip_without_conversation_returns_422(client):
    cookies = await _register_and_cookies(client)
    payload = {
        "destination": {"city": "东京", "country": "日本"},
        "date_range": {"start_date": "2026-09-01", "end_date": "2026-09-05"},
        "preferences": {"interests": ["美食"], "budget_level": "medium", "pace": "moderate"},
    }
    resp = await client.post("/api/v1/trips", json=payload, cookies=cookies, headers={"Idempotency-Key": str(uuid4())})
    assert resp.status_code == 422


async def test_list_trips(client):
    cookies = await _register_and_cookies(client)
    await _create_trip(client, cookies)
    await client.queue.flush()
    await _create_trip(client, cookies)

    resp = await client.get("/api/v1/trips", cookies=cookies)
    assert resp.status_code == 200
    assert len(resp.json()) == 2


async def test_update_trip_status_to_generated(client):
    cookies = await _register_and_cookies(client)
    created = await _create_trip(client, cookies)
    trip_id = created.json()["id"]

    resp = await client.patch(
        f"/api/v1/trips/{trip_id}",
        json={"status": "GENERATED"},
        cookies=cookies,
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "GENERATED"


async def test_update_trip_status_to_invalid_returns_422(client):
    cookies = await _register_and_cookies(client)
    created = await _create_trip(client, cookies)
    trip_id = created.json()["id"]
    resp = await client.patch(
        f"/api/v1/trips/{trip_id}",
        json={"status": "bogus"},
        cookies=cookies,
    )
    assert resp.status_code == 422


async def test_delete_trip_soft_delete_hides(client):
    cookies = await _register_and_cookies(client)
    created = await _create_trip(client, cookies)
    trip_id = created.json()["id"]

    resp = await client.delete(f"/api/v1/trips/{trip_id}", cookies=cookies)
    assert resp.status_code == 204
    # 软删后 GET 返 404（仓储默认过滤 deleted_at IS NULL）。
    resp = await client.get(f"/api/v1/trips/{trip_id}", cookies=cookies)
    assert resp.status_code == 404


async def test_trip_requires_auth(client):
    cookies = await _register_and_cookies(client)
    conv_id = await _new_conversation(client, cookies)
    # httpx retains login cookies in its client jar; clear them to test an anonymous call.
    client.cookies.clear()
    resp = await client.post(
        "/api/v1/trips", json=_create_payload(conv_id)
    )
    assert resp.status_code == 401


async def test_other_user_cannot_read_trip(client):
    cookies_a = await _register_and_cookies(client)
    created = await _create_trip(client, cookies_a)
    trip_id = created.json()["id"]

    cookies_b = await _register_and_cookies(client)
    resp = await client.get(
        f"/api/v1/trips/{trip_id}",
        cookies=cookies_b,
    )
    assert resp.status_code == 404


async def test_stream_requires_auth(client):
    resp = await client.get(f"/api/v1/trips/{uuid4()}/stream")
    assert resp.status_code == 401


async def test_stream_other_user_404(client):
    cookies_a = await _register_and_cookies(client)
    created = await _create_trip(client, cookies_a)
    trip_id = created.json()["id"]

    cookies_b = await _register_and_cookies(client)
    resp = await client.get(f"/api/v1/trips/{trip_id}/stream", cookies=cookies_b)
    assert resp.status_code == 404


async def test_stream_terminal_trip_emits_and_closes(client):
    cookies = await _register_and_cookies(client)
    created = await _create_trip(client, cookies)
    trip_id = created.json()["id"]
    await client.queue.flush()  # 已生成完成 → generated

    async with client.stream("GET", f"/api/v1/trips/{trip_id}/stream", cookies=cookies) as resp:
        assert resp.status_code == 200
        events = await _all_events(resp)

    assert [e["status"] for e in events] == ["GENERATED"]  # 首查补发终态后关闭，无后续事件
