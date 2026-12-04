#!/usr/bin/env python3
"""Verify release images in a disposable, guarded production Compose project."""

import argparse
import http.client
import ipaddress
import json
import os
import platform
import secrets
import shutil
import signal
import socket
import ssl
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUPPORT = ROOT / "backend/tests/deployment_support"


def private_environment_check(root: Path) -> None:
    for directory in (root, root / "backend", root / "frontend"):
        for path in directory.glob(".env*"):
            if path.is_file() and path.name != ".env.example":
                raise RuntimeError("Private environment files present; use a clean checkout")


def sanitized_environment() -> dict:
    return {key: os.environ[key] for key in ("PATH", "HOME", "DOCKER_HOST", "DOCKER_CONTEXT",
            "DOCKER_CONFIG", "TMPDIR", "CI") if key in os.environ}


def check_evidence(results: Path, counters: dict, records: dict) -> None:
    if any(value != 0 for value in counters.values()):
        raise RuntimeError("Namespace firewall recorded unexpected outbound traffic")
    violations = results / "network-violations.jsonl"
    if violations.exists() and violations.stat().st_size:
        raise RuntimeError("Browser or DNS recorded unexpected outbound traffic")
    if records.get("violations"):
        raise RuntimeError("Strict supplier protocol recorded violations")
    if not records.get("calls"):
        raise RuntimeError("No real supplier calls were verified")


class Run:
    def __init__(self, private: Path, results: Path, run_id: str):
        self.private, self.results, self.run_id = private, results, run_id
        self.env = sanitized_environment()
        self.secrets = []
        self.command = ["docker", "compose", "--project-name", "tripilot-verify-" + run_id,
                        "--env-file", str(private / "runtime.env"),
                        "-f", str(ROOT / "deploy/compose.production.yml"),
                        "-f", str(private / "overlay.yml")]

    def execute(self, command: list[str], *, timeout=120, input=None, check=True, name=None):
        started = time.monotonic()
        with tempfile.TemporaryFile(mode="w+t") as output_file:
            try:
                completed = subprocess.run(command, cwd=ROOT, env=self.env, input=input,
                    stdout=output_file, stderr=subprocess.STDOUT, text=True, timeout=timeout)
            finally:
                output_file.seek(0)
                output = output_file.read()
                if name:
                    sanitized = output
                    for value in self.secrets:
                        sanitized = sanitized.replace(value, "[redacted]")
                    (self.results / (name + ".log")).write_text(sanitized)
                    with (self.results / "timings.jsonl").open("a") as timings:
                        timings.write(json.dumps({"stage": name, "seconds": round(time.monotonic() - started, 2)}) + "\n")
        result = subprocess.CompletedProcess(command, completed.returncode, output, "")
        if check and result.returncode:
            raise RuntimeError(f"{name or command[0]} failed (exit {result.returncode})")
        return result

    def dc(self, *arguments, **kwargs):
        return self.execute(self.command + list(arguments), **kwargs)

    def health(self, *services):
        self.dc("up", "-d", "--wait", "--wait-timeout", "120", *services,
                timeout=150, name="health-" + "-".join(services))

    def counter(self, service):
        value = json.loads(self.dc("exec", "-T", service, "nft", "-j", "list", "table",
                                  "inet", "tripilot_verification").stdout)
        counts = [item["counter"]["packets"] for item in value["nftables"]
                  if item.get("counter", {}).get("name") == "denied"]
        if len(counts) != 1:
            raise RuntimeError("Firewall audit counter unavailable")
        return counts[0]

    def browser(self, phase):
        log_path = self.results / ("browser-" + phase + ".log")
        with log_path.open("w") as log:
            process = subprocess.Popen(self.command + ["run", "--rm", "--no-deps", "browser", phase],
                cwd=ROOT, env=self.env, stdout=log, stderr=subprocess.STDOUT)
            deadline = time.monotonic() + 240
            verified = set()
            try:
                while process.poll() is None:
                    if time.monotonic() > deadline:
                        raise RuntimeError("Browser deployment verification timed out")
                    for index in range(3):
                        checkpoint = self.private / "state" / f"disconnect-{index}.json"
                        if checkpoint.exists() and index not in verified:
                            trip = json.loads(checkpoint.read_text())["trip"]
                            self.wait_for_stream_cleanup(trip)
                            (self.private / "state" / f"disconnect-{index}.verified").touch()
                            verified.add(index)
                    time.sleep(0.2)
                if process.returncode:
                    raise RuntimeError(f"Browser {phase} failed; see {log_path}")
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=5)

    def wait_for_stream_cleanup(self, trip):
        # The held Worker legitimately owns a transaction during generation.
        # Audit only connections from the API namespace.
        api_id = self.dc("ps", "-q", "api-guard", timeout=5).stdout.strip()
        networks = json.loads(self.execute(["docker", "inspect", "--format",
            "{{json .NetworkSettings.Networks}}", api_id], timeout=5).stdout)
        addresses = [ipaddress.ip_address(network["IPAddress"]) for network in networks.values()]
        literals = ",".join(f"'{address}'" for address in addresses)
        deadline = time.monotonic() + 15
        while True:
            counts = self.dc("exec", "-T", "redis", "redis-cli", "--raw", "PUBSUB", "NUMSUB",
                f"trip:{trip}:status", f"trip:{trip}:progress", timeout=5).stdout.splitlines()
            redis_clear = len(counts) == 4 and counts[1] == counts[3] == "0"
            if redis_clear:
                # Redis unsubscribes before the API's request-scoped session closes.
                # Keep query text out of diagnostics, which are uploaded by CI.
                dangling = self.dc("exec", "-T", "db", "psql", "-U", "tripilot", "-d", "tripilot",
                    "-Atc", "SELECT pid, round(EXTRACT(EPOCH FROM clock_timestamp() - xact_start), 1) "
                    "FROM pg_stat_activity WHERE datname='tripilot' AND state='idle in transaction' "
                    "AND client_addr IN (" + literals + ") ORDER BY pid", timeout=5).stdout.splitlines()
                if not dangling:
                    return
            if time.monotonic() >= deadline:
                if not redis_clear:
                    raise RuntimeError("SSE disconnect retained Redis subscriptions after 15s")
                raise RuntimeError("SSE disconnect retained idle database transactions after 15s "
                    f"(PID|transaction age in seconds: {', '.join(dangling)})")
            time.sleep(0.2)

    def supplier_records(self):
        result = self.dc("exec", "-T", "fixture", "python", "-c",
            "import urllib.request,ssl;print(urllib.request.urlopen('https://127.0.0.1/control/records',context=ssl.create_default_context(cafile='/certs/ca.pem')).read().decode())")
        return json.loads(result.stdout)

    def audit(self):
        counters = {service: self.counter(service) for service in
                    ("api-guard", "worker-guard", "frontend-guard", "proxy-guard", "browser-guard")}
        records = self.supplier_records()
        (self.results / "firewall-counters.json").write_text(json.dumps(counters, indent=2))
        (self.results / "supplier-audit.json").write_text(json.dumps(records, ensure_ascii=False, indent=2))
        check_evidence(self.results, counters, records)

    def dependency_faults(self):
        probe = ("import urllib.request,urllib.error;\n"
                 "try: r=urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health/ready',timeout=5);print(r.status)\n"
                 "except urllib.error.HTTPError as e: print(e.code)")
        for service in ("db", "redis"):
            self.dc("stop", "--timeout", "5", service, timeout=30)
            try:
                status = self.dc("exec", "-T", "api", "python", "-c", probe).stdout.strip()
                if status != "503":
                    raise RuntimeError(f"API readiness did not fail when {service} stopped")
                worker = self.dc("exec", "-T", "worker", "python", "-m", "src.infrastructure.jobs.readiness", check=False)
                if worker.returncode == 0:
                    raise RuntimeError(f"Worker readiness accepted unavailable {service}")
            finally:
                self.health(service)
            self.health("api", "worker")
        self.dc("stop", "--timeout", "10", "worker", timeout=30)
        if self.dc("exec", "-T", "worker", "python", "-m", "src.infrastructure.jobs.readiness", check=False).returncode == 0:
            raise RuntimeError("Stopped Worker was considered ready")
        self.health("worker")
        (self.results / "dependency-faults.json").write_text(json.dumps({"db": "rejected", "redis": "rejected", "worker_stopped": "rejected", "recovered": True}))


def verify_port_boundary(run: Run) -> None:
    for service in ("api", "worker", "frontend", "db", "redis"):
        container = run.dc("ps", "-q", service).stdout.strip()
        bindings = json.loads(run.execute(["docker", "inspect", "--format",
            "{{json .HostConfig.PortBindings}}", container]).stdout)
        if bindings:
            raise RuntimeError("Internal service publishes host ports: " + service)
    (run.results / "port-boundary.json").write_text(json.dumps({
        "api": "internal", "worker": "internal", "frontend": "internal", "db": "internal", "redis": "internal"}))


def production_configuration_checks(run: Run, image: str) -> int:
    values = {"APP_ENV": "production", "DATABASE_URL": "postgresql+asyncpg://synthetic:synthetic@db:5432/tripilot",
        "REDIS_URL": "redis://redis:6379/0", "JWT_SECRET": "synthetic-only-secure-jwt-value-123456789",
        "COOKIE_SECURE": "true", "CORS_ORIGINS": "https://tripilot.test", "FRONTEND_URL": "https://tripilot.test",
        "LLM_BASE_URL": "https://llm.tripilot.test/v1", "REGISTRATION_ENABLED": "false"}
    cases = [("JWT_SECRET", "weak"), ("COOKIE_SECURE", "false"),
        ("CORS_ORIGINS", "https://tripilot.test/path"), ("CORS_ORIGINS", "http://tripilot.test"),
        ("LLM_BASE_URL", "http://llm.tripilot.test/v1"), ("REGISTRATION_ENABLED", "true")]
    count = 0
    for module in ("src.main", "src.infrastructure.jobs.worker"):
        for key, value in cases:
            command = ["docker", "run", "--rm", "--network", "none"]
            for field, setting in {**values, key: value}.items():
                command += ["-e", field + "=" + setting]
            result = run.execute(command + [image, "python", "-c", "import " + module], check=False)
            if result.returncode == 0 or key not in result.stdout:
                raise RuntimeError("Production image accepted an invalid " + key)
            if values["JWT_SECRET"] in result.stdout or "synthetic@db" in result.stdout:
                raise RuntimeError("Production configuration error exposed synthetic secret values")
            count += 1
    return count


def available_ports() -> tuple[int, int]:
    holders = [socket.socket(), socket.socket()]
    try:
        for holder in holders:
            holder.bind(("127.0.0.1", 0))
        return tuple(holder.getsockname()[1] for holder in holders)
    finally:
        for holder in holders:
            holder.close()


def certificates(run: Run, helper: str):
    directory = run.private / "certs"
    directory.mkdir()
    commands = [
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", "/certs/ca.key",
         "-out", "/certs/ca.pem", "-days", "1", "-subj", "/CN=Tripilot disposable deployment CA",
         "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign,cRLSign"],
        ["openssl", "req", "-newkey", "rsa:2048", "-nodes", "-keyout", "/certs/server.key",
         "-out", "/certs/server.csr", "-subj", "/CN=tripilot.test"],
        ["openssl", "x509", "-req", "-in", "/certs/server.csr", "-CA", "/certs/ca.pem", "-CAkey", "/certs/ca.key",
         "-CAcreateserial", "-out", "/certs/server.pem", "-days", "1", "-extfile", "/certs/san.cnf"],
        ["chmod", "0644", "/certs/server.key"],
    ]
    (directory / "san.cnf").write_text("subjectAltName=DNS:tripilot.test,DNS:mcp.amap.com,DNS:llm.tripilot.test,DNS:fixture,DNS:fonts.googleapis.com,DNS:fonts.gstatic.com,IP:127.0.0.1\nbasicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\n")
    for command in commands:
        run.execute(["docker", "run", "--rm", "--network", "none", "-v", f"{directory}:/certs", helper, *command])


def install_proxy_certificate(run: Run):
    # Mirror Certbot's relative live -> archive links.
    directory = run.private / "letsencrypt"
    archive = directory / "archive" / "tripilot.test"
    archive.mkdir(parents=True)
    lineage = directory / "live" / "tripilot.test"
    lineage.mkdir(parents=True)
    for source, name in (("server.pem", "fullchain"), ("server.key", "privkey")):
        target = archive / f"{name}1.pem"
        shutil.copyfile(run.private / "certs" / source, target)
        target.chmod(0o600)
        (lineage / f"{name}.pem").symlink_to(f"../../archive/tripilot.test/{target.name}")


def proxy_control(run: Run, mode: str):
    run.dc("exec", "-T", "proxy", "sh", "/etc/tripilot/nginx/control.sh", mode, name=f"proxy-{mode}")


def proxy_response(run: Run, port: int, path: str, *, tls=False):
    if tls:
        context = ssl.create_default_context(cafile=str(run.private / "certs" / "ca.pem"))
        client = http.client.HTTPSConnection("127.0.0.1", port, context=context, timeout=3)
    else:
        client = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        client.request("GET", path, headers={"Host": "tripilot.test"})
        response = client.getresponse()
        return response.status, response.headers, response.read()
    finally:
        client.close()


def verify_nginx_bootstrap(run: Run, ports: tuple[int, int]):
    path = "/.well-known/acme-challenge/deployment"
    challenge = run.private / "acme" / path.lstrip("/")
    challenge.parent.mkdir(parents=True)
    challenge.write_text("test-challenge")
    if proxy_response(run, ports[0], path)[::2] != (200, b"test-challenge"):
        raise RuntimeError("Nginx did not serve the HTTP ACME webroot")
    if proxy_response(run, ports[0], "/")[0] != 503:
        raise RuntimeError("Nginx exposed public business traffic before certificate provisioning")

    install_proxy_certificate(run)
    proxy_control(run, "reload")
    deadline = time.monotonic() + 10
    while True:
        try:
            status, _, body = proxy_response(run, ports[1], "/__deployment_tls", tls=True)
        except (OSError, http.client.HTTPException):
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.2)
        else:
            if (status, body) != (200, b"maintenance TLS ready"):
                raise RuntimeError("Nginx did not load the certificate in maintenance mode")
            status, headers, _ = proxy_response(run, ports[0], "/?test=1")
            if status == 503 and time.monotonic() < deadline:
                # Old HTTP-only workers can still answer as new TLS workers start.
                time.sleep(0.2)
                continue
            if status != 308 or headers.get("Location") != "https://tripilot.test/?test=1":
                raise RuntimeError(f"Nginx HTTPS redirect check failed: HTTP {status}, expected 308 and exact Location")
            break
    if proxy_response(run, ports[0], path)[::2] != (200, b"test-challenge"):
        raise RuntimeError("Nginx suppressed the ACME webroot after enabling HTTPS")
    status, headers, _ = proxy_response(run, ports[1], "/api/v1/health", tls=True)
    if status != 503 or headers.get("Retry-After") != "60":
        raise RuntimeError("Nginx HTTPS did not start in maintenance")


def overlay(run: Run, helper: str, browser: str, subnet: int, ports: tuple[int, int]):
    fixture_ip = f"172.{subnet}.241.10"
    proxy_ip = f"172.{subnet}.240.2"
    certs = str(run.private / "certs")
    state = str(run.private / "state")
    report = str(run.results)
    (run.private / "letsencrypt").mkdir()
    (run.private / "acme").mkdir()
    guard_names = {
        "api": (["data", "edge", "outbound"], "db:5432,redis:6379,fixture:443"),
        "worker": (["data", "outbound"], "db:5432,redis:6379,fixture:443"),
        "frontend": (["pages", "outbound"], "fixture:443"),
        "proxy": (["edge", "pages", "outbound"], "api-edge:8000,frontend-pages:3000,fixture:443"),
        "browser": (["edge", "outbound"], "tripilot.test:443,fixture:443"),
    }
    lines = ["services:"]
    for service, (networks, allowed) in guard_names.items():
        allowed = allowed.replace("fixture:443", fixture_ip + ":443")
        lines += [f"  {service}-guard:", f"    image: {helper}", "    user: root",
            "    cap_add: [NET_ADMIN]", "    command: [python, -m, tests.deployment_support.netguard]",
            "    sysctls:", '      net.ipv6.conf.all.disable_ipv6: "0"',
            "    extra_hosts:", f"      mcp.amap.com: {fixture_ip}", f"      llm.tripilot.test: {fixture_ip}",
            f"      fonts.googleapis.com: {fixture_ip}", f"      fonts.gstatic.com: {fixture_ip}",
            f"      tripilot.test: {proxy_ip}",
            f"    dns: [{fixture_ip}]", "    dns_search: ['.']", "    dns_opt: ['ndots:0']", "    environment:",
            f"      ALLOW_TCP: {allowed}", f"      DNS_IP: {fixture_ip}",
            "    healthcheck:", "      test: [CMD, test, -f, /tmp/firewall-ready]",
            "      interval: 1s", "      timeout: 1s", "      retries: 20", "    networks:"]
        for network in networks:
            aliases = f"{service}, api-edge" if service == "api" and network == "edge" else service
            if service == "frontend" and network == "pages":
                aliases += ", frontend-pages"
            lines += [f"      {network}:", f"        aliases: [{aliases}]"]
            if service == "proxy" and network == "edge":
                lines += [f"        ipv4_address: {proxy_ip}"]
            if service == "api" and network == "edge":
                lines += [f"        ipv4_address: 172.{subnet}.240.4"]
        if service == "proxy":
            lines += ["    ports:", f'      - "127.0.0.1:{ports[0]}:80"', f'      - "127.0.0.1:{ports[1]}:443"']
        if service == "browser":
            # Fixed run-local address allows asserting the real backend rate-limit identity.
            position = lines.index("  browser-guard:")
            edge_position = lines.index("      edge:", position)
            lines.insert(edge_position + 2, f"        ipv4_address: 172.{subnet}.240.3")
    for service in ("api", "worker", "frontend", "proxy", "migrate"):
        guard = "api" if service == "migrate" else service
        lines += [f"  {service}:", "    networks: !reset []", f"    network_mode: service:{guard}-guard"]
        if service != "migrate":
            lines += ["    depends_on:", f"      {guard}-guard: {{condition: service_healthy}}"]
        if service in ("api", "worker", "migrate"):
            lines += ["    environment:", "      SSL_CERT_FILE: /certs/ca.pem", "      REQUESTS_CA_BUNDLE: /certs/ca.pem",
                "      NO_PROXY: '*'", "    volumes:", f"      - {certs}/ca.pem:/certs/ca.pem:ro"]
        if service == "proxy":
            lines += ["    ports: !reset []"]
    lines += ["  fixture:", f"    image: {helper}", "    user: root",
        "    env_file:", f"      - {run.private}/runtime.env",
        "    command: [python, -m, tests.deployment_support.supplier]",
        "    environment:", "      E2E_RESULTS_DIR: /results", f"      FIXTURE_IP: {fixture_ip}",
        "    volumes:", f"      - {certs}:/certs:ro", f"      - {report}:/results",
        "    networks:", "      data: {}", "      outbound:", f"        ipv4_address: {fixture_ip}",
        "    healthcheck:", "      test: [CMD, python, -c, \"import urllib.request,ssl;urllib.request.urlopen('https://127.0.0.1/health',context=ssl.create_default_context(cafile='/certs/ca.pem'))\"]",
        "      interval: 1s", "      timeout: 3s", "      retries: 20",
        "  browser:", f"    image: {browser}", "    network_mode: service:browser-guard",
        "    environment:", "      NODE_EXTRA_CA_CERTS: /certs/ca.pem",

        "    volumes:", f"      - {certs}:/certs:ro", f"      - {state}:/state", f"      - {report}:/results",
        "    entrypoint: [sh, -ec, 'mkdir -p /root/.pki/nssdb; certutil -N --empty-password -d sql:/root/.pki/nssdb; certutil -A -d sql:/root/.pki/nssdb -n tripilot-run -t C,, -i /certs/ca.pem; exec node /browser/browser.mjs \"$$@\"', --]",
        "networks:", "  edge:", "    ipam:", "      config: !override", f"        - subnet: 172.{subnet}.240.0/28",
        "  outbound:", "    enable_ipv6: true", "    ipam:", "      config:",
        f"        - subnet: 172.{subnet}.241.0/24", f"        - subnet: fd00:{subnet}:241::/64"]
    (run.private / "overlay.yml").write_text("\n".join(lines) + "\n")


def migration_heads(run: Run, expected: list[str]):
    result = run.dc("run", "--rm", "--no-deps", "migrate", "python", "-c",
        "import asyncio,json;from sqlalchemy import text;from src.infrastructure.persistence.database import get_session_factory;\n"
        "async def main():\n async with get_session_factory()() as s:\n  print(json.dumps(sorted((await s.execute(text('SELECT version_num FROM alembic_version'))).scalars().all())))\nasyncio.run(main())")
    actual = json.loads(result.stdout.strip().splitlines()[-1])
    if actual != sorted(expected):
        raise RuntimeError("Database migration heads differ from this release")


def old_schema_upgrade(run: Run, database_url: str, expected: list[str]):
    """Upgrade an explicit prior schema; this does not claim an older release artifact."""
    run.dc("exec", "-T", "db", "psql", "-U", "tripilot", "-d", "postgres", "-c",
           "CREATE DATABASE deployment_old_schema")
    old_url = database_url.rsplit("/", 1)[0] + "/deployment_old_schema"
    missing_url = database_url.rsplit("/", 1)[0] + "/deployment_missing_database"
    name = "tripilot-verify-" + run.run_id + "-old-success"
    # Leave an actual successful old migration container in place during the negative probe.
    run.dc("run", "--no-deps", "--name", name, "-e", "DATABASE_URL=" + old_url,
        "migrate", "alembic", "upgrade", "a8b9c0d1e2f3", name="old-schema-initialize")
    run.dc("run", "--rm", "--no-deps", "-T", "-e", "DATABASE_URL=" + old_url,
        "migrate", "python", "-m", "src.infrastructure.cli.accounts", "create", "upgrade@tripilot.example",
        "--password-stdin", input="E2e-password-2099!\n", name="old-schema-account")
    failed = run.dc("run", "--rm", "--no-deps", "-e", "DATABASE_URL=" + missing_url,
        "migrate", check=False, name="expected-failed-new-migration")
    if failed.returncode == 0:
        raise RuntimeError("Migration to a nonexistent database unexpectedly succeeded")
    state = run.execute(["docker", "inspect", "--format", "{{.State.ExitCode}}", name]).stdout.strip()
    if state != "0":
        raise RuntimeError("Old successful migration fixture was not established")
    for service in ("api", "worker", "frontend", "proxy"):
        opened = run.execute(["docker", "ps", "-aq", "--filter",
            "label=com.docker.compose.project=tripilot-verify-" + run.run_id, "--filter",
            "label=com.docker.compose.service=" + service]).stdout.strip()
        if opened:
            raise RuntimeError("Application opened before the new migration gate")
    run.dc("run", "--rm", "--no-deps", "-e", "DATABASE_URL=" + old_url,
        "migrate", name="old-schema-upgrade")
    actual = run.dc("exec", "-T", "db", "psql", "-U", "tripilot", "-d", "deployment_old_schema", "-Atc",
        "SELECT version_num FROM alembic_version").stdout.strip().splitlines()
    preserved = run.dc("exec", "-T", "db", "psql", "-U", "tripilot", "-d", "deployment_old_schema", "-Atc",
        "SELECT count(*) FROM users WHERE email='upgrade@tripilot.example' AND is_active").stdout.strip()
    if actual != sorted(expected) or preserved != "1":
        raise RuntimeError("Prior-schema migration failed to preserve the account")
    run.execute(["docker", "rm", name])
    (run.results / "old-schema-upgrade.json").write_text(json.dumps({
        "from_schema": "a8b9c0d1e2f3", "to_heads": expected, "account_retained": True,
        "failed_new_migration": "rejected", "old_success_container_ignored": True,
        "applications_not_opened": True, "older_release_artifact": "not exercised"}, indent=2))


def inspect_persistence(run: Run, email: str, conversation: str, status: str):
    result = run.dc("exec", "-T", "fixture",
        "python", "-c", "import asyncio,json;from uuid import UUID;from tests.browser_support.data import check;"
        f"print(json.dumps(asyncio.run(check({email!r},UUID({conversation!r}),{status!r}))))", name="persistence-" + status)
    return json.loads(result.stdout.strip().splitlines()[-1])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True, help="Release JSON produced by build-release.py")
    parser.add_argument("--results", type=Path, default=ROOT / "test-results/deployment")
    args = parser.parse_args()
    private_environment_check(ROOT)
    manifest = json.loads(args.manifest.read_text())
    # Interface is intentionally strict: only release-generated immutable IDs are accepted.
    backend = manifest["images"]["backend"]["image_id"]
    frontend = manifest["images"]["frontend"]["image_id"]
    if not all(value.startswith("sha256:") for value in (backend, frontend)):
        raise RuntimeError("Verifier requires immutable local release image IDs")
    if manifest["public_build_config"] != {"NEXT_PUBLIC_API_URL": "/api/v1", "NEXT_PUBLIC_REGISTRATION_ENABLED": "false"}:
        raise RuntimeError("Release does not use the required same-origin public configuration")
    run_id = secrets.token_hex(6)
    results = args.results.resolve() / run_id
    results.mkdir(parents=True)
    print(f"Deployment run {run_id}; diagnostics: {results}", flush=True)
    summary = {"run_id": run_id, "host": platform.system(), "platform": manifest["platform"], "result": "failed",
        "release": {key: manifest.get(key) for key in ("revision", "source_hash", "dirty", "images", "migration_heads")}}
    with tempfile.TemporaryDirectory(prefix="tripilot-deployment-") as temporary:
        private = Path(temporary)
        (private / "state").mkdir()
        run = Run(private, results, run_id)
        helper, browser = "tripilot/verification:" + run_id, "tripilot/verification-browser:" + run_id
        failure = None
        configured = False
        try:
            for service in ("backend", "frontend"):
                image = manifest["images"][service]
                observed = run.execute(["docker", "image", "inspect", "--format", "{{.Id}}", image["ref"]]).stdout.strip()
                if observed != image["image_id"]:
                    raise RuntimeError("Release reference no longer matches its immutable image ID")
            run.execute(["docker", "build", "--platform", manifest["platform"], "--build-arg", "BACKEND_IMAGE=" + manifest["images"]["backend"]["ref"],
                "-t", helper, "-f", str(SUPPORT / "Dockerfile"), "."], timeout=600, name="fixture-build")
            run.execute(["docker", "build", "--platform", manifest["platform"], "-t", browser,
                "-f", str(SUPPORT / "Browser.Dockerfile"), "."], timeout=900, name="browser-build")
            summary["production_startup_rejections"] = production_configuration_checks(run, backend)
            certificates(run, helper)
            subnet = 20 + secrets.randbelow(9)
            ports = available_ports()
            overlay(run, helper, browser, subnet, ports)
            password, jwt = secrets.token_hex(24), secrets.token_hex(32)
            run.secrets = [password, jwt, "deployment-fake-only", "E2e-password-2099!"]
            values = {"BACKEND_IMAGE": backend, "FRONTEND_IMAGE": frontend,
                "TRIPILOT_RUNTIME_FILE": str(private / "runtime.env"), "SITE_ADDRESS": "tripilot.test",
                "PROXY_CERT_DIR": str(private / "letsencrypt"), "PROXY_ACME_WEBROOT": str(private / "acme"),
                "PROXY_IP": f"172.{subnet}.240.2",
                "PROXY_SUBNET": f"172.{subnet}.240.0/28", "POSTGRES_USER": "tripilot", "POSTGRES_DB": "tripilot",
                "POSTGRES_PASSWORD": password, "DATABASE_URL": f"postgresql+asyncpg://tripilot:{password}@db:5432/tripilot",
                "REDIS_URL": "redis://redis:6379/0", "APP_ENV": "production", "COOKIE_SECURE": "true",
                "REGISTRATION_ENABLED": "false", "JWT_SECRET": jwt, "CORS_ORIGINS": "https://tripilot.test",
                "FRONTEND_URL": "https://tripilot.test", "LLM_BASE_URL": "https://llm.tripilot.test/v1",
                "LLM_MODEL": "gpt-4o-mini", "LLM_API_KEY": "deployment-fake-only", "AMAP_MCP_KEY": "deployment-fake-only",
                "OTEL_ENABLED": "false", "OTEL_METRICS_ENABLED": "false", "LITELLM_LOCAL_MODEL_COST_MAP": "True"}
            (private / "runtime.env").write_text("".join(f"{key}={value}\n" for key, value in values.items()))
            (private / "runtime.env").chmod(0o600)
            run.dc("config", "--quiet")
            configured = True
            run.health("db", "redis", "fixture")
            run.health("api-guard", "worker-guard", "frontend-guard")
            # Prove the boundary counts a caught denial, then start fresh guarded namespaces.
            probe = run.dc("exec", "-T", "api-guard", "python", "-c",
                "import socket;s=socket.socket();s.settimeout(2);\ntry:s.connect(('203.0.113.1',443))\nexcept OSError:pass")
            if run.counter("api-guard") < 1:
                raise RuntimeError("Caught outbound probe was not recorded by the kernel firewall")
            summary["caught_denial_probe"] = True
            run.dc("exec", "-T", "api-guard", "nft", "reset", "counter", "inet", "tripilot_verification", "denied")
            old_schema_upgrade(run, values["DATABASE_URL"], manifest["migration_heads"])
            run.dc("run", "--rm", "--no-deps", "migrate", timeout=120, name="migrations")
            migration_heads(run, manifest["migration_heads"])
            for email in ("success@tripilot.example", "failure@tripilot.example"):
                run.dc("run", "--rm", "--no-deps", "-T", "migrate", "python", "-m", "src.infrastructure.cli.accounts",
                    "create", email, "--password-stdin", input="E2e-password-2099!\n", name="account-create")
            run.health("api", "worker", "frontend")
            untrusted = run.dc("exec", "-T", "api", "python", "-c",
                "import ssl,certifi,urllib.request,urllib.error;"
                "opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=certifi.where())));\n"
                "try: opener.open('https://llm.tripilot.test/health',timeout=3)\n"
                "except urllib.error.URLError as e:\n assert isinstance(e.reason,ssl.SSLCertVerificationError);print('untrusted CA rejected')\n"
                "else: raise AssertionError('untrusted CA accepted')")
            summary["untrusted_ca_rejected"] = untrusted.stdout.strip() == "untrusted CA rejected"
            run.health("proxy-guard", "browser-guard", "proxy")
            verify_nginx_bootstrap(run, ports)
            proxy_control(run, "require-tls")
            proxy_control(run, "active")
            for path in ("/__deployment_tls", "/api/v1/health/ready", "/api/v1/health/ready/"):
                if proxy_response(run, ports[1], path, tls=True)[0] != 404:
                    raise RuntimeError("Nginx exposed an internal deployment route")
            summary["nginx_bootstrap_and_maintenance"] = True
            verify_port_boundary(run)
            run.browser("flow")
            from hashlib import sha256
            source_key = "tripilot:rate:login-email-ip:" + sha256(f"proxy-proof@tripilot.example|172.{subnet}.240.3".encode()).hexdigest()
            source_count = run.dc("exec", "-T", "redis", "redis-cli", "--raw", "GET", source_key).stdout.strip()
            forged_key = "tripilot:rate:login-email-ip:" + sha256(b"proxy-proof@tripilot.example|203.0.113.99").hexdigest()
            forged_count = run.dc("exec", "-T", "redis", "redis-cli", "--raw", "GET", forged_key).stdout.strip()
            if source_count != "1" or forged_count:
                raise RuntimeError("Proxy did not preserve the real client identity or accepted spoofed forwarding headers")
            summary["proxy_client_identity"] = True
            success = json.loads((results / "success-browser.json").read_text())
            failed = json.loads((results / "failure-browser.json").read_text())
            summary["persisted_success"] = inspect_persistence(run, "success@tripilot.example", success["conversation"], "generated")
            summary["persisted_failure"] = inspect_persistence(run, "failure@tripilot.example", failed["conversation"], "failed")
            run.dc("exec", "-T", "redis", "redis-cli", "SET", "deployment:verification:marker", run_id)
            quota_query = "SELECT COALESCE(json_agg(q ORDER BY day,scope)::text,'[]') FROM (SELECT day,scope,used FROM model_daily_quotas) q"
            quotas_before = run.dc("exec", "-T", "db", "psql", "-U", "tripilot", "-d", "tripilot", "-Atc", quota_query).stdout.strip()
            run.audit()
            run.dependency_faults()
            # Recreate all service containers while retaining precisely this project's named volumes.
            run.dc("stop", "--timeout", "10", "api", "worker", "frontend", "proxy", "db", "redis", timeout=90, name="preserve-volumes-stop")
            run.dc("rm", "-f", "api", "worker", "frontend", "proxy", "db", "redis")
            guards = ("api-guard", "worker-guard", "frontend-guard", "proxy-guard", "browser-guard")
            run.dc("stop", "--timeout", "2", *guards)
            run.dc("rm", "-f", *guards)
            run.health("db", "redis", "fixture")
            run.health("api-guard", "worker-guard", "frontend-guard")
            run.dc("run", "--rm", "--no-deps", "migrate", name="migrations-recreate")
            migration_heads(run, manifest["migration_heads"])
            run.health("api", "worker", "frontend", "proxy-guard", "browser-guard", "proxy")
            run.dc("restart", "proxy", timeout=30)
            if run.dc("exec", "-T", "redis", "redis-cli", "--raw", "GET", "deployment:verification:marker").stdout.strip() != run_id:
                raise RuntimeError("Redis AOF data did not survive container recreation")
            quotas_after = run.dc("exec", "-T", "db", "psql", "-U", "tripilot", "-d", "tripilot", "-Atc", quota_query).stdout.strip()
            if quotas_before != quotas_after:
                raise RuntimeError("Stored quota rows did not survive container recreation")
            summary["quota_rows_retained"] = True
            # Supplier records are test diagnostics, so snapshot their old calls before replacement.
            run.browser("persist")
            run.audit()
            summary["result"] = "passed"
        except BaseException as error:
            failure = error
            summary["failure"] = type(error).__name__ + ": " + str(error)
        finally:
            if configured:
                try:
                    # Audit again even after business code catches an exception.
                    counters = {s: run.counter(s) for s in ("api-guard", "worker-guard", "frontend-guard", "proxy-guard", "browser-guard")}
                    (results / "final-firewall-counters.json").write_text(json.dumps(counters))
                    for guard in counters:
                        run.dc("exec", "-T", guard, "nft", "list", "table", "inet", "tripilot_verification", name="denied-endpoints-" + guard)
                    if any(counters.values()) or ((results / "network-violations.jsonl").exists() and (results / "network-violations.jsonl").stat().st_size):
                        raise RuntimeError("Final network audit contains denied attempts")
                except Exception as error:
                    failure = failure or error
                for action in (
                    lambda: run.dc("logs", "--no-color", name="services", check=False, timeout=30),
                    lambda: run.dc("down", "--volumes", "--remove-orphans", "--timeout", "10", timeout=90, name="owned-resource-cleanup"),
                ):
                    try:
                        action()
                    except Exception as error:
                        failure = failure or error
                # An interrupted compose-run CLI can leave a one-off container behind.
                label = "label=com.docker.compose.project=tripilot-verify-" + run_id
                for kind, listing, removal in (("containers", ["ps", "-aq"], ["rm", "-f"]),
                        ("networks", ["network", "ls", "-q"], ["network", "rm"]),
                        ("volumes", ["volume", "ls", "-q"], ["volume", "rm"])):
                    try:
                        owned = run.execute(["docker", *listing, "--filter", label]).stdout.split()
                        if owned:
                            run.execute(["docker", *removal, *owned], name="remaining-owned-" + kind)
                        if run.execute(["docker", *listing, "--filter", label]).stdout.strip():
                            raise RuntimeError("Owned " + kind + " remain after cleanup")
                    except Exception as error:
                        failure = failure or error
            try:
                run.execute(["docker", "image", "rm", helper, browser], check=False, name="fixture-image-cleanup")
            except Exception as error:
                failure = failure or error
            if failure:
                summary["result"] = "failed"
                summary["failure"] = type(failure).__name__ + ": " + str(failure)
            (results / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2))
        if failure:
            raise failure
    print("Isolated production deployment verification passed", flush=True)


if __name__ == "__main__":
    def interrupt(signum, _frame):
        raise SystemExit(128 + signum)
    signal.signal(signal.SIGTERM, interrupt)
    signal.signal(signal.SIGINT, interrupt)
    try:
        main()
    except Exception as error:
        print(f"Deployment verification failed: {error}", file=sys.stderr)
        sys.exit(1)
