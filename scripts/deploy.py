#!/usr/bin/env python3
"""Fail-closed single-host operations. Never expand or print runtime secrets."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import uuid
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
MIGRATION_TIMEOUT = 180
PROXY_CONTROL = "/etc/tripilot/nginx/control.sh"
HTTPS_SMOKE = """import json,ssl,sys,urllib.request
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),
    NoRedirect(),urllib.request.HTTPSHandler(context=ssl.create_default_context()))
with opener.open(sys.argv[1],timeout=15) as response:
    if response.status != 200 or response.geturl()!=sys.argv[1]:
        raise SystemExit(1)
    kind=sys.argv[2]
    body=response.read(8192)
    if kind=='maintenance' and body!=b'maintenance TLS ready':
        raise SystemExit(1)
    if kind=='health' and json.loads(body)!={'status':'ok'}:
        raise SystemExit(1)
    if kind=='page' and (response.headers.get_content_type()!='text/html' or b'<html' not in body.lower()):
        raise SystemExit(1)
"""


class OperationError(Exception):
    pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("config", "deploy", "update", "stop", "status", "account", "reload-proxy"))
    parser.add_argument("--url", help="Exact public HTTPS origin, with no credentials or query")
    parser.add_argument("--release", type=Path, help="Public release.json manifest; required for deploy/update")
    parser.add_argument("--data-protection-confirmed", action="store_true",
                        help="A usable protection point and recovery owner have been confirmed")
    parser.add_argument("--account-args", nargs=argparse.REMAINDER,
                        help="Trusted account CLI arguments (must be last)")
    args = parser.parse_args()
    lockfile = None
    try:
        runtime = Path(os.environ.get("TRIPILOT_RUNTIME_FILE", "")).expanduser().resolve()
        if not runtime.is_file() or runtime.is_relative_to(ROOT) or runtime.stat().st_mode & 0o077:
            raise OperationError("TRIPILOT_RUNTIME_FILE must be an external private file (mode 0600)")
        if args.command in ("deploy", "update") and not args.data_protection_confirmed:
            raise OperationError("Deploy/update requires --data-protection-confirmed; confirm empty initialization or a protection point and recovery owner first")
        if args.command in ("deploy", "update"):
            if args.release is None:
                raise OperationError("Deploy/update requires --release release.json")
            try:
                release = json.loads(args.release.read_text())
                if release["dirty"] is not False or not release["migration_heads"]:
                    raise ValueError()
                expected_metadata = (release["platform"], release["revision"], release["source_hash"])
                expected_images = {kind: release["images"][kind]["image_id"] for kind in ("backend", "frontend")}
            except (OSError, ValueError, KeyError, TypeError):
                raise OperationError("Release manifest must describe a clean release with migration heads") from None
            parsed = urlsplit(args.url or "")
            if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
                    or parsed.path or parsed.query or parsed.fragment):
                raise OperationError("--url must be an exact HTTPS origin")
        project = os.environ.get("TRIPILOT_PROJECT", "tripilot-production")
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", project):
            raise OperationError("Invalid TRIPILOT_PROJECT")
        if args.command in ("deploy", "update", "stop", "reload-proxy"):
            lockfile = os.open(runtime.parent / f".{project}.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
            try:
                fcntl.flock(lockfile, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise OperationError("Another operation holds the project lock") from None
        base = ["docker", "compose", "--project-name", project,
                "--env-file", str(runtime), "-f", str(ROOT / "deploy/compose.production.yml")]

        def dc(*parts, timeout=180, interactive=False, output=False, capture=False):
            try:
                result = subprocess.run([*base, *parts], timeout=timeout,
                                        env={**os.environ, "TRIPILOT_RUNTIME_FILE": str(runtime)},
                                        stdout=subprocess.PIPE if capture else None if output or interactive else subprocess.DEVNULL,
                                        text=True,
                                        stderr=None if interactive else subprocess.DEVNULL,
                                        stdin=None if interactive else subprocess.DEVNULL)
            except (OSError, subprocess.TimeoutExpired):
                raise OperationError("Docker operation failed or timed out; inspect sanitized diagnostics locally") from None
            if result.returncode:
                raise OperationError("Docker operation failed; inspect sanitized diagnostics locally")
            return result.stdout

        def config():
            dc("config", "--quiet")
            # Images are public release identifiers; never obtain expanded configuration.
            images = dc("config", "--images", capture=True).splitlines()
            if not images or not all(re.search(r"(?:^|@)sha256:[0-9a-f]{64}$", image) for image in images):
                raise OperationError("All services must use immutable image digests or local sha256 image IDs")

        def verify_release():
            # Compose includes depends_on images when a service is selected.
            data_images = set(dc("config", "--images", "db", "redis", capture=True).splitlines())
            for service, kind in (("api", "backend"), ("worker", "backend"),
                                  ("migrate", "backend"), ("frontend", "frontend")):
                refs = list(set(dc("config", "--images", service, capture=True).splitlines()) - data_images)
                if len(refs) != 1:
                    raise OperationError("Unable to verify service image against release")
                try:
                    checked = subprocess.run(
                        ["docker", "image", "inspect", "--format",
                         '{{.Id}}|{{.Os}}/{{.Architecture}}|{{index .Config.Labels "org.opencontainers.image.revision"}}|{{index .Config.Labels "io.tripilot.source-hash"}}', refs[0]],
                        capture_output=True, text=True, timeout=30)
                except (OSError, subprocess.TimeoutExpired):
                    raise OperationError("Release image inspection failed") from None
                metadata = checked.stdout.strip().split("|")
                if (checked.returncode or len(metadata) != 4 or metadata[0] != expected_images[kind]
                        or tuple(metadata[1:]) != expected_metadata):
                    raise OperationError("Service image does not match release manifest ID, platform or source labels")

        def proxy_control(mode):
            dc("exec", "-T", "proxy", "sh", PROXY_CONTROL, mode)

        def close_proxy():
            try:
                proxy_control("maintenance")
            except OperationError:
                dc("stop", "-t", "10", "proxy")
                raise

        def maintenance():
            # Reload the checkout's templates and certificates on each release.
            dc("up", "-d", "--no-deps", "--force-recreate", "--wait", "--wait-timeout", "120", "proxy")
            close_proxy()

        def https_smoke(path, kind):
            # Python's default TLS context verifies both trust and hostname. Clear
            # environment proxy routing so this checks the configured direct origin.
            dc("exec", "-T", "api", "python", "-c", HTTPS_SMOKE, args.url + path, kind, timeout=30)

        def no_running_migration():
            try:
                checked = subprocess.run(
                    ["docker", "ps", "--filter", f"label=com.docker.compose.project={project}",
                     "--filter", "label=com.docker.compose.service=migrate", "--filter", "status=running",
                     "--format", "{{.ID}}"], capture_output=True, text=True, timeout=20)
            except (OSError, subprocess.TimeoutExpired):
                raise OperationError("Cannot verify unfinished migration state; operator inspect before retry") from None
            if checked.returncode:
                raise OperationError("Cannot verify unfinished migration state; operator inspect before retry")
            if checked.stdout.strip():
                raise OperationError("Unfinished migration container; operator inspect/stop before retry")

        def verify_apps_stopped():
            # This deployment owns every API/Worker using this production DB.
            # A successful stop request alone is not evidence of process exit.
            for service in ("api", "worker"):
                try:
                    checked = subprocess.run(
                        ["docker", "ps", "--filter", f"label=com.docker.compose.project={project}",
                         "--filter", f"label=com.docker.compose.service={service}",
                         "--filter", "status=running", "--format", "{{.ID}}"],
                        capture_output=True, text=True, timeout=20)
                except (OSError, subprocess.TimeoutExpired):
                    raise OperationError("Cannot confirm application processes stopped; keep maintenance") from None
                if checked.returncode or checked.stdout.strip():
                    raise OperationError("Cannot confirm application processes stopped; keep maintenance")

        def migrate(module="src.infrastructure.cli.migrate", *arguments):
            no_running_migration()
            name = f"{project}-migrate-{uuid.uuid4().hex}"
            try:
                dc("run", "--rm", "--no-deps", "--name", name, "migrate", "python", "-m",
                   module, *arguments, timeout=MIGRATION_TIMEOUT)
            except (OperationError, KeyboardInterrupt):
                # Compose CLI termination does not imply the one-off stopped. Only
                # touch the uniquely named container owned by this invocation.
                cleanup_failed = False
                for command in (("stop", "--time", "10", name), ("rm", name)):
                    try:
                        result = subprocess.run(["docker", *command], timeout=20,
                                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                                stdin=subprocess.DEVNULL)
                        cleanup_failed = cleanup_failed or result.returncode != 0
                    except (OSError, subprocess.TimeoutExpired):
                        cleanup_failed = True
                if cleanup_failed:
                    try:
                        no_running_migration()
                    except OperationError:
                        raise OperationError("Migration cleanup incomplete; unfinished migration or Docker state unavailable; operator inspect/stop before retry") from None
                raise

        if args.command == "status":
            dc("ps", "--format", "table {{.Service}}\t{{.State}}\t{{.Health}}", output=True)
        elif args.command == "config":
            config()
        elif args.command == "reload-proxy":
            proxy_control("reload")
        elif args.command == "account":
            if not args.account_args:
                raise OperationError("--account-args must specify create, list, disable or enable")
            config()
            dc("run", "--rm", "--no-deps", "-i" if "--password-stdin" in args.account_args else "-it",
               "api", "python", "-m", "src.infrastructure.cli.accounts", *args.account_args,
               interactive=True)
        elif args.command == "stop":
            no_running_migration()
            maintenance()
            dc("stop", "-t", "310", "worker", "api", "frontend", timeout=340)
            dc("stop", "db", "redis", "proxy")
        else:
            no_running_migration()
            config()
            verify_release()
            # Check only the public origin inside the release image. No environment
            # expansion or secret reads occur in this operator process.
            dc("run", "--rm", "--no-deps", "migrate", "python", "-c",
               "import os,sys; from urllib.parse import urlsplit; "
               "u=urlsplit(os.environ['FRONTEND_URL']); "
               "s=urlsplit('https://'+os.environ['SITE_ADDRESS']); t=urlsplit(sys.argv[1]); "
               "port=int(os.environ.get('HTTPS_PORT') or '443'); "
               "sys.exit(0 if u.scheme+'://'+u.netloc==sys.argv[1] "
               "and s.hostname==t.hostname and (t.port or 443)==port else 1)", args.url)
            dc("run", "--rm", "--no-deps", "migrate", "python", "-c",
               "import sys; from src.infrastructure.cli.verify_migrations import get_expected_heads; "
               "sys.exit(0 if get_expected_heads()==set(sys.argv[1:]) else 1)",
               *release["migration_heads"])
            maintenance()
            try:
                proxy_control("require-tls")
            except OperationError:
                raise OperationError("Nginx HTTPS maintenance listener unavailable; verify certificate provisioning") from None
            # Deploy also safely supports a retained or partially started stack.
            dc("stop", "-t", "310", "worker", "api", "frontend", timeout=340)
            dc("up", "-d", "--wait", "--wait-timeout", "120", "db", "redis")
            verify_apps_stopped()
            migrate()
            dc("run", "--rm", "--no-deps", "migrate", "python", "-m",
               "src.infrastructure.cli.verify_migrations")
            migrate("src.infrastructure.jobs.reconcile", "--all", "--confirmed-stopped")
            dc("up", "-d", "--wait", "--wait-timeout", "120", "api", "worker", "frontend")
            https_smoke("/__deployment_tls", "maintenance")
            try:
                proxy_control("active")
                https_smoke("/", "page")
                https_smoke("/api/v1/health", "health")
            except (OperationError, KeyboardInterrupt):
                close_proxy()
                raise
        print(f"{args.command}: complete")
        return 0
    except KeyboardInterrupt:
        print("Deployment operation interrupted", file=sys.stderr)
        return 130
    except (OperationError, ValueError):
        # Do not echo subprocess errors, argv, environment or provider URLs.
        print(str(sys.exc_info()[1]) if isinstance(sys.exc_info()[1], OperationError)
              else "Invalid deployment arguments", file=sys.stderr)
        return 1
    finally:
        if lockfile is not None:
            os.close(lockfile)


if __name__ == "__main__":
    raise SystemExit(main())
