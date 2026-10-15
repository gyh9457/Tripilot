"""完整旅程流：注册 → 创建会话 → 立即返回 PLANNING → 后台生成 → 终态 → 列表 → 详情 → 删除（软删）。"""


async def _register(client) -> dict:
    from uuid import uuid4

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


async def test_full_trip_lifecycle(client):
    from uuid import uuid4
    cookies = await _register(client)

    # 先建会话（行程必属会话）
    conv = await client.post("/api/v1/conversations", json={}, cookies=cookies)
    conv_id = conv.json()["id"]

    # 创建行程（立即返回 PLANNING，后台生成）
    trip = await client.post(
        "/api/v1/trips",
        headers={"Idempotency-Key": str(uuid4())},
        json={
            "destination": {"city": "东京", "country": "日本"},
            "date_range": {"start_date": "2026-09-01", "end_date": "2026-09-05"},
            "preferences": {"interests": ["美食"], "budget_level": "medium", "pace": "moderate"},
            "conversation_id": conv_id,
        },
        cookies=cookies,
    )
    assert trip.status_code == 201
    assert trip.json()["status"] == "PLANNING"
    assert trip.json()["destination"]["city"] == "东京"

    # 列表包含该行程
    listing = await client.get("/api/v1/trips", cookies=cookies)
    assert listing.status_code == 200
    assert any(t["id"] == trip.json()["id"] for t in listing.json())

    # 后台生成完成（fake queue flush 触发 complete_generation）
    await client.queue.flush()

    # 详情显示 GENERATED 状态并填入 days
    detail = await client.get(f"/api/v1/trips/{trip.json()['id']}", cookies=cookies)
    assert detail.json()["status"] == "GENERATED"
    assert detail.json()["days"]  # fake planner 填了一条 day

    # 软删行程，后续 get 返 404
    deleted = await client.delete(f"/api/v1/trips/{trip.json()['id']}", cookies=cookies)
    assert deleted.status_code == 204
    after = await client.get(f"/api/v1/trips/{trip.json()['id']}", cookies=cookies)
    assert after.status_code == 404
