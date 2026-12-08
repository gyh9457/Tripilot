#!/usr/bin/env python3
"""Fail-closed server release controller for the Tripilot Orca release bot.

Wraps scripts/deploy.py and scripts/operations.py with:
- State tracking (/srv/tripilot/state/current.json)
- Migration-head gating (refuses auto-deploy without --allow-migrations)
- Pre-update PostgreSQL backup + pin
- Atomic 0600 runtime.env image updates (never prints secrets)
- Safe rollback ONLY when migration heads did not change
"""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit
import uuid

SHA_RE = re.compile(r"^[0-9a-f]{40}$")
IMAGE_ID_RE = re.compile(r"^sha256:[0-9a-f]{64}$")

DEFAULT_REPOSITORY = Path.home() / "repos" / "Tripilot"
DEFAULT_RELEASE_ROOT = Path("/srv/tripilot/releases")
DEFAULT_STATE_DIR = Path("/srv/tripilot/state")
DEFAULT_BACKUP_ROOT = Path("/srv/tripilot/backups/postgresql")
DEFAULT_RUNTIME_FILE = Path("/home/deploy/.config/tripilot/runtime.env")
DEFAULT_PROJECT = "tripilot-production"


class ReleaseError(Exception):
    def __init__(self, message: str, *, status: str = "failed", exit_code: int = 1, details: dict | None = None):
        super().__init__(message)
        self.status = status
        self.exit_code = exit_code
        self.details = details or {}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def validate_sha(sha: str) -> str:
    if not SHA_RE.fullmatch(sha or ""):
        raise ReleaseError("Revision must be a full 40-character lowercase Git SHA")
    return sha


def no_symlinks(path: Path) -> Path:
    if ".." in path.parts:
        raise ReleaseError("Parent path traversal is not allowed")
    resolved = Path(os.path.abspath(path))
    if any(part.is_symlink() for part in (resolved, *resolved.parents)):
        raise ReleaseError(f"Symlink paths are not allowed: {path}")
    return resolved


def validate_runtime_file(runtime: Path, repository: Path) -> Path:
    checked = no_symlinks(runtime.expanduser())
    try:
        st = checked.stat()
    except OSError:
        raise ReleaseError("TRIPILOT_RUNTIME_FILE does not exist or is unreadable") from None
    if not stat.S_ISREG(st.st_mode) or stat.S_IMODE(st.st_mode) != 0o600:
        raise ReleaseError("TRIPILOT_RUNTIME_FILE must be a regular file with mode 0600")
    if checked.resolve().is_relative_to(repository.resolve()):
        raise ReleaseError("TRIPILOT_RUNTIME_FILE must be outside the repository checkout")
    return checked


def read_public_url_from_runtime(runtime: Path) -> str:
    """Extract only FRONTEND_URL from runtime.env without exposing any other keys."""
    for raw_line in runtime.read_text().splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("FRONTEND_URL="):
            value = line.split("=", 1)[1].strip().strip("'\"")
            parsed = urlsplit(value)
            if (
                parsed.scheme == "https"
                and parsed.hostname
                and not parsed.username
                and not parsed.password
                and not parsed.path
                and not parsed.query
                and not parsed.fragment
            ):
                return value
            raise ReleaseError("FRONTEND_URL in runtime.env is not a valid HTTPS origin")
    raise ReleaseError("Could not determine public URL; set --url, TRIPILOT_PUBLIC_URL, or FRONTEND_URL")


def validate_public_url(url: str) -> str:
    parsed = urlsplit(url or "")
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.path
        or parsed.query
        or parsed.fragment
    ):
        raise ReleaseError("--url must be an exact HTTPS origin with no path or credentials")
    return url


def load_release_manifest(release_root: Path, sha: str) -> dict:
    validate_sha(sha)
    release_dir = no_symlinks(release_root / sha)
    manifest_path = release_dir / "release.json"
    try:
        data = json.loads(manifest_path.read_text())
        if (
            data["revision"] != sha
            or data["platform"] != "linux/amd64"
            or data["dirty"] is not False
            or not isinstance(data["migration_heads"], list)
            or not data["migration_heads"]
        ):
            raise ValueError()
        backend_image = data["images"]["backend"]["image_id"]
        frontend_image = data["images"]["frontend"]["image_id"]
        if not IMAGE_ID_RE.fullmatch(backend_image) or not IMAGE_ID_RE.fullmatch(frontend_image):
            raise ValueError()
    except (OSError, ValueError, KeyError, TypeError):
        raise ReleaseError(f"Release manifest for {sha} is missing or invalid") from None

    return {
        "revision": sha,
        "release_path": str(manifest_path),
        "source_hash": data["source_hash"],
        "migration_heads": sorted(data["migration_heads"]),
        "backend_image": backend_image,
        "frontend_image": frontend_image,
    }


def write_private_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    tmp = path.with_name(f".{path.name}-{uuid.uuid4().hex}")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "w") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def update_runtime_images(runtime: Path, backend_image: str, frontend_image: str) -> None:
    """Atomically replace BACKEND_IMAGE and FRONTEND_IMAGE while preserving 0600 permissions."""
    if not IMAGE_ID_RE.fullmatch(backend_image) or not IMAGE_ID_RE.fullmatch(frontend_image):
        raise ReleaseError("Refusing to write invalid image ID into runtime.env")

    original = runtime.read_text()
    lines = original.splitlines(keepends=True)
    found = {"BACKEND_IMAGE": False, "FRONTEND_IMAGE": False}
    updated: list[str] = []
    for line in lines:
        if line.startswith("BACKEND_IMAGE="):
            updated.append(f"BACKEND_IMAGE={backend_image}\n")
            found["BACKEND_IMAGE"] = True
        elif line.startswith("FRONTEND_IMAGE="):
            updated.append(f"FRONTEND_IMAGE={frontend_image}\n")
            found["FRONTEND_IMAGE"] = True
        else:
            updated.append(line)

    if not found["BACKEND_IMAGE"]:
        updated.append(f"BACKEND_IMAGE={backend_image}\n")
    if not found["FRONTEND_IMAGE"]:
        updated.append(f"FRONTEND_IMAGE={frontend_image}\n")

    tmp = runtime.with_name(f".{runtime.name}-{uuid.uuid4().hex}")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "w") as handle:
            handle.writelines(updated)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, runtime)
    finally:
        tmp.unlink(missing_ok=True)


class ReleaseController:
    def __init__(
        self,
        *,
        repository: Path,
        release_root: Path,
        state_dir: Path,
        backup_root: Path,
        runtime_file: Path,
        project: str,
        public_url: str | None = None,
    ):
        self.repository = no_symlinks(repository.expanduser())
        self.release_root = no_symlinks(release_root.expanduser())
        self.state_dir = no_symlinks(state_dir.expanduser())
        self.backup_root = no_symlinks(backup_root.expanduser())
        self.runtime_file = validate_runtime_file(runtime_file, self.repository)
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", project):
            raise ReleaseError("Invalid TRIPILOT_PROJECT")
        self.project = project
        self.public_url = (
            validate_public_url(public_url)
            if public_url
            else read_public_url_from_runtime(self.runtime_file)
        )
        self.state_path = self.state_dir / "current.json"

    @contextmanager
    def lock(self):
        self.state_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(self.state_dir, 0o700)
        lock_path = self.state_dir / ".release-bot.lock"
        fd = os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            raise ReleaseError("Another release bot operation is already running") from None
        try:
            yield
        finally:
            os.close(fd)

    def load_state(self) -> dict | None:
        if not self.state_path.exists():
            return None
        try:
            data = json.loads(self.state_path.read_text())
            if not isinstance(data, dict) or "active" not in data:
                raise ValueError()
            return data
        except (OSError, ValueError):
            raise ReleaseError("State file current.json is unreadable or corrupted") from None

    def save_state(self, state: dict) -> None:
        write_private_json(self.state_path, state)

    @contextmanager
    def worktree(self, sha: str):
        validate_sha(sha)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self.state_dir, prefix=".worktree-") as tmp_dir:
            checkout = Path(tmp_dir) / "source"
            try:
                subprocess.run(
                    ["git", "-C", str(self.repository), "worktree", "add", "--detach", str(checkout), sha],
                    check=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    stdin=subprocess.DEVNULL,
                )
            except (OSError, subprocess.CalledProcessError):
                raise ReleaseError(f"Failed to create git worktree for revision {sha}") from None
            try:
                yield checkout
            finally:
                subprocess.run(
                    ["git", "-C", str(self.repository), "worktree", "remove", "--force", str(checkout)],
                    check=False,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    stdin=subprocess.DEVNULL,
                )

    def _run_operations(self, worktree: Path, release_path: str, *op_args: str, timeout: int = 360) -> dict:
        cmd = [
            sys.executable,
            str(worktree / "scripts/operations.py"),
            *op_args,
            "--project",
            self.project,
            "--runtime",
            str(self.runtime_file),
            "--release",
            release_path,
        ]
        try:
            result = subprocess.run(
                cmd,
                cwd=worktree,
                timeout=timeout,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL,
                text=True,
            )
        except (OSError, subprocess.TimeoutExpired):
            raise ReleaseError(f"operations.py {op_args[0]} timed out or failed to start") from None

        parsed: dict | None = None
        if result.stdout.strip():
            try:
                parsed = json.loads(result.stdout)
            except ValueError:
                parsed = None

        if result.returncode != 0:
            if parsed is not None and op_args[0] == "diagnose":
                return parsed
            reason = result.stderr.strip().splitlines()[-1] if result.stderr.strip() else "operation failed"
            raise ReleaseError(f"operations.py {op_args[0]} failed: {reason}")
        if parsed is None:
            raise ReleaseError(f"operations.py {op_args[0]} returned unexpected non-JSON output")
        return parsed

    def _run_deploy_update(self, worktree: Path, release_path: str) -> None:
        cmd = [
            sys.executable,
            str(worktree / "scripts/deploy.py"),
            "update",
            "--release",
            release_path,
            "--url",
            self.public_url,
            "--data-protection-confirmed",
        ]
        env = {
            **os.environ,
            "TRIPILOT_RUNTIME_FILE": str(self.runtime_file),
            "TRIPILOT_PROJECT": self.project,
        }
        try:
            result = subprocess.run(
                cmd,
                cwd=worktree,
                env=env,
                timeout=900,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL,
                text=True,
            )
        except (OSError, subprocess.TimeoutExpired):
            raise ReleaseError("deploy.py update timed out or failed to start") from None
        if result.returncode != 0:
            reason = result.stderr.strip().splitlines()[-1] if result.stderr.strip() else "deploy update failed"
            raise ReleaseError(f"deploy.py update failed: {reason}")

    def init_state(self, sha: str) -> dict:
        with self.lock():
            manifest = load_release_manifest(self.release_root, sha)
            state = {
                "active": {**manifest, "updated_at": utc_now()},
                "previous": None,
                "in_progress": None,
            }
            self.save_state(state)
            return {"status": "initialized", "active": state["active"]}

    def inspect(self, sha: str) -> dict:
        candidate = load_release_manifest(self.release_root, sha)
        state = self.load_state()
        active = state["active"] if state else None
        in_progress = state.get("in_progress") if state else None

        if active:
            migrations_changed = sorted(candidate["migration_heads"]) != sorted(active["migration_heads"])
            already_active = candidate["revision"] == active["revision"]
            ops_ref = active
        else:
            migrations_changed = True
            already_active = False
            ops_ref = candidate

        disk: dict | None = None
        if self.backup_root.exists():
            with self.worktree(ops_ref["revision"]) as wt:
                disk_report = self._run_operations(
                    wt, ops_ref["release_path"], "disk", "--root", str(self.backup_root), timeout=60
                )
                disk = {
                    "level": disk_report.get("level"),
                    "available_bytes": disk_report.get("available_bytes"),
                    "used_percent": disk_report.get("used_percent"),
                    "inode_used_percent": disk_report.get("inode_used_percent"),
                }

        return {
            "status": "ok",
            "state_initialized": active is not None,
            "already_active": already_active,
            "in_progress": in_progress,
            "active": active,
            "candidate": candidate,
            "migrations_changed": migrations_changed,
            "auto_deploy_allowed": (active is not None) and (not migrations_changed) and (not already_active),
            "auto_rollback_allowed": (active is not None) and (not migrations_changed),
            "disk": disk,
            "public_url": self.public_url,
        }

    def diagnose(self) -> dict:
        state = self.load_state()
        if not state or not state.get("active"):
            raise ReleaseError("State not initialized; run 'init --sha <current_sha>' first")
        active = state["active"]
        with self.worktree(active["revision"]) as wt:
            report = self._run_operations(wt, active["release_path"], "diagnose", timeout=60)
        return {
            "status": report.get("status", "failed"),
            "revision": active["revision"],
            "diagnose": report,
        }

    def deploy(self, sha: str, *, allow_migrations: bool = False) -> dict:
        with self.lock():
            state = self.load_state()
            if not state or not state.get("active"):
                raise ReleaseError("State not initialized; run 'init --sha <current_sha>' first")
            if state.get("in_progress") is not None:
                raise ReleaseError(
                    "A previous deployment did not complete cleanly; inspect or run rollback before retrying",
                    details={"in_progress": state["in_progress"]},
                )

            active = state["active"]
            candidate = load_release_manifest(self.release_root, sha)
            if candidate["revision"] == active["revision"]:
                return {
                    "status": "noop",
                    "reason": "already_active",
                    "revision": sha,
                }

            migrations_changed = sorted(candidate["migration_heads"]) != sorted(active["migration_heads"])
            if migrations_changed and not allow_migrations:
                raise ReleaseError(
                    "Database migration heads changed; human approval required (--allow-migrations)",
                    status="approval_required",
                    exit_code=2,
                    details={
                        "active_revision": active["revision"],
                        "candidate_revision": candidate["revision"],
                        "active_heads": active["migration_heads"],
                        "candidate_heads": candidate["migration_heads"],
                        "auto_rollback_allowed": False,
                    },
                )

            # Step 1: Check disk space & create pre-update PostgreSQL backup using the active release.
            self.backup_root.mkdir(parents=True, exist_ok=True)
            with self.worktree(active["revision"]) as active_wt:
                disk = self._run_operations(
                    active_wt, active["release_path"], "disk", "--root", str(self.backup_root), timeout=60
                )
                if disk.get("level") == "stop":
                    raise ReleaseError(
                        "Disk usage at stop threshold; aborting deploy before making changes",
                        details={"disk": {"level": disk.get("level"), "used_percent": disk.get("used_percent")}},
                    )
                backup = self._run_operations(
                    active_wt, active["release_path"], "backup", "--root", str(self.backup_root), timeout=360
                )
                backup_path = backup["backup"]
                self._run_operations(
                    active_wt,
                    active["release_path"],
                    "pin",
                    "--backup",
                    backup_path,
                    "--reason",
                    f"release-{sha[:12]}",
                    timeout=60,
                )

            # Step 2: Persist in_progress before mutating runtime.env so rollback always knows the target.
            state["in_progress"] = {
                "revision": candidate["revision"],
                "release_path": candidate["release_path"],
                "migration_heads": candidate["migration_heads"],
                "migrations_changed": migrations_changed,
                "backup": backup_path,
                "started_at": utc_now(),
            }
            self.save_state(state)

            # Step 3: Atomically switch image IDs and run deploy.py update + diagnose in candidate worktree.
            update_runtime_images(self.runtime_file, candidate["backend_image"], candidate["frontend_image"])
            try:
                with self.worktree(candidate["revision"]) as candidate_wt:
                    self._run_deploy_update(candidate_wt, candidate["release_path"])
                    diag = self._run_operations(candidate_wt, candidate["release_path"], "diagnose", timeout=60)
            except ReleaseError as err:
                raise ReleaseError(
                    str(err),
                    status="failed",
                    exit_code=1,
                    details={
                        "phase": "deploy",
                        "candidate_revision": candidate["revision"],
                        "previous_revision": active["revision"],
                        "backup": backup_path,
                        "migrations_changed": migrations_changed,
                        "auto_rollback_allowed": not migrations_changed,
                    },
                ) from None

            if diag.get("status") != "ok":
                raise ReleaseError(
                    "Post-deploy diagnose check failed",
                    status="failed",
                    exit_code=1,
                    details={
                        "phase": "diagnose",
                        "candidate_revision": candidate["revision"],
                        "previous_revision": active["revision"],
                        "backup": backup_path,
                        "migrations_changed": migrations_changed,
                        "auto_rollback_allowed": not migrations_changed,
                        "diagnose": diag,
                    },
                )

            # Step 4: Mark candidate active and retain previous for post-deploy verification rollback.
            new_active = {
                **candidate,
                "updated_at": utc_now(),
                "backup": backup_path,
                "migrations_changed_from_previous": migrations_changed,
            }
            self.save_state(
                {
                    "active": new_active,
                    "previous": active,
                    "in_progress": None,
                }
            )
            return {
                "status": "ok",
                "revision": candidate["revision"],
                "previous_revision": active["revision"],
                "backup": backup_path,
                "migrations_changed": migrations_changed,
                "auto_rollback_allowed": not migrations_changed,
                "diagnose": diag,
            }

    def rollback(self) -> dict:
        with self.lock():
            state = self.load_state()
            if not state or not state.get("active"):
                raise ReleaseError("State not initialized; cannot determine rollback target")

            in_progress = state.get("in_progress")
            if in_progress is not None:
                target = state["active"]
                failed_revision = in_progress["revision"]
                migrations_changed = bool(in_progress.get("migrations_changed"))
                backup_path = in_progress.get("backup")
            else:
                target = state.get("previous")
                if not target:
                    raise ReleaseError("No previous release recorded; cannot roll back")
                failed_revision = state["active"]["revision"]
                migrations_changed = (
                    sorted(state["active"]["migration_heads"]) != sorted(target["migration_heads"])
                    or bool(state["active"].get("migrations_changed_from_previous"))
                )
                backup_path = state["active"].get("backup")

            if migrations_changed:
                raise ReleaseError(
                    "Refusing automatic rollback because migration heads changed; "
                    "keep maintenance mode and recover manually using the pinned backup",
                    status="rollback_refused",
                    exit_code=3,
                    details={
                        "failed_revision": failed_revision,
                        "target_revision": target["revision"],
                        "backup": backup_path,
                    },
                )

            # Re-verify target release manifest still exists and is clean.
            verified_target = load_release_manifest(self.release_root, target["revision"])
            update_runtime_images(
                self.runtime_file, verified_target["backend_image"], verified_target["frontend_image"]
            )
            with self.worktree(verified_target["revision"]) as target_wt:
                self._run_deploy_update(target_wt, verified_target["release_path"])
                diag = self._run_operations(target_wt, verified_target["release_path"], "diagnose", timeout=60)

            if diag.get("status") != "ok":
                raise ReleaseError(
                    "Rollback completed deploy.py update but diagnose check failed; inspect manually",
                    status="rollback_failed",
                    exit_code=1,
                    details={
                        "failed_revision": failed_revision,
                        "target_revision": verified_target["revision"],
                        "backup": backup_path,
                        "diagnose": diag,
                    },
                )

            self.save_state(
                {
                    "active": {**verified_target, "updated_at": utc_now()},
                    "previous": None,
                    "in_progress": None,
                }
            )
            return {
                "status": "rolled_back",
                "revision": verified_target["revision"],
                "rolled_back_from": failed_revision,
                "backup": backup_path,
                "diagnose": diag,
            }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repository",
        type=Path,
        default=Path(os.environ.get("TRIPILOT_REPOSITORY", str(DEFAULT_REPOSITORY))),
    )
    parser.add_argument(
        "--release-root",
        type=Path,
        default=Path(os.environ.get("TRIPILOT_RELEASE_ROOT", str(DEFAULT_RELEASE_ROOT))),
    )
    parser.add_argument(
        "--state-dir",
        type=Path,
        default=Path(os.environ.get("TRIPILOT_STATE_DIR", str(DEFAULT_STATE_DIR))),
    )
    parser.add_argument(
        "--backup-root",
        type=Path,
        default=Path(os.environ.get("TRIPILOT_BACKUP_ROOT", str(DEFAULT_BACKUP_ROOT))),
    )
    parser.add_argument(
        "--runtime",
        type=Path,
        default=Path(os.environ.get("TRIPILOT_RUNTIME_FILE", str(DEFAULT_RUNTIME_FILE))),
    )
    parser.add_argument(
        "--project",
        default=os.environ.get("TRIPILOT_PROJECT", DEFAULT_PROJECT),
    )
    parser.add_argument(
        "--url",
        default=os.environ.get("TRIPILOT_PUBLIC_URL") or None,
    )

    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Initialize state with the currently live release SHA")
    p_init.add_argument("--sha", required=True)

    p_inspect = sub.add_parser("inspect", help="Inspect a candidate release against current state")
    p_inspect.add_argument("sha")

    p_deploy = sub.add_parser("deploy", help="Backup, deploy, and diagnose a candidate release")
    p_deploy.add_argument("sha")
    p_deploy.add_argument(
        "--allow-migrations",
        action="store_true",
        help="Explicitly allow deploying a release with changed migration heads",
    )

    sub.add_parser("rollback", help="Roll back to the previous release when migration heads are unchanged")
    sub.add_parser("diagnose", help="Run sanitized operations.py diagnose for the active release")
    return parser


def main(argv: list[str] | None = None) -> int:
    os.umask(0o077)
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        ctl = ReleaseController(
            repository=args.repository,
            release_root=args.release_root,
            state_dir=args.state_dir,
            backup_root=args.backup_root,
            runtime_file=args.runtime,
            project=args.project,
            public_url=args.url,
        )
        if args.command == "init":
            result = ctl.init_state(args.sha)
        elif args.command == "inspect":
            result = ctl.inspect(args.sha)
        elif args.command == "deploy":
            result = ctl.deploy(args.sha, allow_migrations=args.allow_migrations)
        elif args.command == "rollback":
            result = ctl.rollback()
        elif args.command == "diagnose":
            result = ctl.diagnose()
        else:
            raise ReleaseError("Unsupported command")
        print(json.dumps(result, sort_keys=True))
        return 1 if result.get("status") == "failed" else 0
    except ReleaseError as err:
        payload = {"status": err.status, "error": str(err), **err.details}
        print(json.dumps(payload, sort_keys=True))
        return err.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
