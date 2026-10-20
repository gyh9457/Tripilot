from uuid import uuid4

from tests.e2e.test_trip_routes import _create_trip, _register_and_cookies


async def test_published_versions_are_readable_owned_and_match_manual_updates(client):
    cookies = await _register_and_cookies(client)
    created = await _create_trip(client, cookies)
    await client.queue.flush()
    trip_id = created.json()["id"]
    detail = (await client.get(f"/api/v1/trips/{trip_id}", cookies=cookies)).json()
    baseline = detail["current_version_id"]
    assert baseline
    version_url = f"/api/v1/trips/{trip_id}/versions/{baseline}"
    before = await client.get(version_url, cookies=cookies)
    assert before.status_code == 200
    assert before.json()["snapshot"]["days"][0]["items"][0]["name"] == "浅草寺"
    assert (await client.get(version_url + "/diff", cookies=cookies)).json()["baseline"] is True
    assert (
        await client.patch(
            f"/api/v1/trips/{trip_id}", json={"days": detail["days"]}, cookies=cookies
        )
    ).status_code == 422
    unchanged = await client.patch(
        f"/api/v1/trips/{trip_id}",
        cookies=cookies,
        json={"baseline_version_id": baseline, "days": detail["days"]},
    )
    assert unchanged.status_code == 200, unchanged.text
    assert unchanged.json()["current_version_id"] == baseline
    for invalid_days in ([], [{**detail["days"][0], "items": []}]):
        invalid = await client.patch(
            f"/api/v1/trips/{trip_id}",
            cookies=cookies,
            json={"baseline_version_id": baseline, "days": invalid_days},
        )
        assert invalid.status_code == 422
        assert (await client.get(f"/api/v1/trips/{trip_id}", cookies=cookies)).json()[
            "current_version_id"
        ] == baseline
    changed = detail["days"]
    changed[0]["items"][0]["name"] = "新景点"
    result = await client.patch(
        f"/api/v1/trips/{trip_id}",
        cookies=cookies,
        json={"baseline_version_id": baseline, "days": changed},
    )
    assert result.status_code == 200, result.text
    current = result.json()["current_version_id"]
    assert current != baseline
    difference = (
        await client.get(f"/api/v1/trips/{trip_id}/versions/{current}/diff", cookies=cookies)
    ).json()
    assert difference["from_version_id"] == baseline
    assert len(difference["changes"]) == 1
    assert difference["changes"][0]["after"]["name"] == "新景点"
    assert result.json()["days"][0]["id"] == detail["days"][0]["id"]
    assert result.json()["days"][0]["items"][0]["id"] == detail["days"][0]["items"][0]["id"]
    assert (await client.get(version_url, cookies=cookies)).json() == before.json()
    assert (
        await client.patch(
            f"/api/v1/trips/{trip_id}",
            cookies=cookies,
            json={"baseline_version_id": baseline, "days": changed},
        )
    ).status_code == 409
    other = await _register_and_cookies(client)
    for suffix in ("", "/diff"):
        denied = await client.get(version_url + suffix, cookies=other)
        assert denied.status_code == 404
    wrong_trip = await client.get(f"/api/v1/trips/{uuid4()}/versions/{baseline}", cookies=cookies)
    assert wrong_trip.status_code == 404
    assert (await client.delete(f"/api/v1/trips/{trip_id}", cookies=cookies)).status_code == 204
    assert (await client.get(version_url, cookies=cookies)).status_code == 404
