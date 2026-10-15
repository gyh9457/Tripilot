from uuid import uuid4


async def _register_and_cookies(client) -> dict:
    import uuid

    email = f"user-{uuid.uuid4().hex[:8]}@example.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "password123"},
    )
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "password123"},
    )
    return {"access_token": login.cookies["access_token"]}


def _create_trip_payload() -> dict:
    return {
        "destination": {"city": "东京", "country": "日本"},
        "date_range": {"start_date": "2026-09-01", "end_date": "2026-09-05"},
        "preferences": {"interests": ["美食"], "budget_level": "medium", "pace": "moderate"},
    }


async def test_create_conversation_requires_auth(client):
    resp = await client.post("/api/v1/conversations", json={})
    assert resp.status_code == 401


async def test_conversation_lifecycle(client):
    cookies = await _register_and_cookies(client)

    created = await client.post("/api/v1/conversations", json={}, cookies=cookies)
    assert created.status_code == 201
    assert created.json()["has_user_message"] is False
    conv_id = created.json()["id"]

    listed = await client.get("/api/v1/conversations", cookies=cookies)
    assert listed.status_code == 200
    assert [c["id"] for c in listed.json()] == [conv_id]
    # 空会话的摘要标题回退为「新对话」（design D6）
    assert listed.json()[0]["title"] == "新对话"
    assert listed.json()[0]["has_user_message"] is False

    m1 = await client.post(
        f"/api/v1/conversations/{conv_id}/messages",
        json={"role": "user", "content": "帮我规划东京行程"},
        cookies=cookies,
    )
    assert m1.status_code == 201
    assert m1.json()["role"] == "user"
    assert m1.json()["content"] == "帮我规划东京行程"

    await client.post(
        f"/api/v1/conversations/{conv_id}/messages",
        json={"role": "assistant", "content": "好的，已记录需求"},
        cookies=cookies,
    )

    detail = await client.get(f"/api/v1/conversations/{conv_id}", cookies=cookies)
    assert detail.status_code == 200
    msgs = detail.json()["messages"]
    assert [m["content"] for m in msgs] == ["帮我规划东京行程", "好的，已记录需求"]
    assert msgs[0]["role"] == "user"
    assert msgs[1]["role"] == "assistant"
    listed = await client.get("/api/v1/conversations", cookies=cookies)
    assert listed.json()[0]["has_user_message"] is True


async def test_get_unknown_conversation_returns_404(client):
    cookies = await _register_and_cookies(client)
    resp = await client.get(f"/api/v1/conversations/{uuid4()}", cookies=cookies)
    assert resp.status_code == 404


async def test_conversation_detail_includes_trip_id(client):
    cookies = await _register_and_cookies(client)
    conv = await client.post("/api/v1/conversations", json={}, cookies=cookies)
    conv_id = conv.json()["id"]

    # 未关联行程 → trip_id 为 None
    detail = await client.get(f"/api/v1/conversations/{conv_id}", cookies=cookies)
    assert detail.status_code == 200
    assert detail.json()["trip_id"] is None

    # 创建并关联行程 → 详情返回该行程 id
    trip_resp = await client.post(
        "/api/v1/trips",
        headers={"Idempotency-Key": str(uuid4())},
        json={**_create_trip_payload(), "conversation_id": conv_id},
        cookies=cookies,
    )
    assert trip_resp.status_code == 201
    trip_id = trip_resp.json()["id"]

    detail = await client.get(f"/api/v1/conversations/{conv_id}", cookies=cookies)
    assert detail.json()["trip_id"] == trip_id


async def test_append_message_other_user_returns_404(client):
    cookies_a = await _register_and_cookies(client)
    conv = await client.post("/api/v1/conversations", json={}, cookies=cookies_a)
    conv_id = conv.json()["id"]

    cookies_b = await _register_and_cookies(client)
    resp = await client.post(
        f"/api/v1/conversations/{conv_id}/messages",
        json={"role": "user", "content": "越权消息"},
        cookies=cookies_b,
    )
    assert resp.status_code == 404


async def test_trip_carries_conversation_id(client):
    cookies = await _register_and_cookies(client)
    conv = await client.post("/api/v1/conversations", json={}, cookies=cookies)
    conv_id = conv.json()["id"]

    trip_resp = await client.post(
        "/api/v1/trips",
        headers={"Idempotency-Key": str(uuid4())},
        json={**_create_trip_payload(), "conversation_id": conv_id},
        cookies=cookies,
    )
    assert trip_resp.status_code == 201
    assert trip_resp.json()["conversation_id"] == conv_id

    detail = await client.get(
        f"/api/v1/trips/{trip_resp.json()['id']}", cookies=cookies
    )
    assert detail.json()["conversation_id"] == conv_id


async def test_create_trip_without_conversation_id_returns_422(client):
    # 行程不能脱离会话独立存在（trip-generation spec）。
    # Pydantic 必填校验先于 use case 拦截：缺失 conversation_id → 422。
    cookies = await _register_and_cookies(client)
    trip_resp = await client.post(
        "/api/v1/trips", json=_create_trip_payload(), cookies=cookies, headers={"Idempotency-Key": str(uuid4())}
    )
    assert trip_resp.status_code == 422


async def test_create_trip_with_unknown_conversation_returns_404(client):
    cookies = await _register_and_cookies(client)
    resp = await client.post(
        "/api/v1/trips",
        headers={"Idempotency-Key": str(uuid4())},
        json={**_create_trip_payload(), "conversation_id": str(uuid4())},
        cookies=cookies,
    )
    assert resp.status_code == 404


async def test_append_message_is_pure_record_no_llm(client):
    # 设计边界（design D3）：追加消息端点只持久化，绝不触发 /trips/parse、不触发行程生成。
    # 路由实现中根本不导入 requirement extractor / planner，故结构性保证无 LLM 调用。
    cookies = await _register_and_cookies(client)
    conv = await client.post("/api/v1/conversations", json={}, cookies=cookies)
    conv_id = conv.json()["id"]

    await client.post(
        f"/api/v1/conversations/{conv_id}/messages",
        json={"role": "user", "content": "任意消息"},
        cookies=cookies,
    )

    # 纯记录：追加消息不会产出任何行程，也不会排队生成任务。
    trips = await client.get("/api/v1/trips", cookies=cookies)
    assert trips.status_code == 200
    assert trips.json() == []
    detail = await client.get(f"/api/v1/conversations/{conv_id}", cookies=cookies)
    assert [m["content"] for m in detail.json()["messages"]] == ["任意消息"]


async def test_rename_conversation_updates_title(client):
    cookies = await _register_and_cookies(client)
    conv = await client.post("/api/v1/conversations", json={}, cookies=cookies)
    conv_id = conv.json()["id"]
    await client.post(
        f"/api/v1/conversations/{conv_id}/messages",
        json={"role": "user", "content": "派生标题"},
        cookies=cookies,
    )

    renamed = await client.patch(
        f"/api/v1/conversations/{conv_id}",
        json={"title": "我的定制标题"},
        cookies=cookies,
    )
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "我的定制标题"
    assert renamed.json()["has_user_message"] is True

    listed = await client.get("/api/v1/conversations", cookies=cookies)
    assert listed.json()[0]["title"] == "我的定制标题"


async def test_rename_empty_conversation_does_not_change_message_presence(client):
    cookies = await _register_and_cookies(client)
    created = await client.post("/api/v1/conversations", json={}, cookies=cookies)
    conv_id = created.json()["id"]
    renamed = await client.patch(
        f"/api/v1/conversations/{conv_id}",
        json={"title": "东京之旅"}, cookies=cookies,
    )
    assert renamed.json()["has_user_message"] is False
    listed = await client.get("/api/v1/conversations", cookies=cookies)
    assert listed.json()[0]["title"] == "东京之旅"
    assert listed.json()[0]["has_user_message"] is False


async def test_rename_conversation_blank_title_returns_422(client):
    cookies = await _register_and_cookies(client)
    conv = await client.post("/api/v1/conversations", json={}, cookies=cookies)
    conv_id = conv.json()["id"]
    resp = await client.patch(
        f"/api/v1/conversations/{conv_id}",
        json={"title": "   "},
        cookies=cookies,
    )
    assert resp.status_code == 422


async def test_rename_unknown_conversation_returns_404(client):
    cookies = await _register_and_cookies(client)
    resp = await client.patch(
        f"/api/v1/conversations/{uuid4()}",
        json={"title": "x"},
        cookies=cookies,
    )
    assert resp.status_code == 404


async def test_delete_conversation_removes_from_list(client):
    cookies = await _register_and_cookies(client)
    conv = await client.post("/api/v1/conversations", json={}, cookies=cookies)
    conv_id = conv.json()["id"]

    deleted = await client.delete(f"/api/v1/conversations/{conv_id}", cookies=cookies)
    assert deleted.status_code == 204

    listed = await client.get("/api/v1/conversations", cookies=cookies)
    assert listed.json() == []

    detail = await client.get(f"/api/v1/conversations/{conv_id}", cookies=cookies)
    assert detail.status_code == 404


async def test_delete_unknown_conversation_returns_404(client):
    cookies = await _register_and_cookies(client)
    resp = await client.delete(f"/api/v1/conversations/{uuid4()}", cookies=cookies)
    assert resp.status_code == 404


async def test_client_conversation_id_is_idempotent_and_owned(client):
    owner = await _register_and_cookies(client)
    other = await _register_and_cookies(client)
    client_id = str(uuid4())
    payload = {"client_conversation_id": client_id}
    first = await client.post("/api/v1/conversations", json=payload, cookies=owner)
    again = await client.post("/api/v1/conversations", json=payload, cookies=owner)
    assert first.status_code == again.status_code == 201
    assert first.json()["id"] == again.json()["id"] == client_id
    assert again.json()["has_user_message"] is False
    await client.post(
        f"/api/v1/conversations/{client_id}/messages",
        json={"role": "user", "content": "新对话"}, cookies=owner,
    )
    replay = await client.post("/api/v1/conversations", json=payload, cookies=owner)
    assert replay.json()["title"] == "新对话"
    assert replay.json()["has_user_message"] is True
    listed = await client.get("/api/v1/conversations", cookies=owner)
    assert [item["id"] for item in listed.json()] == [client_id]
    foreign = await client.post("/api/v1/conversations", json=payload, cookies=other)
    assert foreign.status_code == 404
    rejected = await client.post(
        "/api/v1/conversations",
        json={**payload, "trip_id": str(uuid4())}, cookies=owner,
    )
    assert rejected.status_code == 422
