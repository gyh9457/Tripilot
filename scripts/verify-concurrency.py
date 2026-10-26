#!/usr/bin/env python3
"""Isolated API/ARQ correctness and fake-service capacity exploration."""

import argparse
import csv
import json
import math
import os
import platform
import secrets
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from browser_e2e import (
    PYTHON,
    ROOT,
    Resources,
    available_ports,
    check_diagnostics,
    check_private_env,
    child_environment,
    docker,
    docker_ready,
    http_ready,
    request_json,
    wait_ready,
)


def environment(run_id, ports, results):
    required = {"pg", "redis", "fake", "api", "api2", "frontend"}
    if set(ports) != required or len(set(ports.values())) != len(ports):
        raise ValueError("Six distinct allocated ports are required")
    if any(not 1024 <= port <= 65535 for port in ports.values()):
        raise ValueError("Allocated ports must be unprivileged")
    env = child_environment(run_id, ports, results)
    env.update(
        {
            "PLANNING_ACTIVE_LIMIT": "3",
            "PLANNING_USER_LIMIT": "1",
            "PLANNING_EXECUTION_LIMIT": "1",
            "PLANNING_MODEL_LIMIT": "2",
            "PLANNING_MCP_LIMIT": "1",
            "PLANNING_PARSE_TIMEOUT_SECONDS": "10",
            "PLANNING_QUEUE_TIMEOUT_SECONDS": "20",
            "PLANNING_JOB_TIMEOUT_SECONDS": "10",
            "PLANNING_PERMIT_WAIT_SECONDS": "2",
            "PLANNING_SCAN_INTERVAL_SECONDS": "1",
            "PAID_USER_PER_MINUTE": "10000",
            "PAID_IP_PER_MINUTE": "10000",
            "CONCURRENCY_RESULTS_DIR": str(results),
        }
    )
    return env


def percentile(values, fraction):
    if not values:
        return None
    values = sorted(values)
    index = (len(values) - 1) * fraction
    low, high = math.floor(index), math.ceil(index)
    return values[low] + (values[high] - values[low]) * (index - low)


def summarize(rows):
    total = len(rows)
    rejects = {}
    for row in rows:
        if row["status"] >= 400:
            reason = row.get("error", "unknown")
            rejects[reason] = rejects.get(reason, 0) + 1
    return {
        "requests": total,
        "success_rate": sum(r.get("result") == "succeeded" for r in rows) / total
        if total
        else 0,
        "rejection_rate": sum(rejects.values()) / total if total else 0,
        "accepted_failure_rate": sum(
            r["status"] < 400
            and r.get("result") in {"failed", "timed_out", "interrupted"}
            for r in rows
        )
        / total
        if total
        else 0,
        "unfinished_rate": sum(
            r["status"] < 400 and r.get("result") == "unfinished" for r in rows
        )
        / total
        if total
        else 0,
        "rejections": rejects,
        "api_latency_seconds": {
            name: percentile([r["seconds"] for r in rows], value)
            for name, value in [("p50", 0.5), ("p95", 0.95), ("p99", 0.99)]
        },
    }


def resource_sample(resources):
    sample = {"time": time.time(), "missing": []}
    try:
        output = subprocess.check_output(
            [
                "docker",
                "stats",
                "--no-stream",
                "--format",
                "{{json .}}",
                *resources.containers,
            ],
            text=True,
            timeout=10,
        )
        sample["containers"] = [json.loads(line) for line in output.splitlines()]
    except (OSError, subprocess.SubprocessError, ValueError):
        sample["missing"].append("container CPU/RAM")
    try:
        pids = ",".join(str(p.pid) for p in resources.processes if p.poll() is None)
        sample["processes"] = (
            subprocess.check_output(
                ["ps", "-o", "pid=,pcpu=,rss=", "-p", pids],
                text=True,
                timeout=3,
            ).splitlines()
            if pids
            else []
        )
    except (OSError, subprocess.SubprocessError):
        sample["missing"].append("API/Worker CPU/RSS")
    return sample


def run_observed(resources, command, env, report):
    """Keep sampling during the load, not just before and after it."""
    stopped = threading.Event()

    def observe():
        while not stopped.wait(5):
            report["samples"].append(resource_sample(resources))

    observer = threading.Thread(target=observe, daemon=True)
    observer.start()
    try:
        resources.run("scenarios", command, ROOT / "backend", env, timeout=480)
    finally:
        stopped.set()
        observer.join(timeout=15)


def write_requests_csv(results, rows):
    fields = [
        "operation_id",
        "status",
        "seconds",
        "error",
        "result",
        "http_response_received",
        "load",
        "repeat",
    ]
    with (results / "requests.csv").open("w", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--explore", action="store_true")
    parser.add_argument("--profile", choices=("default", "mcp"), default="default")
    parser.add_argument(
        "--levels", default="3,6", help="Bounded request counts per exploration step"
    )
    parser.add_argument("--repeat", type=int, default=1)
    args = parser.parse_args(argv)
    levels = [int(n) for n in args.levels.split(",")]
    if (
        not levels
        or any(not 1 <= n <= 128 for n in levels)
        or not 1 <= args.repeat <= 5
    ):
        parser.error("levels must be 1..128 and repeat must be 1..5")
    check_private_env(ROOT)
    if not PYTHON.exists():
        raise RuntimeError("Install locked backend dependencies first")
    run_id = secrets.token_hex(6)
    results = ROOT / "test-results/concurrency" / run_id
    results.mkdir(parents=True)
    print(f"Concurrency run {run_id}: {results}", flush=True)
    resources = Resources(results)
    report = {
        "run_id": run_id,
        "kind": "local-fake-exploration" if args.explore else "concurrency-correctness",
        "started_at": time.time(),
        "environment": {
            "os": platform.platform(),
            "architecture": platform.machine(),
            "cpu_count": os.cpu_count(),
            "host_memory_bytes": None,
            "python": sys.version,
            "git_sha": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
            ).strip(),
            "dirty": bool(
                subprocess.check_output(
                    ["git", "status", "--porcelain"], cwd=ROOT, text=True
                )
            ),
            "api_processes": 2,
            "worker_processes": 1,
            "versions": {},
            "missing": [],
        },
        "samples": [],
        "result": "failed",
        "cleanup": False,
    }
    ports = {}
    failure = None
    try:
        try:
            report["environment"]["host_memory_bytes"] = (
                int(
                    subprocess.check_output(
                        ["sysctl", "-n", "hw.memsize"], text=True, timeout=3
                    )
                )
                if platform.system() == "Darwin"
                else os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
            )
        except (OSError, ValueError, subprocess.SubprocessError):
            report["environment"]["missing"].append("host physical RAM")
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
            name = f"tripilot-concurrency-{run_id}-{key}"
            resources.containers.append(name)
            docker(
                "run",
                "-d",
                "--name",
                name,
                "--label",
                f"tripilot.concurrency.run={run_id}",
                "-p",
                f"127.0.0.1::{exposed}",
                *extra,
                image,
            )
            ports[key] = int(docker("port", name, str(exposed)).rsplit(":", 1)[1])
        ports.update(zip(("fake", "api", "api2", "frontend"), available_ports(4)))
        env = environment(run_id, ports, results)
        if args.profile == "mcp":
            env["PLANNING_EXECUTION_LIMIT"] = "2"
        env["CONCURRENCY_PROFILE"] = args.profile
        report["configuration"] = {
            k: v
            for k, v in env.items()
            if k.startswith(("PLANNING_", "MODEL_", "PAID_"))
        }
        report["ports"] = ports
        report["environment"]["versions"] = json.loads(
            subprocess.check_output(
                [
                    str(PYTHON),
                    "-c",
                    'import importlib.metadata as m,json;print(json.dumps({n:m.version(n) for n in ["arq","uvicorn","sqlalchemy","redis","litellm","mcp","httpx"]}))',
                ],
                cwd=ROOT / "backend",
                env=env,
                text=True,
            )
        )
        pg, redis = resources.containers
        wait_ready(
            lambda: docker_ready(pg, "pg_isready", "-U", "tripilot").endswith(
                "accepting connections"
            ),
            [],
            "PostgreSQL",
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
        fake = resources.start(
            "fake",
            [str(PYTHON), "-m", "tests.concurrency_support.fake_services"],
            ROOT / "backend",
            env,
        )
        wait_ready(
            lambda: http_ready(f"http://127.0.0.1:{ports['fake']}/health"),
            [fake],
            "fake services",
        )
        api = resources.start(
            "api",
            [str(PYTHON), "-m", "tests.concurrency.bootstrap", "api"],
            ROOT / "backend",
            env,
        )
        api2_env = {
            **env,
            "E2E_API_PORT": str(ports["api2"]),
            "E2E_API2_PORT": str(ports["api"]),
        }
        api2 = resources.start(
            "api2",
            [str(PYTHON), "-m", "tests.concurrency.bootstrap", "api"],
            ROOT / "backend",
            api2_env,
        )
        worker = resources.start(
            "worker",
            [str(PYTHON), "-m", "tests.concurrency.bootstrap", "worker"],
            ROOT / "backend",
            env,
        )
        services = [fake, api, api2, worker]
        for key in ("api", "api2"):
            wait_ready(
                lambda key=key: http_ready(
                    f"http://127.0.0.1:{ports[key]}/api/v1/health/ready"
                ),
                services,
                key,
            )
        wait_ready(
            lambda: bool(
                docker_ready(redis, "redis-cli", "GET", "arq:queue:health-check")
            ),
            services,
            "ARQ",
        )
        report["samples"].append(resource_sample(resources))
        scenario_env = {
            **env,
            "CONCURRENCY_API_PID": str(api.pid),
            "CONCURRENCY_API2_PID": str(api2.pid),
            "CONCURRENCY_WORKER_PID": str(worker.pid),
            "CONCURRENCY_REDIS_CONTAINER": redis,
            "CONCURRENCY_PG_CONTAINER": pg,
        }
        command = [
            str(PYTHON),
            "-m",
            "tests.concurrency.scenarios",
            "--profile",
            args.profile,
        ]
        if args.explore:
            command += [
                "--explore",
                "--levels",
                args.levels,
                "--repeat",
                str(args.repeat),
            ]
        run_observed(resources, command, scenario_env, report)
        report["samples"].append(resource_sample(resources))
        scenario_report = json.loads((results / "scenarios.json").read_text())
        for process in services:
            if process.poll() is not None and process.pid not in scenario_report.get(
                "intentional_exits", []
            ):
                raise RuntimeError("A required service exited unexpectedly")
        report["scenarios"] = scenario_report
        report["load_summary"] = summarize(scenario_report["requests"])
        if args.explore:
            report["load_steps"] = [
                {
                    "load": level,
                    "repeat": repetition,
                    **summarize(
                        [
                            row
                            for row in scenario_report["requests"]
                            if row.get("load") == level
                            and row.get("repeat") == repetition
                        ]
                    ),
                }
                for repetition in range(1, args.repeat + 1)
                for level in levels
            ]
        write_requests_csv(results, scenario_report["requests"])
        report["queue_seconds"] = {
            name: percentile(
                [
                    r["queue_seconds"]
                    for r in scenario_report["run_timings"]
                    if r["queue_seconds"] is not None
                ],
                value,
            )
            for name, value in [("p50", 0.5), ("p95", 0.95), ("p99", 0.99)]
        }
        report["execution_seconds"] = {
            name: percentile(
                [
                    r["execution_seconds"]
                    for r in scenario_report["run_timings"]
                    if r["execution_seconds"] is not None
                ],
                value,
            )
            for name, value in [("p50", 0.5), ("p95", 0.95), ("p99", 0.99)]
        }
        report["result"] = "passed"
    except BaseException as exc:  # noqa: BLE001 - preserve diagnostics and cleanup on signals.
        failure = exc
        report["failure"] = type(exc).__name__
    finally:
        try:
            if "fake" in ports:
                records = request_json(
                    f"http://127.0.0.1:{ports['fake']}/control/records"
                )
                check_diagnostics(results, records)
        except Exception as exc:  # noqa: BLE001 - cleanup must survive diagnostic failure.
            failure = failure or exc
        try:
            resources.cleanup()
            report["cleanup"] = True
        except Exception as exc:  # noqa: BLE001 - cleanup must survive diagnostic failure.
            failure = failure or exc
        report["result"] = "failed" if failure else "passed"
        report["finished_at"] = time.time()
        (results / "summary.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2)
        )
    if failure:
        raise failure
    print("Concurrency verification passed; owned resources cleaned", flush=True)
    return 0


if __name__ == "__main__":

    def interrupted(signum, _frame):
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    try:
        raise SystemExit(main())
    except Exception as error:  # noqa: BLE001 - CLI reports failure with nonzero exit.
        print(f"Concurrency verification failed: {error}", file=sys.stderr)
        raise SystemExit(1)
