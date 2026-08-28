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


def _create_payload() -> dict:
    return {
        "destination": {"city": "东京", "country": "日本"},
        "date_range": {"start_date": "2026-09-01", "end_date": "2026-09-05"},
        "preferences": {"interests": ["美食"], "budget_level": "medium", "pace": "moderate"},
    }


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


async def test_create_returns_generating_then_completes(client):
    cookies = await _register_and_cookies(client)

    resp = await client.post("/api/v1/trips", json=_create_payload(), cookies=cookies)
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "generating"
    assert body["destination"]["city"] == "东京"
    assert body["days"] == []

    await client.queue.flush()  # 执行后台生成

    detail = await client.get(f"/api/v1/trips/{body['id']}", cookies=cookies)
    assert detail.status_code == 200
    assert detail.json()["status"] == "draft"
    assert detail.json()["days"][0]["items"][0]["name"] == "浅草寺"


async def test_list_trips(client):
    cookies = await _register_and_cookies(client)
    await client.post("/api/v1/trips", json=_create_payload(), cookies=cookies)
    await client.post("/api/v1/trips", json=_create_payload(), cookies=cookies)

    resp = await client.get("/api/v1/trips", cookies=cookies)
    assert resp.status_code == 200
    assert len(resp.json()) == 2


async def test_update_trip_status(client):
    cookies = await _register_and_cookies(client)
    created = await client.post("/api/v1/trips", json=_create_payload(), cookies=cookies)
    trip_id = created.json()["id"]

    resp = await client.patch(
        f"/api/v1/trips/{trip_id}",
        json={"status": "confirmed"},
        cookies=cookies,
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "confirmed"


async def test_delete_trip(client):
    cookies = await _register_and_cookies(client)
    created = await client.post("/api/v1/trips", json=_create_payload(), cookies=cookies)
    trip_id = created.json()["id"]

    resp = await client.delete(f"/api/v1/trips/{trip_id}", cookies=cookies)
    assert resp.status_code == 204
    resp = await client.get(f"/api/v1/trips/{trip_id}", cookies=cookies)
    assert resp.status_code == 404


async def test_trip_requires_auth(client):
    resp = await client.post("/api/v1/trips", json=_create_payload())
    assert resp.status_code == 401


async def test_other_user_cannot_read_trip(client):
    cookies_a = await _register_and_cookies(client)
    created = await client.post(
        "/api/v1/trips", json=_create_payload(),
        cookies=cookies_a,
    )
    trip_id = created.json()["id"]

    cookies_b = await _register_and_cookies(client)
    resp = await client.get(
        f"/api/v1/trips/{trip_id}",
        cookies=cookies_b,
    )
    assert resp.status_code == 404


async def test_patch_invalid_status_returns_422(client):
    cookies = await _register_and_cookies(client)
    created = await client.post("/api/v1/trips", json=_create_payload(), cookies=cookies)
    trip_id = created.json()["id"]
    resp = await client.patch(
        f"/api/v1/trips/{trip_id}",
        json={"status": "bogus"},
        cookies=cookies,
    )
    assert resp.status_code == 422


async def test_stream_requires_auth(client):
    resp = await client.get(f"/api/v1/trips/{uuid4()}/stream")
    assert resp.status_code == 401


async def test_stream_other_user_404(client):
    cookies_a = await _register_and_cookies(client)
    created = await client.post("/api/v1/trips", json=_create_payload(), cookies=cookies_a)
    trip_id = created.json()["id"]

    cookies_b = await _register_and_cookies(client)
    resp = await client.get(f"/api/v1/trips/{trip_id}/stream", cookies=cookies_b)
    assert resp.status_code == 404


async def test_stream_terminal_trip_emits_and_closes(client):
    cookies = await _register_and_cookies(client)
    created = await client.post("/api/v1/trips", json=_create_payload(), cookies=cookies)
    trip_id = created.json()["id"]
    await client.queue.flush()  # 已生成完成 → draft

    async with client.stream("GET", f"/api/v1/trips/{trip_id}/stream", cookies=cookies) as resp:
        assert resp.status_code == 200
        events = await _all_events(resp)

    assert [e["status"] for e in events] == ["draft"]  # 首查补发终态后关闭，无后续事件
