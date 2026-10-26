#!/usr/bin/env python3
"""Isolated two-API/worker cancellation verification against real HTTP suppliers."""

import argparse
import asyncio
import importlib.util
import json
import secrets
import signal
import sys
import time
from pathlib import Path

from browser_e2e import (
    PYTHON,
    ROOT,
    Resources,
    available_ports,
    check_diagnostics,
    check_private_env,
    docker,
    docker_ready,
    http_ready,
    request_json,
    wait_ready,
)


def scenarios():
    sys.path.insert(0, str(ROOT / "backend"))
    from tests.concurrency.bootstrap import prepare

    prepare()
    from uuid import uuid4

    from tests.concurrency import scenarios as existing

    existing.ACTIVE = "('reserved','dispatch_pending','queued','running','suspect','cancel_requested')"
    existing.TERMINAL.add("cancelled")

    async def run():
        v = existing.Verification()
        evidence = []
        try:
            await v.login()
            # Cancellation hits API2 while the executing request remains on API1.
            await v.reset({"llm.requirement_incomplete": {"block": True}})
            keys = [uuid4(), uuid4()]
            requests = [asyncio.create_task(v.parse(i, keys[i])) for i in range(2)]
            await v.wait(
                lambda: v.fake_counter("llm", 2), "two independent live model requests"
            )
            began = time.monotonic()
            cancelled = await v.request(
                0, "POST", f"/operations/{keys[0]}/cancel", api=1
            )
            assert cancelled.status_code in (200, 202), cancelled.text
            assert (await v.terminal(0, keys[0]))["state"] == "cancelled"

            async def disconnected():
                snapshot = (await v.fake.get("/control/concurrency")).json()
                return (
                    snapshot
                    if any(
                        e.get("outcome") == "disconnected" for e in snapshot["journal"]
                    )
                    else None
                )

            observed = await v.wait(
                disconnected, "real model HTTP disconnect", timeout=2
            )
            assert time.monotonic() - began <= 2
            assert observed["counters"]["llm"]["current"] == 1, observed
            starts = sum(e["event"] == "start" for e in observed["journal"])
            assert (
                await v.request(0, "POST", f"/operations/{keys[0]}/cancel", api=1)
            ).status_code == 200
            replay = await v.parse(0, keys[0], api=1)
            assert (
                replay.status_code == 409
                and replay.json()["error"] == "operation_cancelled"
            ), replay.text
            await v.release()
            responses = await asyncio.gather(*requests)
            assert responses[1].status_code == 200, responses[1].text
            await v.wait(v.idle, "cancelled request and unrelated request cleaned")
            final = (await v.fake.get("/control/concurrency")).json()
            assert sum(e["event"] == "start" for e in final["journal"]) == starts
            evidence.append(
                {
                    "scenario": "cross-api-parse-disconnect-and-isolation",
                    "supplier": final,
                }
            )

            # Worker owns generation; separate API requests cancel queued and running work.
            await v.reset({"llm.generation_tools": {"block": True}})
            conversations = [await v.conversation(i) for i in range(2)]
            running, queued = uuid4(), uuid4()
            assert (await v.create(0, conversations[0], running)).status_code == 201
            await v.wait(
                lambda: v.fake_counter("llm.generation_tools", 1), "worker model call"
            )
            assert (
                await v.create(1, conversations[1], queued, api=1)
            ).status_code == 201
            assert (await v.operation(1, queued))["state"] in {
                "queued",
                "dispatch_pending",
            }
            denied = await v.request(1, "POST", f"/operations/{running}/cancel", api=1)
            assert denied.status_code == 404, denied.text
            queued_response = await v.request(
                1, "POST", f"/operations/{queued}/cancel", api=1
            )
            assert queued_response.status_code == 200, queued_response.text
            assert (await v.terminal(1, queued))["state"] == "cancelled"
            began = time.monotonic()
            response = await v.request(
                0, "POST", f"/operations/{running}/cancel", api=1
            )
            assert response.status_code in (200, 202), response.text
            assert (await v.terminal(0, running))["state"] == "cancelled"
            supplier = await v.wait(
                disconnected, "worker supplier disconnect", timeout=2
            )
            assert time.monotonic() - began <= 2
            await v.wait(v.idle, "worker finally releases all capacity")
            # Release gates after terminal and drain the residual ARQ job. Neither may start work.
            await v.release()
            await asyncio.sleep(1)
            final = (await v.fake.get("/control/concurrency")).json()
            assert [e for e in final["journal"] if e["event"] == "start"] == [
                e for e in supplier["journal"] if e["event"] == "start"
            ], final
            evidence.append(
                {
                    "scenario": "queued-cancel-and-worker-disconnect-no-late-dispatch",
                    "supplier": final,
                    "capacity": await v.counts(),
                }
            )
            # Exercise a real in-flight MCP tools/call, rather than cancelling
            # the model phase after MCP initialization has already completed.
            await v.reset({"mcp.tools/call": {"block": True}})
            tool_key = uuid4()
            tool_conversation = await v.conversation(0)
            assert (await v.create(0, tool_conversation, tool_key)).status_code == 201
            await v.wait(
                lambda: v.fake_counter("mcp.tools/call", 1), "real MCP tool held"
            )
            held = (await v.fake.get("/control/concurrency")).json()
            model_starts = [
                e
                for e in held["journal"]
                if e["event"] == "start" and e["operation"].startswith("llm.")
            ]
            assert len(model_starts) == 1, held
            assert held["counters"]["mcp_sessions"]["current"] == 1, held
            began = time.monotonic()
            response = await v.request(
                0, "POST", f"/operations/{tool_key}/cancel", api=1
            )
            assert response.status_code in (200, 202), response.text

            async def tool_disconnected():
                snapshot = (await v.fake.get("/control/concurrency")).json()
                return (
                    snapshot
                    if any(
                        e["operation"] == "mcp.tools/call"
                        and e.get("outcome") == "disconnected"
                        for e in snapshot["journal"]
                    )
                    else None
                )

            await v.wait(tool_disconnected, "in-flight MCP HTTP disconnect", timeout=2)
            assert time.monotonic() - began <= 2
            assert (await v.terminal(0, tool_key))["state"] == "cancelled"
            await v.wait(v.idle, "tool request, MCP session and permits cleaned")
            await v.release()
            await asyncio.sleep(1)
            final = (await v.fake.get("/control/concurrency")).json()
            assert [
                e
                for e in final["journal"]
                if e["event"] == "start" and e["operation"].startswith("llm.")
            ] == model_starts, final
            assert any(
                e["operation"] == "mcp.session"
                and e["event"] == "end"
                and e.get("outcome") in {"closed", "disconnected"}
                for e in final["journal"]
            ), final
            capacity = await v.counts()
            assert capacity["model"] == capacity["mcp"] == capacity["active"] == 0
            evidence.append(
                {
                    "scenario": "in-flight-MCP-disconnect-session-close-no-model-retry",
                    "supplier": final,
                    "capacity": capacity,
                }
            )
            # Capacity is reusable; cancellation does not poison shared clients.
            recovery = uuid4()
            response = await v.create(1, await v.conversation(1), recovery, api=1)
            assert response.status_code == 201, response.text
            assert (await v.terminal(1, recovery))["state"] == "succeeded"
            response = await v.request(1, "POST", f"/operations/{recovery}/cancel")
            assert (
                response.status_code == 200 and response.json()["state"] == "succeeded"
            )
            await v.wait(v.idle, "recovery clean")
            evidence.append(
                {
                    "scenario": "capacity-reuse-and-completed-result-wins",
                    "result": "passed",
                }
            )
        finally:
            (v.results / "cancellation.json").write_text(json.dumps(evidence, indent=2))
            await v.close()

    asyncio.run(run())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenarios", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.scenarios:
        scenarios()
        return
    check_private_env(ROOT)
    if not PYTHON.exists():
        raise RuntimeError("Install locked backend dependencies first")
    spec = importlib.util.spec_from_file_location(
        "verify_concurrency", ROOT / "scripts/verify-concurrency.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    run_id = secrets.token_hex(6)
    results = ROOT / "test-results/cancellation" / run_id
    results.mkdir(parents=True)
    print(f"Cancellation evidence: {results}", flush=True)
    resources, ports = Resources(results), {}
    report = {"result": "failed", "cleanup": False}
    try:
        for key, image, exposed, extra in (
            (
                "pg",
                "pgvector/pgvector:0.8.2-pg16",
                5432,
                [
                    "-e",
                    "POSTGRES_USER=tripilot",
                    "-e",
                    "POSTGRES_PASSWORD=tripilot",
                    "-e",
                    f"POSTGRES_DB=tripilot_e2e_{run_id}",
                    "--tmpfs",
                    "/var/lib/postgresql/data",
                ],
            ),
            ("redis", "redis:7", 6379, ["--tmpfs", "/data"]),
        ):
            name = f"tripilot-cancel-{run_id}-{key}"
            resources.containers.append(name)
            docker(
                "run",
                "-d",
                "--name",
                name,
                "--label",
                f"tripilot.cancellation.run={run_id}",
                "-p",
                f"127.0.0.1::{exposed}",
                *extra,
                image,
            )
            ports[key] = int(docker("port", name, str(exposed)).rsplit(":", 1)[1])
        ports.update(zip(("fake", "api", "api2", "frontend"), available_ports(4)))
        env = module.environment(run_id, ports, results)
        pg, redis = resources.containers
        wait_ready(
            lambda: docker_ready(pg, "pg_isready", "-U", "tripilot").endswith(
                "accepting connections"
            ),
            [],
            "PG",
        )
        wait_ready(
            lambda: docker_ready(redis, "redis-cli", "ping") == "PONG", [], "Redis"
        )
        resources.run(
            "migrations",
            [str(ROOT / "scripts/verify-migrations.sh")],
            ROOT,
            {**env, "MIGRATION_DATABASE_URL": env["DATABASE_URL"]},
        )
        resources.run(
            "seed",
            [str(PYTHON), "-m", "tests.concurrency.bootstrap", "seed"],
            ROOT / "backend",
            env,
        )
        services = [
            resources.start(
                "fake",
                [str(PYTHON), "-m", "tests.concurrency_support.fake_services"],
                ROOT / "backend",
                env,
            )
        ]
        for name in ("api", "api2", "worker"):
            service_env = (
                {
                    **env,
                    "E2E_API_PORT": str(ports[name]),
                    "E2E_API2_PORT": str(ports["api"]),
                }
                if name == "api2"
                else env
            )
            services.append(
                resources.start(
                    name,
                    [
                        str(PYTHON),
                        "-m",
                        "tests.concurrency.bootstrap",
                        "worker" if name == "worker" else "api",
                    ],
                    ROOT / "backend",
                    service_env,
                )
            )
        for name in ("api", "api2"):
            wait_ready(
                lambda name=name: http_ready(
                    f"http://127.0.0.1:{ports[name]}/api/v1/health/ready"
                ),
                services,
                name,
            )
        wait_ready(
            lambda: http_ready(f"http://127.0.0.1:{ports['fake']}/health"),
            services,
            "supplier",
        )
        wait_ready(
            lambda: bool(
                docker_ready(redis, "redis-cli", "GET", "arq:queue:health-check")
            ),
            services,
            "worker",
        )
        resources.run(
            "cancellation",
            [str(PYTHON), str(Path(__file__).resolve()), "--scenarios"],
            ROOT / "backend",
            env,
        )
        records = request_json(f"http://127.0.0.1:{ports['fake']}/control/records")
        check_diagnostics(results, records)
        assert all(p.poll() is None for p in services), "A service exited unexpectedly"
        report["result"] = "passed"
    finally:
        resources.cleanup()
        report["cleanup"] = True
        (results / "summary.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":

    def interrupted(signum, _frame):
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    main()
