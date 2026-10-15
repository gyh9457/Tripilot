"""Barrier-driven assertions against real API/Worker/PG/Redis processes."""

import argparse
import asyncio
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import redis.asyncio as redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.browser_support.data import ACCOUNTS, PASSWORD
from tests.browser_support.scenarios import CONFIRM_TEXT, DATES_TEXT, INITIAL_TEXT

TERMINAL = {"succeeded", "failed", "timed_out", "interrupted"}
ACTIVE = "('reserved','dispatch_pending','queued','running','suspect')"
TRIP = {
    "destination": {"city": "厦门", "country": "中国", "region": None},
    "date_range": {"start_date": "2099-05-01", "end_date": "2099-05-02"},
    "preferences": {"interests": ["文化"], "budget_level": "medium", "pace": "moderate"},
}


class Verification:
    def __init__(self):
        self.results = Path(os.environ["CONCURRENCY_RESULTS_DIR"])
        self.ports = {
            key: int(os.environ[f"E2E_{key.upper()}_PORT"]) for key in ("api", "api2", "fake")
        }
        self.origin = os.environ["FRONTEND_URL"]
        self.fake = httpx.AsyncClient(
            base_url=f"http://127.0.0.1:{self.ports['fake']}", trust_env=False, timeout=5
        )
        self.clients = [
            httpx.AsyncClient(trust_env=False, timeout=20, headers={"Origin": self.origin})
            for _ in ACCOUNTS
        ]
        self.engine = create_async_engine(os.environ["DATABASE_URL"], pool_size=2, max_overflow=0)
        self.redis = redis.from_url(os.environ["REDIS_URL"], decode_responses=True)
        self.report = {
            "scenarios": [],
            "requests": [],
            "samples": [],
            "intentional_exits": [],
            "owned_children": [],
        }
        self.children = []
        self.load_context = {}
        self.peaks = {"active": 0, "queued": 0, "running": 0, "model": 0, "mcp": 0}

    async def close(self):
        for child in self.children:
            if child.poll() is None:
                child.terminate()
                try:
                    await asyncio.to_thread(child.wait, 5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    await asyncio.to_thread(child.wait, 5)
        await self.redis.aclose()
        await self.fake.aclose()
        for client in self.clients:
            await client.aclose()
        await self.engine.dispose()

    async def request(self, user, method, path, *, body=None, key=None, api=0):
        started = time.monotonic()
        headers = {"Idempotency-Key": str(key)} if key else {}
        url = f"http://127.0.0.1:{self.ports['api2' if api else 'api']}/api/v1{path}"
        response = await self.clients[user].request(method, url, json=body, headers=headers)
        if method == "POST" and (path.startswith("/trips") or path.endswith(("/turns", "/retry"))):
            self.report["requests"].append(
                {
                    "operation_id": str(key or (body or {}).get("message_id", "")),
                    **self.load_context,
                    "status": response.status_code,
                    "seconds": time.monotonic() - started,
                    **(
                        {"error": response.json().get("error", "unknown")}
                        if response.status_code >= 400
                        else {}
                    ),
                }
            )
        return response

    async def login(self):
        for index, email in enumerate(ACCOUNTS):
            response = await self.request(
                index, "POST", "/auth/login", body={"email": email, "password": PASSWORD}
            )
            assert response.status_code == 200, ("login", response.status_code)

    async def conversation(self, user, api=0):
        response = await self.request(
            user, "POST", "/conversations", body={"client_conversation_id": str(uuid4())}, api=api
        )
        assert response.status_code == 201, response.text
        return response.json()["id"]

    async def create(self, user, conversation, key, api=0):
        return await self.request(
            user, "POST", "/trips", body={**TRIP, "conversation_id": conversation}, key=key, api=api
        )

    async def operation(self, user, key):
        response = await self.request(user, "GET", f"/operations/{key}")
        assert response.status_code == 200, (response.status_code, response.text)
        return response.json()

    async def counts(self):
        async with self.engine.connect() as connection:
            row = (
                (
                    await connection.execute(
                        text(
                            f"SELECT count(*) FILTER (WHERE state IN {ACTIVE}) active, count(*) FILTER (WHERE state IN ('dispatch_pending','queued')) queued, count(*) FILTER (WHERE state='running') running FROM planning_operations"
                        )
                    )
                )
                .mappings()
                .one()
            )
            permits = (
                (
                    await connection.execute(
                        text("SELECT kind,count(*) n FROM planning_external_permits GROUP BY kind")
                    )
                )
                .mappings()
                .all()
            )
            idle = await connection.scalar(
                text(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() AND state='idle in transaction'"
                )
            )
            pg_connections = await connection.scalar(
                text("SELECT count(*) FROM pg_stat_activity WHERE datname=current_database()")
            )
        sample = dict(row)
        sample.update(
            {
                kind: next((p["n"] for p in permits if p["kind"] == kind), 0)
                for kind in ("model", "mcp")
            }
        )
        sample["time"] = time.monotonic()
        sample["pg_idle_in_transaction"] = idle
        sample["pg_connections"] = pg_connections
        sample["redis_clients"] = int((await self.redis.info("clients"))["connected_clients"])
        sample["redis_used_memory_bytes"] = int((await self.redis.info("memory"))["used_memory"])
        self.report["samples"].append(sample)
        for key in self.peaks:
            self.peaks[key] = max(self.peaks[key], sample[key])
        assert (
            sample["active"] <= 3
            and sample["running"] <= int(os.environ["PLANNING_EXECUTION_LIMIT"])
            and sample["model"] <= 2
            and sample["mcp"] <= 1
        ), sample
        return sample

    async def wait(self, predicate, label, timeout=30):
        async with asyncio.timeout(timeout):
            while True:
                await self.counts()
                result = await predicate()
                if result:
                    return result
                await asyncio.sleep(0.05)

    async def fake_counter(self, name, minimum):
        response = await self.fake.get("/control/concurrency")
        response.raise_for_status()
        value = response.json().get("counters", {}).get(name, {"current": 0})["current"]
        return value >= minimum

    async def idle(self):
        sample = await self.counts()
        fake = (await self.fake.get("/control/concurrency")).json()
        return sample["active"] == sample["model"] == sample["mcp"] == 0 and all(
            c["current"] == 0 for c in fake["counters"].values()
        )

    async def reset(self, operations=None, scenario="success"):
        await self.wait(self.idle, "capacity idle")
        response = await self.fake.post("/control/reset", json={"scenario": scenario})
        assert response.status_code == 200, response.text
        if operations:
            response = await self.fake.post("/control/configure", json={"operations": operations})
            assert response.status_code == 200, response.text

    async def release(self, operations=None):
        response = await self.fake.post(
            "/control/release", json={"operations": operations} if operations else None
        )
        response.raise_for_status()

    async def terminal(self, user, key):
        async def done():
            op = await self.operation(user, key)
            return op if op["state"] in TERMINAL else None

        return await self.wait(done, "operation terminal")

    async def parse(self, user, key, api=0):
        return await self.request(
            user, "POST", "/trips/parse", body={"text": INITIAL_TEXT}, key=key, api=api
        )

    async def model_boundary(self):
        await self.reset({"llm.requirement_incomplete": {"block": True}})
        keys = [uuid4() for _ in range(4)]
        first = asyncio.create_task(self.parse(0, keys[0]))
        second = asyncio.create_task(self.parse(1, keys[1], api=1))
        await self.wait(lambda: self.fake_counter("llm", 2), "two real model calls")
        # Third admitted activity waits for the independent model permit.
        third = asyncio.create_task(self.parse(2, keys[2]))

        async def full():
            return (await self.counts())["active"] == 3

        await self.wait(full, "A exactly full")
        refused = await self.parse(3, keys[3], api=1)
        assert (
            refused.status_code == 503 and refused.json()["error"] == "system_capacity_exceeded"
        ), refused.text
        same_user = await self.parse(0, uuid4(), api=1)
        assert (
            same_user.status_code == 429
            and same_user.json()["error"] == "user_concurrency_exceeded"
        ), same_user.text
        extra = await third
        assert (
            extra.status_code == 503 and extra.json()["error"] == "external_capacity_unavailable"
        ), extra.text
        fake = (await self.fake.get("/control/concurrency")).json()
        assert fake["counters"]["llm"]["peak"] == 2, fake
        await self.release()
        responses = await asyncio.gather(first, second)
        assert all(r.status_code == 200 for r in responses)
        await self.wait(self.idle, "model capacity release")
        recovery = await self.parse(2, uuid4())
        assert recovery.status_code == 200, recovery.text
        self.report["scenarios"].append(
            {
                "name": "multi-user-A-U-L-boundary-and-recovery",
                "result": "passed",
                "observed_model_peak": 2,
            }
        )

    async def idempotency(self):
        await self.reset({"llm.requirement_incomplete": {"block": True}})
        async with self.engine.connect() as c:
            quota_before = await c.scalar(
                text("SELECT coalesce(sum(used),0) FROM model_daily_quotas WHERE scope='global'")
            )
        conversation = await self.conversation(0)
        key = uuid4()
        body = {"message_id": str(key), "text": INITIAL_TEXT}
        first = asyncio.create_task(
            self.request(0, "POST", f"/conversations/{conversation}/turns", body=body)
        )
        await self.wait(lambda: self.fake_counter("llm", 1), "one turn parsing")
        duplicate = await self.request(
            0, "POST", f"/conversations/{conversation}/turns", body=body, api=1
        )
        assert (
            duplicate.status_code == 409 and duplicate.json()["error"] == "operation_in_progress"
        ), duplicate.text
        conflict = await self.request(
            0,
            "POST",
            f"/conversations/{conversation}/turns",
            body={**body, "text": DATES_TEXT},
            api=1,
        )
        assert conflict.status_code == 409 and conflict.json()["error"] == "idempotency_conflict", (
            conflict.text
        )
        await self.release()
        original = await first
        assert original.status_code == 200, original.text
        replay = await self.request(
            0, "POST", f"/conversations/{conversation}/turns", body=body, api=1
        )
        assert replay.status_code == 200 and replay.json() == original.json(), replay.text
        events = (await self.fake.get("/control/concurrency")).json()["journal"]
        assert (
            sum(
                e["event"] == "start" and e["operation"] == "llm.requirement_incomplete"
                for e in events
            )
            == 1
        )
        async with self.engine.connect() as c:
            quota_after = await c.scalar(
                text("SELECT coalesce(sum(used),0) FROM model_daily_quotas WHERE scope='global'")
            )
            message_count = await c.scalar(
                text("SELECT count(*) FROM messages WHERE conversation_id=:id"),
                {"id": UUID(conversation)},
            )
        assert message_count == 2, message_count
        assert quota_after - quota_before == 1, (quota_before, quota_after)
        self.report["scenarios"].append(
            {
                "name": "dual-API-turn-idempotency",
                "result": "passed",
                "actual_parse_calls": 1,
                "global_quota_consumed": quota_after - quota_before,
            }
        )

    async def shared_api_worker_model_limit(self):
        await self.reset(
            {"llm.generation_tools": {"block": True}, "llm.requirement_incomplete": {"block": True}}
        )
        conversation, key = await self.conversation(0), uuid4()
        response = await self.create(0, conversation, key)
        assert response.status_code == 201, response.text
        await self.wait(lambda: self.fake_counter("llm.generation_tools", 1), "Worker model held")
        parse_key = uuid4()
        parsing = asyncio.create_task(self.parse(1, parse_key, api=1))
        await self.wait(lambda: self.fake_counter("llm", 2), "API and Worker share L2")
        async with self.engine.connect() as c:
            quota_before = await c.scalar(
                text("SELECT coalesce(sum(used),0) FROM model_daily_quotas WHERE scope='global'")
            )
        refused = await self.parse(2, uuid4())
        assert (
            refused.status_code == 503
            and refused.json()["error"] == "external_capacity_unavailable"
        ), refused.text
        observed = (await self.fake.get("/control/concurrency")).json()
        assert observed["counters"]["llm"]["current"] == observed["counters"]["llm"]["peak"] == 2
        async with self.engine.connect() as c:
            quota_after = await c.scalar(
                text("SELECT coalesce(sum(used),0) FROM model_daily_quotas WHERE scope='global'")
            )
        assert quota_after == quota_before, (quota_before, quota_after)
        await self.release()
        assert (await parsing).status_code == 200
        assert (await self.terminal(0, key))["state"] == "succeeded"
        await self.wait(self.idle, "shared model limit recovery")
        self.report["scenarios"].append(
            {"name": "shared-API-Worker-L2", "result": "passed", "physical_model_peak": 2}
        )

    async def lost_enqueue_ack(self):
        await self.reset({"llm.generation_tools": {"block": True}})
        conversation, key = await self.conversation(0), uuid4()
        marker = self.results / "drop-enqueue-ack"
        marker.write_text("one-shot fault")
        response = await self.create(0, conversation, key, api=1)
        assert response.status_code == 201, response.text
        operation = await self.operation(0, key)
        assert operation["state"] == "running", operation
        assert marker.with_suffix(".observed").read_text() == operation["run_id"]
        replay = await self.create(0, conversation, key)
        assert replay.status_code == 201 and replay.json()["id"] == response.json()["id"], (
            replay.text
        )
        replayed = await self.operation(0, key)
        assert (replayed["operation_id"], replayed["run_id"]) == (
            operation["operation_id"],
            operation["run_id"],
        )
        async with self.engine.connect() as c:
            failed_messages = await c.scalar(
                text(
                    "SELECT count(*) FROM messages WHERE conversation_id=:id AND type='generation_failed'"
                ),
                {"id": UUID(conversation)},
            )
        assert failed_messages == 0
        await self.release()
        assert (await self.terminal(0, key))["state"] == "succeeded"
        observed = (await self.fake.get("/control/concurrency")).json()
        assert (
            sum(
                e["event"] == "start" and e["operation"] == "llm.generation_tools"
                for e in observed["journal"]
            )
            == 1
        )
        await self.wait(self.idle, "lost acknowledgement completed once")
        self.report["scenarios"].append(
            {"name": "lost-enqueue-ack-after-real-Worker-claim", "result": "passed"}
        )

    async def queued_and_sse(self):
        await self.reset({"mcp.tools/call": {"block": True}})
        conversations = [await self.conversation(i, i % 2) for i in range(4)]
        keys = [uuid4() for _ in conversations]
        responses = await asyncio.gather(
            *[self.create(i, conversations[i], keys[i], i % 2) for i in range(3)]
        )
        assert all(r.status_code in (200, 201) for r in responses), [r.text for r in responses]
        await self.wait(lambda: self.fake_counter("mcp.tools/call", 1), "one tool executing")
        sample = await self.counts()
        assert sample["active"] == 3 and sample["running"] == 1 and sample["queued"] == 2, sample
        refused = await self.create(3, conversations[3], keys[3], 1)
        assert (
            refused.status_code == 503 and refused.json()["error"] == "system_capacity_exceeded"
        ), refused.text
        conflict = await self.create(0, conversations[0], uuid4(), 1)
        assert (
            conflict.status_code == 409 and conflict.json()["error"] == "generation_in_progress"
        ), conflict.text
        replay = await self.create(0, conversations[0], keys[0], 1)
        assert replay.status_code == responses[0].status_code, replay.text
        trip_id = responses[0].json()["id"]
        before = len((await self.fake.get("/control/concurrency")).json()["journal"])
        for _ in range(3):
            url = f"http://127.0.0.1:{self.ports['api']}/api/v1/trips/{trip_id}/stream"
            async with self.clients[0].stream("GET", url, timeout=5) as stream:
                assert stream.status_code == 200
                async for line in stream.aiter_lines():
                    if line.startswith("data:"):
                        break

            async def subscribers_closed():
                rows = await self.redis.pubsub_numsub(
                    f"trip:{trip_id}:status", f"trip:{trip_id}:progress"
                )
                return all(n == 0 for _, n in rows)

            await self.wait(subscribers_closed, "SSE unsubscribe", timeout=15)
        sample = await self.counts()
        assert sample["active"] == 3 and sample["pg_idle_in_transaction"] == 0, sample
        assert len((await self.fake.get("/control/concurrency")).json()["journal"]) == before
        await self.release()
        ops = await asyncio.gather(*[self.terminal(i, keys[i]) for i in range(3)])
        assert all(op["state"] == "succeeded" for op in ops), ops
        await self.wait(self.idle, "queue drained")
        fake = (await self.fake.get("/control/concurrency")).json()
        assert fake["counters"]["mcp_sessions"]["peak"] == 1, fake
        success = await self.create(3, conversations[3], keys[3])
        assert success.status_code == 201, success.text
        assert (await self.terminal(3, keys[3]))["state"] == "succeeded"
        self.report["scenarios"].append(
            {
                "name": "W-Q-M-boundary-SSE-release-and-recovery",
                "result": "passed",
                "queued": 2,
                "mcp_session_peak": 1,
            }
        )

    async def failures(self):
        for scenario, controls, label in (
            ("failure", None, "failed"),
            ("success", {"llm.generation_tools": {"outcome": "timeout"}}, "timed_out"),
            ("success", {"mcp.initialize": {"outcome": "timeout"}}, "timed_out"),
        ):
            await self.reset(controls, scenario)
            conversation, key = await self.conversation(0), uuid4()
            response = await self.create(0, conversation, key)
            assert response.status_code == 201, response.text
            op = await self.terminal(0, key)
            assert op["state"] == label, op
            await self.wait(self.idle, "failure capacity release")
            detail = await self.request(0, "GET", f"/conversations/{conversation}")
            assert any(m.get("type") == "GENERATION_FAILED" for m in detail.json()["messages"]), (
                detail.text
            )
            self.report["scenarios"].append(
                {
                    "name": f"task-{label}-release",
                    "controls": controls,
                    "result": "passed",
                    "terminal": op["state"],
                }
            )
        await self.reset()
        conversation, key = await self.conversation(0), uuid4()
        response = await self.create(0, conversation, key)
        assert response.status_code == 201, response.text
        assert (await self.terminal(0, key))["state"] == "succeeded"
        await self.wait(self.idle, "recovery success")

    async def duplicate_worker(self):
        await self.reset({"mcp.tools/call": {"block": True}})
        conversations = [await self.conversation(i) for i in range(2)]
        keys = [uuid4(), uuid4()]
        for i in range(2):
            response = await self.create(i, conversations[i], keys[i])
            assert response.status_code == 201, response.text
        await self.wait(lambda: self.fake_counter("mcp.tools/call", 1), "first worker running")
        child = await asyncio.to_thread(
            subprocess.Popen,
            [sys.executable, "-m", "tests.concurrency.bootstrap", "worker"],
            env=dict(os.environ),
            stdout=(self.results / "worker2.log").open("w"),
            stderr=subprocess.STDOUT,
        )
        self.children.append(child)

        # A second Redis job deliberately carries the same durable run identity.
        # It must retire without executing while the original call is held.
        original = await self.operation(0, keys[0])
        async with self.engine.connect() as c:
            actor = await c.scalar(
                text("SELECT user_id FROM planning_operations WHERE operation_id=:id"),
                {"id": keys[0]},
            )
        from arq import create_pool
        from arq.connections import RedisSettings

        pool = await create_pool(RedisSettings.from_dsn(os.environ["REDIS_URL"]))
        duplicate_id = "duplicate-" + original["run_id"]
        try:
            await pool.enqueue_job(
                "generate_itinerary",
                original["trip_id"],
                str(actor),
                None,
                None,
                original["run_id"],
                _job_id=duplicate_id,
            )

            async def duplicate_retired():
                return await pool.zscore(
                    "arq:queue", duplicate_id
                ) is None and not await pool.exists("arq:in-progress:" + duplicate_id)

            await self.wait(
                duplicate_retired, "same-run duplicate retires while original held", timeout=8
            )
            observed = (await self.fake.get("/control/concurrency")).json()
            assert (
                sum(
                    e["event"] == "start" and e["operation"] == "llm.generation_tools"
                    for e in observed["journal"]
                )
                == 1
            )
        finally:
            await pool.aclose()

        # Poll multiple actual defer attempts; both processes running must not
        # enlarge the DB global execution limit.
        async def deferred():
            value = await self.redis.get(
                f"arq:retry:{(await self.operation(1, keys[1]))['run_id']}"
            )
            return value and int(value) >= 2

        await self.wait(deferred, "second worker bounded defer", timeout=10)
        sample = await self.counts()
        assert sample["running"] == 1 and sample["queued"] == 1, sample
        await self.release()
        assert all(
            op["state"] == "succeeded"
            for op in await asyncio.gather(*[self.terminal(i, keys[i]) for i in range(2)])
        )
        child.terminate()
        await asyncio.to_thread(child.wait, 5)
        await self.wait(self.idle, "second worker capacity released")
        self.report["scenarios"].append(
            {
                "name": "two-workers-global-W-and-duplicate-run",
                "result": "passed",
                "observed_running_peak": 1,
            }
        )

    async def independent_mcp_limit(self):
        await self.reset({"mcp.tools/call": {"block": True}})
        conversations = [await self.conversation(i) for i in range(2)]
        keys = [uuid4(), uuid4()]
        response = await self.create(0, conversations[0], keys[0])
        assert response.status_code == 201, response.text
        await self.wait(lambda: self.fake_counter("mcp.tools/call", 1), "first MCP session held")
        second = await self.create(1, conversations[1], keys[1], 1)
        assert second.status_code == 201, second.text

        async def both_running():
            count = await self.counts()
            return count if count["running"] == 2 else None

        count = await self.wait(both_running, "two tasks independently limited by one MCP slot")
        assert count["mcp"] == 1
        refused = await self.terminal(1, keys[1])
        assert (
            refused["state"] == "failed"
            and refused["error"]["code"] == "external_capacity_unavailable"
        ), refused
        observations = (await self.fake.get("/control/concurrency")).json()
        assert observations["counters"]["mcp_sessions"]["peak"] == 1
        assert (
            sum(
                e["event"] == "start" and e["operation"] == "mcp.initialize"
                for e in observations["journal"]
            )
            == 1
        )
        await self.release()
        assert (await self.terminal(0, keys[0]))["state"] == "succeeded"
        await self.reset({"mcp.initialize": {"outcome": "http500"}})
        conversation, key = await self.conversation(0), uuid4()
        response = await self.create(0, conversation, key)
        assert response.status_code == 201, response.text
        assert (await self.terminal(0, key))["state"] == "succeeded"
        observations = (await self.fake.get("/control/concurrency")).json()
        assert any(
            e["operation"] == "llm.generation_fallback" and e["event"] == "start"
            for e in observations["journal"]
        )
        assert observations["counters"]["llm"]["peak"] <= 2
        await self.wait(self.idle, "MCP failure cleanup and model fallback")
        self.report["scenarios"].append(
            {
                "name": "independent-W2-M1-and-MCP-fallback",
                "result": "passed",
                "observed_running_peak": 2,
                "mcp_session_peak": 1,
            }
        )

    async def dispatch_failure(self):
        await self.reset({"llm.requirement_confirm": {"block": True}})
        conversation = await self.conversation(0)
        for message in (INITIAL_TEXT, DATES_TEXT):
            response = await self.request(
                0,
                "POST",
                f"/conversations/{conversation}/turns",
                body={"message_id": str(uuid4()), "text": message},
            )
            assert response.status_code == 200, response.text
        key = uuid4()
        submission = asyncio.create_task(
            self.request(
                0,
                "POST",
                f"/conversations/{conversation}/turns",
                body={"message_id": str(key), "text": CONFIRM_TEXT},
            )
        )
        await self.wait(
            lambda: self.fake_counter("llm.requirement_confirm", 1), "confirmation blocked"
        )
        container = os.environ["CONCURRENCY_REDIS_CONTAINER"]
        await asyncio.to_thread(
            subprocess.run, ["docker", "pause", container], check=True, capture_output=True
        )
        try:
            await self.release()
            response = await submission
            assert (
                response.status_code == 503 and response.json()["error"] == "queue_unavailable"
            ), response.text
        finally:
            await asyncio.to_thread(
                subprocess.run, ["docker", "unpause", container], check=True, capture_output=True
            )
        op = await self.terminal(0, key)
        assert op["state"] == "failed", op
        await self.wait(self.idle, "queue failure release")
        # The prepared run is fenced even if Redis later receives its stale job.
        async with self.engine.connect() as connection:
            user = await connection.scalar(
                text("SELECT user_id FROM planning_operations WHERE operation_id=:id"), {"id": key}
            )
        from arq import create_pool
        from arq.connections import RedisSettings

        pool = await create_pool(RedisSettings.from_dsn(os.environ["REDIS_URL"]))
        try:
            job = await pool.enqueue_job(
                "generate_itinerary",
                op["trip_id"],
                str(user),
                None,
                None,
                op["run_id"],
                _job_id=op["run_id"],
            )
            before = len((await self.fake.get("/control/concurrency")).json()["journal"])
            if job is not None:

                async def retired():
                    queued = await pool.zscore("arq:queue", op["run_id"])
                    active = await pool.exists("arq:in-progress:" + op["run_id"])
                    return queued is None and active == 0

                await self.wait(retired, "late job retired without external calls", timeout=10)
            assert len((await self.fake.get("/control/concurrency")).json()["journal"]) == before
        finally:
            await pool.aclose()
        retry = await self.request(
            0, "POST", f"/conversations/{conversation}/generation/retry", key=uuid4()
        )
        assert retry.status_code == 200, retry.text
        assert (await self.terminal(0, retry.json()["operation_id"]))["state"] == "succeeded"
        self.report["scenarios"].append(
            {"name": "DB-commit-queue-failure-late-job-fence", "result": "passed"}
        )

    async def interrupted_api(self):
        await self.reset({"llm.requirement_incomplete": {"block": True}})
        key = uuid4()
        started = time.monotonic()
        submission = asyncio.create_task(self.parse(0, key, api=1))
        await self.wait(lambda: self.fake_counter("llm", 1), "API parsing blocked")
        async with self.engine.connect() as connection:
            owner = await connection.scalar(
                text("SELECT owner_instance FROM planning_operations WHERE operation_id=:id"),
                {"id": key},
            )
        pid = int(os.environ["CONCURRENCY_API2_PID"])
        os.kill(pid, signal.SIGKILL)
        try:
            await submission
            raise AssertionError("Killed API unexpectedly completed response")
        except httpx.RequestError:
            self.report["requests"].append(
                {
                    "operation_id": str(key),
                    "status": 0,
                    "seconds": time.monotonic() - started,
                    "error": "response_lost",
                    "http_response_received": False,
                }
            )
        self.report["intentional_exits"].append(pid)

        async def stopped():
            completed = await asyncio.to_thread(
                subprocess.run,
                ["ps", "-o", "stat=", "-p", str(pid)],
                capture_output=True,
                text=True,
            )
            return completed.returncode != 0 or completed.stdout.strip().startswith("Z")

        await self.wait(stopped, "API exit confirmed", timeout=5)
        completed = await asyncio.to_thread(
            subprocess.run,
            [
                sys.executable,
                "-m",
                "src.infrastructure.jobs.reconcile",
                "--owner",
                owner,
                "--confirmed-stopped",
            ],
            env=dict(os.environ),
            capture_output=True,
            text=True,
            timeout=15,
        )
        assert completed.returncode == 0, "API owner reconcile failed"
        assert (await self.operation(0, key))["state"] == "interrupted"
        await self.wait(self.idle, "API interruption release")
        env = {
            **os.environ,
            "E2E_API_PORT": os.environ["E2E_API2_PORT"],
            "E2E_API2_PORT": os.environ["E2E_API_PORT"],
        }
        log = (self.results / "api2-restarted.log").open("w")
        child = await asyncio.to_thread(
            subprocess.Popen,
            [sys.executable, "-m", "tests.concurrency.bootstrap", "api"],
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        self.children.append(child)

        async def ready():
            try:
                response = await self.request(0, "GET", "/health/ready", api=1)
                return response.status_code == 200
            except httpx.RequestError:
                return False

        await self.wait(ready, "restarted API ready", timeout=15)
        await self.reset()
        response = await self.parse(0, uuid4(), api=1)
        assert response.status_code == 200, response.text
        self.report["scenarios"].append(
            {"name": "API-kill-confirmed-owner-recovery", "result": "passed"}
        )

    async def storage_outage(self):
        await self.reset()
        baseline = await self.counts()
        container = os.environ["CONCURRENCY_REDIS_CONTAINER"]
        await asyncio.to_thread(
            subprocess.run, ["docker", "pause", container], check=True, capture_output=True
        )
        try:
            response = await self.parse(0, uuid4())
            assert (
                response.status_code == 503 and response.json()["error"] == "rate_limit_unavailable"
            ), response.text
        finally:
            await asyncio.to_thread(
                subprocess.run, ["docker", "unpause", container], check=True, capture_output=True
            )
        assert (await self.counts())["active"] == baseline["active"]
        pg = os.environ["CONCURRENCY_PG_CONTAINER"]
        await asyncio.to_thread(
            subprocess.run, ["docker", "pause", pg], check=True, capture_output=True
        )
        try:
            response = await self.parse(0, uuid4())
            assert response.status_code == 503, response.text
            assert response.json()["error"] == "admission_unavailable", response.text
        finally:
            await asyncio.to_thread(
                subprocess.run, ["docker", "unpause", pg], check=True, capture_output=True
            )
        await self.wait(self.idle, "storage recovery")
        response = await self.parse(0, uuid4())
        assert response.status_code == 200, response.text
        self.report["scenarios"].append(
            {"name": "Redis-PG-fail-closed-and-recovery", "result": "passed"}
        )

    async def interrupted_worker(self):
        await self.reset({"mcp.tools/call": {"block": True}})
        conversation, key = await self.conversation(0), uuid4()
        response = await self.create(0, conversation, key)
        assert response.status_code == 201, response.text
        await self.wait(lambda: self.fake_counter("mcp.tools/call", 1), "worker tool blocked")
        op = await self.operation(0, key)
        async with self.engine.connect() as connection:
            owner = await connection.scalar(
                text("SELECT owner_instance FROM planning_runs WHERE run_id=:id"),
                {"id": UUID(op["run_id"])},
            )
        pid = int(os.environ["CONCURRENCY_WORKER_PID"])
        os.kill(pid, signal.SIGSTOP)
        try:

            async def suspect():
                return (await self.operation(0, key))["state"] == "suspect"

            await self.wait(suspect, "paused worker remains occupied after deadline", timeout=30)
            sample = await self.counts()
            assert sample["active"] == 1 and sample["mcp"] == 1, sample
        finally:
            os.kill(pid, signal.SIGKILL)
        self.report["intentional_exits"].append(pid)

        # The runner owns this process; confirmed SIGKILL + OS termination is
        # established before the maintenance CLI is allowed to reclaim its owner.
        async def stopped():
            stat = Path(f"/proc/{pid}/stat")
            if stat.exists() and stat.read_text().split(")", 1)[1].split()[0] == "Z":
                return True
            completed = await asyncio.to_thread(
                subprocess.run,
                ["ps", "-o", "stat=", "-p", str(pid)],
                capture_output=True,
                text=True,
            )
            return completed.returncode != 0 or completed.stdout.strip().startswith("Z")

        await self.wait(stopped, "owned worker exit confirmed", timeout=5)
        completed = await asyncio.to_thread(
            subprocess.run,
            [
                sys.executable,
                "-m",
                "src.infrastructure.jobs.reconcile",
                "--owner",
                owner,
                "--confirmed-stopped",
            ],
            env=dict(os.environ),
            capture_output=True,
            text=True,
            timeout=15,
        )
        assert completed.returncode == 0, "confirmed owner reconcile failed"
        assert (await self.operation(0, key))["state"] == "interrupted"
        await self.wait(self.idle, "killed worker resources released")
        # With every Worker confirmed stopped, queue expiry must release A by
        # the durable deadline and must never issue any external call.
        await self.reset()
        expired_conversation, expired_key = await self.conversation(0), uuid4()
        queued = await self.create(0, expired_conversation, expired_key)
        assert queued.status_code == 201, queued.text
        assert (await self.terminal(0, expired_key))["state"] == "timed_out"
        await self.wait(self.idle, "unexecuted queue deadline releases activity")
        observed = (await self.fake.get("/control/concurrency")).json()
        assert observed["journal"] == [], observed
        self.report["scenarios"].append(
            {"name": "queue-deadline-with-stopped-workers", "result": "passed"}
        )
        log = (self.results / "worker-restarted.log").open("w")
        child = await asyncio.to_thread(
            subprocess.Popen,
            [sys.executable, "-m", "tests.concurrency.bootstrap", "worker"],
            env=dict(os.environ),
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        self.children.append(child)
        await self.reset()
        conversation, key = await self.conversation(0), uuid4()
        response = await self.create(0, conversation, key)
        assert response.status_code == 201, response.text
        assert (await self.terminal(0, key))["state"] == "succeeded"
        await self.reset({"mcp.tools/call": {"block": True}})
        graceful_conversation, graceful_key = await self.conversation(0), uuid4()
        response = await self.create(0, graceful_conversation, graceful_key)
        assert response.status_code == 201, response.text
        await self.wait(
            lambda: self.fake_counter("mcp.tools/call", 1), "graceful stop while in flight"
        )
        child.terminate()
        await asyncio.to_thread(child.wait, 15)
        assert (await self.terminal(0, graceful_key))["state"] == "timed_out"
        await self.wait(self.idle, "SIGTERM permits and activity released")
        self.report["scenarios"].append(
            {"name": "Worker-SIGTERM-in-flight-cleanup", "result": "passed"}
        )
        self.report["scenarios"].append(
            {"name": "paused-owner-not-reclaimed-confirmed-kill-recovery", "result": "passed"}
        )

    async def exploration(self, levels, repeat):
        for repetition in range(repeat):
            for level in levels:
                self.load_context = {"load": level, "repeat": repetition + 1}
                await self.reset({"mcp.tools/call": {"delay_seconds": 0.15}})
                keys = [uuid4() for _ in range(level)]
                convs = [await self.conversation(i % len(ACCOUNTS)) for i in range(level)]
                started = time.monotonic()
                responses = await asyncio.gather(
                    *[
                        self.create(i % len(ACCOUNTS), convs[i], keys[i], i % 2)
                        for i in range(level)
                    ]
                )
                outcomes = []
                for i, response in enumerate(responses):
                    if response.status_code < 400:
                        outcomes.append((await self.terminal(i % len(ACCOUNTS), keys[i]))["state"])
                    else:
                        outcomes.append(response.json().get("error", "unknown"))
                await self.wait(self.idle, "exploration drained")
                self.report["scenarios"].append(
                    {
                        "name": "exploration",
                        "repeat": repetition + 1,
                        "load": level,
                        "arrival": "simultaneous",
                        "users": min(level, len(ACCOUNTS)),
                        "seconds": time.monotonic() - started,
                        "outcomes": outcomes,
                        "result": "passed",
                    }
                )

    async def report_results(self):
        async with self.engine.connect() as c:
            rows = (
                await c.execute(text("SELECT operation_id,state FROM planning_operations"))
            ).all()
            times = (
                (
                    await c.execute(
                        text(
                            "SELECT extract(epoch from(started_at-queued_at)) queue_seconds,extract(epoch from(finished_at-started_at)) execution_seconds,state FROM planning_runs"
                        )
                    )
                )
                .mappings()
                .all()
            )
        states = {str(row.operation_id): row.state for row in rows}
        for row in self.report["requests"]:
            if row["status"] < 400:
                row["result"] = states.get(row["operation_id"], "unfinished")
        self.report["observed_peaks"] = self.peaks
        self.report["run_timings"] = [
            {k: float(v) if v is not None and k.endswith("_seconds") else v for k, v in row.items()}
            for row in times
        ]
        self.report["fake"] = (await self.fake.get("/control/concurrency")).json()
        (self.results / "scenarios.json").write_text(
            json.dumps(self.report, ensure_ascii=False, indent=2)
        )


async def run(args):
    verification = Verification()
    try:
        await verification.login()
        if args.profile == "mcp":
            await verification.independent_mcp_limit()
        elif args.explore:
            await verification.exploration([int(n) for n in args.levels.split(",")], args.repeat)
        else:
            await verification.model_boundary()
            await verification.idempotency()
            await verification.shared_api_worker_model_limit()
            await verification.queued_and_sse()
            await verification.failures()
            await verification.duplicate_worker()
            await verification.dispatch_failure()
            await verification.lost_enqueue_ack()
            await verification.storage_outage()
            await verification.interrupted_api()
            await verification.interrupted_worker()
    finally:
        try:
            await verification.report_results()
        finally:
            await verification.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--explore", action="store_true")
    parser.add_argument("--profile", choices=("default", "mcp"), default="default")
    parser.add_argument("--levels", default="3,6")
    parser.add_argument("--repeat", type=int, default=1)
    asyncio.run(run(parser.parse_args()))
