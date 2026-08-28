from uuid import uuid4


async def test_full_user_journey(client):
    email = f"traveller-{uuid4().hex[:8]}@example.com"
    password = "password123"

    # 注册
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password},
    )
    assert reg.status_code == 201
    cookies = {"access_token": reg.cookies["access_token"]}

    # 创建行程（立即返回 generating，后台生成）
    created = await client.post(
        "/api/v1/trips",
        json={
            "destination": {"city": "东京", "country": "日本"},
            "date_range": {"start_date": "2026-09-01", "end_date": "2026-09-05"},
            "preferences": {"interests": ["美食", "历史"], "budget_level": "high"},
        },
        cookies=cookies,
    )
    assert created.status_code == 201
    trip = created.json()
    assert trip["status"] == "generating"

    await client.queue.flush()  # 执行后台生成

    # 查看列表 → 详情（生成已完成）
    listing = await client.get("/api/v1/trips", cookies=cookies)
    assert len(listing.json()) == 1
    detail = await client.get(f"/api/v1/trips/{trip['id']}", cookies=cookies)
    assert detail.json()["status"] == "draft"
    assert detail.json()["days"][0]["items"][0]["name"] == "浅草寺"
    assert detail.json()["destination"]["city"] == "东京"

    # 更新状态 → 删除
    updated = await client.patch(
        f"/api/v1/trips/{trip['id']}",
        json={"status": "confirmed"},
        cookies=cookies,
    )
    assert updated.json()["status"] == "confirmed"
    deleted = await client.delete(f"/api/v1/trips/{trip['id']}", cookies=cookies)
    assert deleted.status_code == 204
