from uuid import uuid4


async def _user(client):
    email = f"turn-{uuid4().hex[:8]}@example.com"
    await client.post("/api/v1/auth/register", json={"email": email, "password": "password123"})
    login = await client.post(
        "/api/v1/auth/login", json={"email": email, "password": "password123"}
    )
    return {"access_token": login.cookies["access_token"]}


async def test_turn_recovers_requirements_after_new_request_and_generates_with_context(client):
    cookies = await _user(client)
    conv = await client.post("/api/v1/conversations", json={}, cookies=cookies)
    conv_id = conv.json()["id"]

    async def turn(text, message_id=None):
        return await client.post(
            f"/api/v1/conversations/{conv_id}/turns",
            json={"message_id": str(message_id or uuid4()), "text": text},
            cookies=cookies,
        )

    first = await turn("下个月去东京")
    assert first.status_code == 200
    assert first.json()["parsed"]["destination"]["city"] == "东京"
    assert first.json()["trip"] is None
    second = await turn("5 天，两个人，预算中等")
    assert second.status_code == 200
    assert second.json()["parsed"]["travelers"] == ["两个人"]
    assert second.json()["trip"] is None
    third = await turn("不要安排迪士尼，多放一些美食")
    assert third.status_code == 200
    assert third.json()["parsed"]["constraints"] == ["不要迪士尼"]

    confirm_id = uuid4()
    generated = await turn("生成", confirm_id)
    assert generated.status_code == 200
    assert generated.json()["trip"]["status"] == "PLANNING"
    assert client.turn_extractor.contexts[-1].history_used
    assert not client.turn_extractor.contexts[-1].trip_included
    repeat = await turn("生成", confirm_id)
    assert repeat.status_code == 200
    assert len(client.queue.jobs) == 1
    conflicting = await turn("去巴黎", confirm_id)
    assert conflicting.status_code == 409
    in_flight = await turn("第二天改成室内")
    assert in_flight.status_code == 409

    await client.queue.flush()
    detail = await client.get(f"/api/v1/conversations/{conv_id}", cookies=cookies)
    assert len(detail.json()["messages"]) == 8

    revised = await turn("保留第一天，第二天不要爬山，换成室内活动")
    assert revised.status_code == 200
    # This legacy fixture has only one generated day for a five-day range;
    # a request for its absent second day must clarify, never broaden to full.
    assert revised.json()["trip"]["status"] == "GENERATED"
    assert revised.json()["revision"]["state"] == "clarification"
    assert client.queue.jobs == []


async def test_turn_rejects_foreign_history_and_client_supplied_context(client):
    owner = await _user(client)
    conv = await client.post("/api/v1/conversations", json={}, cookies=owner)
    other = await _user(client)
    conv_id = conv.json()["id"]
    response = await client.post(
        f"/api/v1/conversations/{conv_id}/turns",
        json={"message_id": str(uuid4()), "text": "去巴黎"},
        cookies=other,
    )
    assert response.status_code == 404
    response = await client.post(
        f"/api/v1/conversations/{conv_id}/turns",
        json={
            "message_id": str(uuid4()),
            "text": "去东京",
            "history": [{"role": "user", "content": "去巴黎"}],
        },
        cookies=owner,
    )
    assert response.status_code == 422


async def test_two_conversations_for_one_user_do_not_share_history(client):
    cookies = await _user(client)
    first = await client.post("/api/v1/conversations", json={}, cookies=cookies)
    second = await client.post("/api/v1/conversations", json={}, cookies=cookies)
    await client.post(
        f"/api/v1/conversations/{first.json()['id']}/turns",
        json={"message_id": str(uuid4()), "text": "下个月去东京"},
        cookies=cookies,
    )
    response = await client.post(
        f"/api/v1/conversations/{second.json()['id']}/turns",
        json={"message_id": str(uuid4()), "text": "5 天，两个人"},
        cookies=cookies,
    )
    assert response.status_code == 200
    assert response.json()["parsed"]["destination"] is None
    assert not client.turn_extractor.contexts[-1].history_used


async def test_stateless_parse_rejects_client_supplied_history(client):
    await _user(client)
    response = await client.post(
        "/api/v1/trips/parse",
        headers={"Idempotency-Key": str(uuid4())},
        json={"text": "去东京", "history": {"destination": {"city": "巴黎", "country": "法国"}}},
    )
    assert response.status_code == 422
