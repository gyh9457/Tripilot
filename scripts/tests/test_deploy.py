"""Exercise the operator entrypoint against an executable Docker boundary."""
import json
import fcntl
import http.server
import importlib.util
import os
from pathlib import Path
import subprocess
import ssl
import sys
import tempfile
import threading
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "deploy.py"


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        runtime = self.root / "runtime"
        runtime.touch(mode=0o600)
        docker = self.root / "docker"
        docker.write_text('''#!/usr/bin/env python3
import json, os, sys, time
args = sys.argv[1:]
with open(os.environ["CALLS"], "a") as f: f.write(json.dumps(args) + "\\n")
if args[0] == "ps" and os.path.exists(os.environ["ACTIVE"]):
    print("synthetic-running-container")
if args[0] == "ps" and os.environ.get("RUNNING_APPS") and any("label=com.docker.compose.service=" + s in args for s in ("api", "worker")):
    print("synthetic-still-running-app")
if args[0] in ("stop", "rm"):
    if os.environ.get("CLEANUP_FAIL"): sys.exit(1)
    if os.path.exists(os.environ["ACTIVE"]): os.unlink(os.environ["ACTIVE"])
if "--images" in args:
    print("sha256:" + "e" * 64 if args[-2:] == ["db", "redis"] else os.environ.get("IMAGE", "sha256:" + "a" * 64))
if args[:2] == ["image", "inspect"]:
    print("sha256:" + "a" * 64 + "|linux/amd64|" + "c" * 40 + "|" + "b" * 64)
if os.environ.get("HANG") and "--name" in args:
    time.sleep(30)
if os.environ.get("FAIL") and os.environ["FAIL"] in " ".join(args):
    if "--name" in args:
        with open(os.environ["ACTIVE"], "w") as f: f.write(args[args.index("--name") + 1])
    print("synthetic-secret-do-not-disclose", file=sys.stderr)
    sys.exit(1)
''')
        docker.chmod(0o755)
        self.calls = self.root / "calls"
        self.active = self.root / "active-migration"
        self.env = {**os.environ, "PATH": str(self.root) + os.pathsep + os.environ["PATH"],
                    "TRIPILOT_RUNTIME_FILE": str(runtime), "CALLS": str(self.calls), "ACTIVE": str(self.active)}
        self.release = self.root / "release.json"
        self.manifest = {"dirty": False, "revision": "c" * 40, "source_hash": "b" * 64,
                         "platform": "linux/amd64", "migration_heads": ["test_head"],
                         "images": {kind: {"ref": "sha256:" + "a" * 64,
                                           "image_id": "sha256:" + "a" * 64}
                                    for kind in ("backend", "frontend")}}
        self.release.write_text(json.dumps(self.manifest))

    def run_command(self, command, fail="", extra=(), protected=True):
        protection = ["--data-protection-confirmed"] if command == "deploy" and protected else []
        result = subprocess.run([sys.executable, str(SCRIPT), command,
                                 "--url", "https://tripilot.example", "--release", str(self.release), *protection, *extra],
                                env={**self.env, "FAIL": fail}, capture_output=True, text=True)
        calls = [json.loads(line) for line in self.calls.read_text().splitlines()] if self.calls.exists() else []
        return result, [" ".join(call) for call in calls]

    def test_every_deploy_runs_fresh_migration_before_apps(self):
        for _ in range(2):
            result, calls = self.run_command("deploy")
            self.assertEqual(result.returncode, 0, result.stderr)
        migrations = [call for call in calls if "--name" in call and "python -m src.infrastructure.cli.migrate" in call]
        self.assertEqual(len(migrations), 2)
        self.assertLess(calls.index(migrations[0]), next(i for i, c in enumerate(calls) if "up -d --wait --wait-timeout 120 api worker frontend" in c))

    def test_reconcile_after_verified_stop_and_migration_before_apps(self):
        result, calls = self.run_command("deploy")
        self.assertEqual(result.returncode, 0, result.stderr)
        reconcile = next((c for c in calls if "src.infrastructure.jobs.reconcile --all --confirmed-stopped" in c), None)
        self.assertIsNotNone(reconcile)
        self.assertLess(next(i for i,c in enumerate(calls) if "stop -t 310 worker api frontend" in c), calls.index(reconcile))
        self.assertLess(next(i for i,c in enumerate(calls) if "--name" in c and "src.infrastructure.cli.migrate" in c), calls.index(reconcile))
        self.assertLess(calls.index(reconcile), next(i for i,c in enumerate(calls) if "up -d --wait --wait-timeout 120 api worker frontend" in c))

    def test_unconfirmed_app_exit_prevents_reconcile_and_reopen(self):
        self.env["RUNNING_APPS"] = "1"
        result, calls = self.run_command("deploy")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(any("src.infrastructure.jobs.reconcile" in c for c in calls))
        self.assertFalse(any("up -d --wait --wait-timeout 120 api worker frontend" in c for c in calls))

    def test_heads_failure_keeps_maintenance(self):
        result, calls = self.run_command("deploy", "-m src.infrastructure.cli.verify_migrations")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(any("up -d --wait --wait-timeout 120 api worker frontend" in c for c in calls))

    def test_https_failure_does_not_activate_business(self):
        result, calls = self.run_command("deploy", "https://tripilot.example/__deployment_tls")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(any(c.endswith("/etc/tripilot/nginx/control.sh active") for c in calls))

    def test_update_requires_data_protection_ack_before_mutations(self):
        result, calls = self.run_command("update")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(calls, [])
        result, calls = self.run_command("update", extra=("--data-protection-confirmed",))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(any("stop -t 310 worker api frontend" in c for c in calls))

    def test_reload_proxy_only_invokes_the_nginx_certificate_reload(self):
        result, calls = self.run_command("reload-proxy")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0].endswith("exec -T proxy sh /etc/tripilot/nginx/control.sh reload"))

    def test_stop_never_deletes_volumes(self):
        result, calls = self.run_command("stop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(any("stop -t 310" in c for c in calls))
        self.assertFalse(any("down" in c or "volume rm" in c for c in calls))

    def test_config_is_quiet_and_status_has_no_environment(self):
        for command in ("config", "status"):
            result, calls = self.run_command(command)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(any("config --quiet" in c for c in calls))
        self.assertTrue(any("ps --format" in c for c in calls))
        self.assertFalse(any("inspect" in c or "--environment" in c for c in calls))

    def test_mutable_image_is_rejected_before_service_mutations(self):
        self.env["IMAGE"] = "tripilot/backend:latest"
        result, calls = self.run_command("deploy")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(any("up -d" in c for c in calls))

    def test_wrong_https_origin_is_rejected_before_mutations(self):
        result, calls = self.run_command("deploy", "FRONTEND_URL")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(any("up -d" in c for c in calls))

    def test_https_smoke_uses_get_without_printing_body(self):
        result, calls = self.run_command("deploy")
        self.assertEqual(result.returncode, 0, result.stderr)
        smoke = [call for call in calls if "ssl.create_default_context()" in call]
        self.assertTrue(smoke)
        self.assertTrue(all("exec -T api python -c" in call and "ProxyHandler({})" in call for call in smoke))
        self.assertTrue(all("response.status != 200" in call and "print(" not in call for call in smoke))

    def test_partial_release_mix_is_rejected_before_mutations(self):
        self.manifest["images"]["frontend"]["image_id"] = "sha256:" + "d" * 64
        self.release.write_text(json.dumps(self.manifest))
        result, calls = self.run_command("deploy")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(any("up -d" in call for call in calls))

    def test_dirty_release_is_rejected_before_docker(self):
        self.manifest["dirty"] = True
        self.release.write_text(json.dumps(self.manifest))
        result, calls = self.run_command("deploy")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(calls, [])

    def test_post_activation_failure_restores_maintenance(self):
        result, calls = self.run_command("deploy", "https://tripilot.example/api/v1/health")
        self.assertNotEqual(result.returncode, 0)
        active = next(i for i, call in enumerate(calls) if call.endswith("/etc/tripilot/nginx/control.sh active"))
        self.assertTrue(any(call.endswith("/etc/tripilot/nginx/control.sh maintenance") for call in calls[active + 1:]))

    def test_maintenance_and_tls_probe_precede_stopping_old_applications(self):
        result, calls = self.run_command("deploy")
        self.assertEqual(result.returncode, 0, result.stderr)
        ready = next(i for i, call in enumerate(calls) if "--wait-timeout 120 proxy" in call)
        self.assertIn("--force-recreate", calls[ready])
        maintenance = next(i for i, call in enumerate(calls) if call.endswith("/etc/tripilot/nginx/control.sh maintenance"))
        stop = next(i for i, call in enumerate(calls) if "stop -t 310 worker api frontend" in call)
        self.assertLess(ready, maintenance)
        tls = next(i for i, call in enumerate(calls) if call.endswith("/etc/tripilot/nginx/control.sh require-tls"))
        self.assertLess(maintenance, tls)
        self.assertLess(tls, stop)

    def test_missing_nginx_tls_keeps_maintenance_and_skips_migration(self):
        result, calls = self.run_command("deploy", "control.sh require-tls")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Nginx HTTPS maintenance listener unavailable", result.stderr)
        self.assertFalse(any("stop -t 310 worker api frontend" in call for call in calls))
        self.assertFalse(any("src.infrastructure.cli.migrate" in call for call in calls))

    def test_failed_migration_stops_and_removes_only_owned_named_container(self):
        result, calls = self.run_command("deploy", "-m src.infrastructure.cli.migrate")
        self.assertNotEqual(result.returncode, 0)
        migration = next(call for call in calls if "--name" in call)
        words = migration.split()
        name = words[words.index("--name") + 1]
        self.assertTrue(name.startswith("tripilot-production-migrate-"))
        self.assertLess(calls.index(migration), calls.index("stop --time 10 " + name))
        self.assertLess(calls.index("stop --time 10 " + name), calls.index("rm " + name))
        self.assertFalse(any("up -d --wait --wait-timeout 120 api worker frontend" in c for c in calls))
        self.assertFalse(any(c.endswith("/etc/tripilot/nginx/control.sh active") for c in calls))
        self.assertNotIn("synthetic-secret", result.stderr + result.stdout)

    def test_failed_reconciliation_stops_only_its_owned_container_and_keeps_maintenance(self):
        result, calls = self.run_command("deploy", "-m src.infrastructure.jobs.reconcile")
        self.assertNotEqual(result.returncode, 0)
        reconcile = next(call for call in calls if "-m src.infrastructure.jobs.reconcile" in call)
        words = reconcile.split()
        self.assertIn("--name", words)
        name = words[words.index("--name") + 1]
        self.assertIn("stop --time 10 " + name, calls)
        self.assertIn("rm " + name, calls)
        self.assertFalse(any("up -d --wait --wait-timeout 120 api worker frontend" in call for call in calls))
        self.assertNotIn("synthetic-secret", result.stderr + result.stdout)

    def test_concurrent_operation_is_rejected_before_docker(self):
        with (self.root / ".tripilot-production.lock").open("w") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            result, calls = self.run_command("deploy")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(calls, [])

    def test_deploy_requires_data_protection_ack(self):
        result, calls = self.run_command("deploy", protected=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(calls, [])

    def test_timed_out_compose_migration_cli_triggers_owned_container_cleanup(self):
        wrapper = "import runpy,sys; ns=runpy.run_path(sys.argv[1]); " \
                  "ns['main'].__globals__['MIGRATION_TIMEOUT']=0.1; " \
                  "sys.argv=sys.argv[1:]; sys.exit(ns['main']())"
        result = subprocess.run([sys.executable, "-c", wrapper, str(SCRIPT), "deploy",
                                 "--url", "https://tripilot.example", "--release", str(self.release),
                                 "--data-protection-confirmed"],
                                env={**self.env, "HANG": "1"}, capture_output=True, text=True)
        calls = [json.loads(line) for line in self.calls.read_text().splitlines()]
        migration = next(call for call in calls if "--name" in call)
        name = migration[migration.index("--name") + 1]
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(["stop", "--time", "10", name], calls)
        self.assertIn(["rm", name], calls)
        self.assertFalse(any("api" in call and "up" in call for call in calls))

    def test_unfinished_migration_blocks_next_attempt_when_cleanup_fails(self):
        self.env["CLEANUP_FAIL"] = "1"
        result, calls = self.run_command("deploy", "-m src.infrastructure.cli.migrate")
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(self.active.exists())
        previous_count = len(calls)
        result, calls = self.run_command("deploy")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unfinished migration", result.stderr.lower())
        self.assertFalse(any("--name" in call or "up -d" in call for call in calls[previous_count:]))


class TlsSmokeTests(unittest.TestCase):
    def test_tls_smoke_rejects_untrusted_ca_and_wrong_hostname(self):
        spec = importlib.util.spec_from_file_location("deploy", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            certificate, key = root / "certificate.pem", root / "key.pem"
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                            "-days", "1", "-subj", "/CN=localhost",
                            "-addext", "subjectAltName=DNS:localhost", "-keyout", str(key),
                            "-out", str(certificate)], check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

            class Handler(http.server.BaseHTTPRequestHandler):
                def do_GET(self):
                    if self.path == "/redirect":
                        self.send_response(302)
                        self.send_header("Location", "/")
                        self.end_headers()
                        return
                    body, content_type = {
                        "/maintenance": (b"maintenance TLS ready", "text/plain"),
                        "/health": (b'{"status":"ok"}', "application/json"),
                    }.get(self.path, (b"<html>synthetic-auth-response-must-not-be-printed</html>", "text/html"))
                    self.send_response(200)
                    self.send_header("Content-Type", content_type)
                    self.end_headers()
                    self.wfile.write(body)

                def log_message(self, *args):
                    pass

            server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(certificate, key)
            server.socket = context.wrap_socket(server.socket, server_side=True)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                origin = f"https://localhost:{server.server_port}"
                env = {**os.environ, "HTTPS_PROXY": "http://127.0.0.1:1",
                       "SSL_CERT_DIR": str(root)}
                untrusted = subprocess.run([sys.executable, "-c", module.HTTPS_SMOKE, origin, "page"],
                                           env={**env, "SSL_CERT_FILE": ""}, capture_output=True)
                self.assertNotEqual(untrusted.returncode, 0)
                trusted = subprocess.run([sys.executable, "-c", module.HTTPS_SMOKE, origin, "page"],
                                         env={**env, "SSL_CERT_FILE": str(certificate)}, capture_output=True)
                self.assertEqual(trusted.returncode, 0, trusted.stderr)
                self.assertEqual(trusted.stdout, b"")
                wrong_host = subprocess.run([sys.executable, "-c", module.HTTPS_SMOKE,
                                             origin.replace("localhost", "127.0.0.1"), "page"],
                                            env={**env, "SSL_CERT_FILE": str(certificate)}, capture_output=True)
                self.assertNotEqual(wrong_host.returncode, 0)
                wrong_sentinel = subprocess.run([sys.executable, "-c", module.HTTPS_SMOKE, origin, "maintenance"],
                                                env={**env, "SSL_CERT_FILE": str(certificate)}, capture_output=True)
                self.assertNotEqual(wrong_sentinel.returncode, 0)
                for path, kind in (("/maintenance", "maintenance"), ("/health", "health")):
                    healthy = subprocess.run([sys.executable, "-c", module.HTTPS_SMOKE, origin + path, kind],
                                             env={**env, "SSL_CERT_FILE": str(certificate)}, capture_output=True)
                    self.assertEqual(healthy.returncode, 0, healthy.stderr)
                    self.assertEqual(healthy.stdout, b"")
                redirected = subprocess.run([sys.executable, "-c", module.HTTPS_SMOKE, origin + "/redirect", "page"],
                                            env={**env, "SSL_CERT_FILE": str(certificate)}, capture_output=True)
                self.assertNotEqual(redirected.returncode, 0)
            finally:
                server.shutdown()
                server.server_close()
                thread.join()


if __name__ == "__main__":
    unittest.main()
