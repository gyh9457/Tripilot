"""Own the lifetime of one browser run; never reuse development data or processes."""

import json
import os
import secrets
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTHON = ROOT / "backend/.venv/bin/python"


def check_private_env(root):
    for directory in (root, root / "backend", root / "frontend"):
        for path in directory.glob(".env*"):
            if path.name != ".env.example" and path.is_file():
                raise RuntimeError(f"Private environment file found: {path}; use a clean checkout")


def child_environment(run_id, ports, results):
    # Do not forward provider keys, proxies, OTEL headers or development DB settings.
    env = {key: os.environ[key] for key in (
        "PATH", "HOME", "TMPDIR", "SYSTEMROOT", "LD_LIBRARY_PATH",
        "UV_CACHE_DIR", "UV_PYTHON_INSTALL_DIR", "PLAYWRIGHT_BROWSERS_PATH", "CI",
    ) if key in os.environ}
    env.update({
        "E2E_RUN_ID": run_id,
        "E2E_RESULTS_DIR": str(results),
        "E2E_ALLOWED_PORTS": ",".join(str(port) for port in ports.values()),
        **{f"E2E_{key.upper()}_PORT": str(port) for key, port in ports.items()},
        "DATABASE_URL": f"postgresql+asyncpg://tripilot:tripilot@127.0.0.1:{ports['pg']}/tripilot_e2e_{run_id}",
        "REDIS_URL": f"redis://127.0.0.1:{ports['redis']}/0",
        "LLM_BASE_URL": f"http://127.0.0.1:{ports['fake']}/v1",
        "LLM_API_KEY": "e2e-only",
        "LLM_MODEL": "gpt-4o-mini",
        "AMAP_MCP_KEY": "e2e-only",
        "JWT_SECRET": "e2e-only-not-production",
        "COOKIE_SECURE": "false",
        "APP_ENV": "test",
        "REGISTRATION_ENABLED": "false",
        "NEXT_PUBLIC_REGISTRATION_ENABLED": "false",
        "MODEL_USER_DAILY_LIMIT": "1000",
        "MODEL_GLOBAL_DAILY_LIMIT": "5000",
        "FRONTEND_URL": f"http://127.0.0.1:{ports['frontend']}",
        "CORS_ORIGINS": f"http://127.0.0.1:{ports['frontend']}",
        "NEXT_PUBLIC_API_URL": f"http://127.0.0.1:{ports['api']}/api/v1",
        "NEXT_TELEMETRY_DISABLED": "1",
        "OTEL_ENABLED": "false", "OTEL_METRICS_ENABLED": "false",
        "LITELLM_LOCAL_MODEL_COST_MAP": "True",
        "PYTHONUNBUFFERED": "1", "npm_config_userconfig": "/dev/null",
        "NO_PROXY": "*",
    })
    return env


def wait_ready(check, processes, name, timeout=90):
    deadline = time.monotonic() + timeout
    while True:
        for process in processes:
            if process.poll() is not None:
                raise RuntimeError(f"{name}: process exited with {process.returncode}")
        if check():
            return
        if time.monotonic() >= deadline:
            raise RuntimeError(f"{name}: readiness timed out after {timeout}s")
        time.sleep(0.2)


def request_json(url):
    # No environment proxy lookup even for readiness and diagnostics.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(url, timeout=3) as response:
        return json.load(response)


def http_ready(url):
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(url, timeout=2) as response:
            return response.status == 200
    except (OSError, urllib.error.URLError):
        return False


def check_diagnostics(results, records):
    path = results / "network-violations.jsonl"
    if path.exists() and path.stat().st_size:
        raise RuntimeError("Unexpected network call; see network-violations.jsonl")
    if records.get("violations"):
        raise RuntimeError("Unexpected protocol request; see fake-records.json")


class Resources:
    def __init__(self, results):
        self.results = results
        self.processes = []
        self.containers = []
        self.logs = []

    def start(self, name, command, cwd, env):
        log = (self.results / f"{name}.log").open("w")
        self.logs.append(log)
        process = subprocess.Popen(command, cwd=cwd, env=env, stdout=log,
                                   stderr=subprocess.STDOUT, start_new_session=True)
        self.processes.append(process)
        return process

    def run(self, name, command, cwd, env, timeout=120):
        started = time.monotonic()
        print(f"[{name}] started", flush=True)
        process = self.start(name, command, cwd, env)
        try:
            code = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"{name} timed out after {timeout}s") from exc
        elapsed = round(time.monotonic() - started, 2)
        with (self.results / "timings.jsonl").open("a") as output:
            output.write(json.dumps({"stage": name, "seconds": elapsed, "exit_code": code}) + "\n")
        print(f"[{name}] exit={code} duration={elapsed}s", flush=True)
        if code:
            raise RuntimeError(f"{name} failed ({code}); see {self.results / (name + '.log')}")

    def cleanup(self):
        errors = []
        # Capture container logs before removal, even if they stopped unexpectedly.
        for name in self.containers:
            try:
                with (self.results / f"{name}.log").open("w") as log:
                    subprocess.run(["docker", "logs", name], stdout=log, check=False,
                                   stderr=subprocess.STDOUT, timeout=10)
            except (OSError, subprocess.TimeoutExpired) as exc:
                errors.append(str(exc))
        for process in reversed(self.processes):
            try:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGTERM)
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        os.killpg(process.pid, signal.SIGKILL)
                        process.wait(timeout=5)
            except ProcessLookupError:
                pass  # The owned process exited between poll and signal delivery.
            except (OSError, subprocess.TimeoutExpired) as exc:
                errors.append(str(exc))
        for name in reversed(self.containers):
            try:
                completed = subprocess.run(["docker", "rm", "-fv", name], check=False,
                                           capture_output=True, text=True, timeout=20)
                if completed.returncode:
                    errors.append(f"Failed to remove {name}: {completed.stderr}")
            except (OSError, subprocess.TimeoutExpired) as exc:
                errors.append(str(exc))
        for log in self.logs:
            log.close()
        if errors:
            raise RuntimeError("Resource cleanup failed: " + "; ".join(errors))


def docker(*arguments):
    completed = subprocess.run(["docker", *arguments], capture_output=True, text=True, timeout=90, check=False)
    if completed.returncode:
        raise RuntimeError(f"docker {arguments[0]} failed: {completed.stderr}")
    return completed.stdout.strip()


def docker_ready(*arguments):
    completed = subprocess.run(["docker", "exec", *arguments], capture_output=True, check=False,
                               text=True, timeout=5)
    return completed.stdout.strip() if completed.returncode == 0 else ""


def available_ports(count):
    holders = []
    try:
        for _ in range(count):
            holder = socket.socket()
            holder.bind(("127.0.0.1", 0))
            holders.append(holder)
        return [holder.getsockname()[1] for holder in holders]
    finally:
        for holder in holders:
            holder.close()


def start_browser_server(resources, run_id, env):
    dependencies = ROOT / "frontend/node_modules"
    playwright_version = json.loads((dependencies / "playwright/package.json").read_text())["version"]
    image = f"mcr.microsoft.com/playwright:v{playwright_version}-resolute"
    if subprocess.run(["docker", "image", "inspect", image], capture_output=True, timeout=10).returncode:
        resources.run("playwright-image", ["docker", "pull", image], ROOT, env, timeout=480)
    name = f"tripilot-e2e-{run_id}-playwright"
    resources.containers.append(name)
    docker("run", "-d", "--init", "--user", "pwuser", "--shm-size", "1g", "--pull", "never",
           "--name", name, "--label", f"tripilot.e2e.run={run_id}", "-p", "127.0.0.1::3000",
           "--mount", f"type=bind,source={dependencies},target=/tripilot/node_modules,readonly",
           image, "node", "/tripilot/node_modules/playwright/cli.js", "run-server",
           "--host", "0.0.0.0", "--port", "3000")
    address = docker("port", name, "3000").strip()
    wait_ready(lambda: http_ready(f"http://{address}/json"), [], "Playwright server", timeout=20)
    # Browser traffic to the two test origins is forwarded to the host runner.
    # Playwright Test and its Python probes still run directly on the runner.
    env["PW_TEST_CONNECT_WS_ENDPOINT"] = f"ws://{address}/"
    env["PW_TEST_CONNECT_EXPOSE_NETWORK"] = f"127.0.0.1:{env['E2E_FRONTEND_PORT']},127.0.0.1:{env['E2E_API_PORT']}"


def main():
    check_private_env(ROOT)
    if not PYTHON.exists() or not (ROOT / "frontend/node_modules/@playwright/test").exists():
        raise RuntimeError("Install locked backend/frontend dependencies and Chromium first")
    run_id = secrets.token_hex(6)
    results = ROOT / "frontend/test-results/browser-e2e" / run_id
    results.mkdir(parents=True)
    print(f"Run {run_id}; diagnostics: {results}", flush=True)
    resources = Resources(results)
    ports = {}
    env = None
    failure = None
    try:
        pg = f"tripilot-e2e-{run_id}-pg"
        redis = f"tripilot-e2e-{run_id}-redis"
        for name, image, port, extra in (
            (pg, "pgvector/pgvector:0.8.2-pg16", 5432, ["-e", "POSTGRES_USER=tripilot", "-e", "POSTGRES_PASSWORD=tripilot",
                                       "-e", f"POSTGRES_DB=tripilot_e2e_{run_id}",
                                       "--tmpfs", "/var/lib/postgresql/data"]),
            (redis, "redis:7", 6379, ["--tmpfs", "/data"]),
        ):
            # Unique names are registered before creation so interrupted docker run is cleaned too.
            resources.containers.append(name)
            docker("run", "-d", "--name", name, "--label", f"tripilot.e2e.run={run_id}",
                   "-p", f"127.0.0.1::{port}", *extra, image)
            mapped = int(docker("port", name, str(port)).rsplit(":", 1)[1])
            ports["pg" if name == pg else "redis"] = mapped
        spare = available_ports(3)
        ports.update(dict(zip(("fake", "api", "frontend"), spare)))
        if len(set(ports.values())) != 5:
            raise RuntimeError("Allocated duplicate ports")
        env = child_environment(run_id, ports, results)
        if os.environ.get("E2E_PLAYWRIGHT_CONTAINER") == "1":
            start_browser_server(resources, run_id, env)
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        (results / "run.json").write_text(json.dumps({
            "run_id": run_id, "git_sha": revision, "ports": ports,
            "containers": resources.containers,
        }, indent=2))
        wait_ready(lambda: docker_ready(pg, "pg_isready", "-U", "tripilot").endswith("accepting connections"),
                   [], "PostgreSQL")
        wait_ready(lambda: docker_ready(redis, "redis-cli", "ping") == "PONG", [], "Redis")
        migration_env = {**env, "MIGRATION_DATABASE_URL": env["DATABASE_URL"]}
        resources.run("migrations", [str(ROOT / "scripts/verify-migrations.sh")], ROOT, migration_env)
        resources.run("seed", [str(PYTHON), "-m", "tests.browser_support.data", "seed"], ROOT / "backend", env)
        resources.run("frontend-build", ["npm", "run", "build"], ROOT / "frontend", env, timeout=600)
        fake = resources.start("fake-services", [str(PYTHON), "-m", "tests.browser_support.fake_services"],
                               ROOT / "backend", env)
        api = resources.start("api", [str(PYTHON), "-m", "tests.browser_support.bootstrap", "api"],
                              ROOT / "backend", env)
        worker = resources.start("worker", [str(PYTHON), "-m", "tests.browser_support.bootstrap", "worker"],
                                 ROOT / "backend", env)
        frontend = resources.start("frontend", ["npm", "run", "start", "--", "--hostname", "127.0.0.1",
                                                "--port", str(ports["frontend"])], ROOT / "frontend", env)
        services = [fake, api, worker, frontend]
        wait_ready(lambda: http_ready(f"http://127.0.0.1:{ports['fake']}/health"), services, "fake services")
        wait_ready(lambda: http_ready(f"http://127.0.0.1:{ports['api']}/api/v1/health"), services, "API")
        wait_ready(lambda: http_ready(env["FRONTEND_URL"] + "/login"), services, "frontend")
        wait_ready(lambda: bool(docker_ready(redis, "redis-cli", "GET", "arq:queue:health-check")),
                   services, "ARQ heartbeat")
        resources.run("browser", ["npm", "run", "test:e2e", "--", *sys.argv[1:]], ROOT / "frontend", env,
                      timeout=300)
        for service in services:
            if service.poll() is not None:
                raise RuntimeError("A service exited during browser verification")
    except BaseException as exc:  # noqa: BLE001 - cleanup must run for signals and subprocess errors.
        failure = exc
    finally:
        try:
            records = request_json(f"http://127.0.0.1:{ports['fake']}/control/records") if "fake" in ports else {}
            (results / "fake-records.json").write_text(json.dumps(records, ensure_ascii=False, indent=2))
            check_diagnostics(results, records)
        except Exception as exc:  # noqa: BLE001 - diagnostics failure must not prevent resource cleanup.
            failure = failure or exc
        try:
            resources.cleanup()
        except Exception as exc:  # noqa: BLE001 - preserve the original verification failure.
            failure = failure or exc
    if failure:
        raise failure
    print("Browser E2E passed; owned resources cleaned", flush=True)


def interrupted(signum, _frame):
    raise SystemExit(128 + signum)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    try:
        main()
    except Exception as error:  # noqa: BLE001 - CLI reports errors with a nonzero exit code.
        print(f"Browser E2E failed: {error}", file=sys.stderr)
        sys.exit(1)
