import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "release-bot-ctl.py"
spec = importlib.util.spec_from_file_location("release_bot_ctl", SCRIPT)
ctl_mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ctl_mod)

backup_spec = importlib.util.spec_from_file_location("backup_daily", SCRIPT.with_name("backup-daily.py"))
backup_mod = importlib.util.module_from_spec(backup_spec)
backup_spec.loader.exec_module(backup_mod)


class ReleaseBotCtlTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.repo = self.root / "repo"
        self.releases = self.root / "releases"
        self.state_dir = self.root / "state"
        self.backup_root = self.root / "backups"
        self.private_dir = self.root / "private"
        self.releases.mkdir()
        self.backup_root.mkdir()
        self.private_dir.mkdir(mode=0o700)

        self.runtime = self.private_dir / "runtime.env"
        self.backend_v1 = "sha256:" + "1" * 64
        self.frontend_v1 = "sha256:" + "2" * 64
        self.backend_v2 = "sha256:" + "3" * 64
        self.frontend_v2 = "sha256:" + "4" * 64
        self.secret_value = "SUPER_SECRET_JWT_DO_NOT_LEAK"
        self.runtime.write_text(
            f"FRONTEND_URL=https://trip.example.com\n"
            f"JWT_SECRET={self.secret_value}\n"
            f"BACKEND_IMAGE={self.backend_v1}\n"
            f"FRONTEND_IMAGE={self.frontend_v1}\n"
        )
        os.chmod(self.runtime, 0o600)

        # Create a real local git repository with stub scripts/deploy.py and scripts/operations.py
        self.git(self.root, "init", "-b", "main", str(self.repo))
        self.git(self.repo, "config", "user.email", "release-test@example.com")
        self.git(self.repo, "config", "user.name", "Release Test")
        self.events_log = self.root / "events.log"
        self.behavior_file = self.root / "behavior.json"
        self.behavior_file.write_text(json.dumps({}))
        self._write_stub_scripts()
        self.git(self.repo, "add", ".")
        self.git(self.repo, "commit", "-m", "v1")
        self.sha_v1 = self.git(self.repo, "rev-parse", "HEAD")

        self.git(self.repo, "commit", "--allow-empty", "-m", "v2")
        self.sha_v2 = self.git(self.repo, "rev-parse", "HEAD")

        self._write_release(self.sha_v1, self.backend_v1, self.frontend_v1, ["head_a"])
        self._write_release(self.sha_v2, self.backend_v2, self.frontend_v2, ["head_a"])

    def git(self, cwd: Path, *args: str) -> str:
        res = subprocess.run(["git", "-C", str(cwd), *args], check=True, text=True, capture_output=True)
        return res.stdout.strip()

    def _write_stub_scripts(self):
        scripts_dir = self.repo / "scripts"
        scripts_dir.mkdir(exist_ok=True)
        (scripts_dir / "deploy.py").write_text(
            f"""import json, os, sys
from pathlib import Path
events = Path({str(self.events_log)!r})
behavior = json.loads(Path({str(self.behavior_file)!r}).read_text())
runtime = Path(os.environ['TRIPILOT_RUNTIME_FILE']).read_text()
backend = [l.split('=',1)[1] for l in runtime.splitlines() if l.startswith('BACKEND_IMAGE=')][0]
with events.open('a') as f:
    f.write(f"deploy:{{sys.argv[1]}}:{{backend}}\\n")
if behavior.get('fail_deploy_for') == backend:
    print("simulated deploy failure", file=sys.stderr)
    raise SystemExit(1)
print("update: complete")
"""
        )
        (scripts_dir / "operations.py").write_text(
            f"""import json, sys
from pathlib import Path
events = Path({str(self.events_log)!r})
behavior = json.loads(Path({str(self.behavior_file)!r}).read_text())
cmd = sys.argv[1]
release_path = sys.argv[sys.argv.index('--release') + 1]
rev = json.loads(Path(release_path).read_text())['revision']
with events.open('a') as f:
    f.write(f"ops:{{cmd}}:{{rev}}\\n")
if cmd == 'disk':
    level = behavior.get('disk_level', 'ok')
    print(json.dumps({{'level': level, 'available_bytes': 10_000_000_000, 'used_percent': 40.0, 'inode_used_percent': 10.0}}))
elif cmd == 'backup':
    bpath = str(Path({str(self.backup_root)!r}) / f'backup-{{rev[:8]}}')
    Path(bpath).mkdir(parents=True, exist_ok=True)
    print(json.dumps({{'state': 'created', 'backup': bpath, 'backup_id': Path(bpath).name}}))
elif cmd == 'pin':
    print(json.dumps({{'pinned': True}}))
elif cmd == 'diagnose':
    if behavior.get('fail_diagnose_for') == rev:
        print(json.dumps({{'status': 'failed', 'checks': [{{'component': 'worker', 'status': 'failed'}}]}}))
        raise SystemExit(1)
    print(json.dumps({{'status': 'ok', 'checks': [{{'component': 'postgres', 'status': 'ok'}}]}}))
else:
    raise SystemExit(1)
"""
        )

    def _write_release(self, sha: str, backend_id: str, frontend_id: str, heads: list[str]):
        rel_dir = self.releases / sha
        rel_dir.mkdir(exist_ok=True)
        (rel_dir / "release.json").write_text(
            json.dumps(
                {
                    "revision": sha,
                    "platform": "linux/amd64",
                    "dirty": False,
                    "source_hash": "a" * 64,
                    "migration_heads": heads,
                    "images": {
                        "backend": {"image_id": backend_id},
                        "frontend": {"image_id": frontend_id},
                    },
                }
            )
        )

    def run_cli(self, *args: str) -> tuple[int, dict, str]:
        buf = io.StringIO()
        argv = [
            "--repository",
            str(self.repo),
            "--release-root",
            str(self.releases),
            "--state-dir",
            str(self.state_dir),
            "--backup-root",
            str(self.backup_root),
            "--runtime",
            str(self.runtime),
            "--project",
            "tripilot-test",
            *args,
        ]
        with redirect_stdout(buf):
            code = ctl_mod.main(argv)
        raw = buf.getvalue()
        self.assertNotIn(self.secret_value, raw)
        return code, json.loads(raw), raw

    def test_init_inspect_and_deploy_happy_path(self):
        code, init_out, _ = self.run_cli("init", "--sha", self.sha_v1)
        self.assertEqual(code, 0)
        self.assertEqual(init_out["status"], "initialized")

        code, inspect_out, _ = self.run_cli("inspect", self.sha_v2)
        self.assertEqual(code, 0)
        self.assertFalse(inspect_out["migrations_changed"])
        self.assertTrue(inspect_out["auto_deploy_allowed"])
        self.assertTrue(inspect_out["auto_rollback_allowed"])
        self.assertEqual(inspect_out["disk"]["level"], "ok")

        code, deploy_out, _ = self.run_cli("deploy", self.sha_v2)
        self.assertEqual(code, 0)
        self.assertEqual(deploy_out["status"], "ok")
        self.assertEqual(deploy_out["revision"], self.sha_v2)
        self.assertEqual(deploy_out["previous_revision"], self.sha_v1)

        # Verify runtime.env updated atomically with 0600 permissions and untouched secret
        self.assertEqual(stat.S_IMODE(self.runtime.stat().st_mode), 0o600)
        runtime_text = self.runtime.read_text()
        self.assertIn(f"JWT_SECRET={self.secret_value}", runtime_text)
        self.assertIn(f"BACKEND_IMAGE={self.backend_v2}", runtime_text)
        self.assertIn(f"FRONTEND_IMAGE={self.frontend_v2}", runtime_text)

        # Verify all temporary worktrees were cleaned up
        self.assertEqual(self.git(self.repo, "worktree", "list").count("\n"), 0)

    def test_daily_backup_uses_active_revision_after_deploy_worktree_is_removed(self):
        self.run_cli("init", "--sha", self.sha_v1)
        self.assertEqual(self.run_cli("deploy", self.sha_v2)[0], 0)
        deleted_config = self.state_dir / ".worktree-removed/source/deploy/compose.production.yml"
        self.assertFalse(deleted_config.exists())
        controller = {
            **vars(ctl_mod),
            "DEFAULT_REPOSITORY": self.repo,
            "DEFAULT_RELEASE_ROOT": self.releases,
            "DEFAULT_STATE_DIR": self.state_dir,
            "DEFAULT_BACKUP_ROOT": self.backup_root,
            "DEFAULT_RUNTIME_FILE": self.runtime,
            "DEFAULT_PROJECT": "tripilot-test",
        }
        images = {"api": self.backend_v2, "worker": self.backend_v2, "frontend": self.frontend_v2}

        def inspect(args, timeout=15):
            service = args[-1].removeprefix("tripilot-test-").removesuffix("-1")
            fields = ["true", images[service], "tripilot-test", service]
            if "project.config_files" in args[-2]:
                fields.append(str(deleted_config))
            return "|".join(fields)

        self.events_log.unlink()
        with patch("runpy.run_path", return_value=controller), patch.object(
            backup_mod, "command", side_effect=inspect
        ):
            self.assertEqual(
                backup_mod.backup(),
                f"created revision={self.sha_v2} backup_id=backup-{self.sha_v2[:8]}",
            )
            self.assertEqual(self.events_log.read_text().splitlines(), [f"ops:backup:{self.sha_v2}"])
            self.assertEqual(self.git(self.repo, "worktree", "list").count("\n"), 0)

            self.events_log.unlink()
            images["frontend"] = self.frontend_v1
            self.assertRaisesRegex(RuntimeError, "images do not match", backup_mod.backup)
            self.assertFalse(self.events_log.exists())

    def test_deploy_requires_approval_when_migrations_change(self):
        self._write_release(self.sha_v2, self.backend_v2, self.frontend_v2, ["head_b"])
        self.run_cli("init", "--sha", self.sha_v1)

        code, out, _ = self.run_cli("deploy", self.sha_v2)
        self.assertEqual(code, 2)
        self.assertEqual(out["status"], "approval_required")
        self.assertFalse(out["auto_rollback_allowed"])
        # runtime.env untouched
        self.assertIn(f"BACKEND_IMAGE={self.backend_v1}", self.runtime.read_text())
        self.assertFalse(self.events_log.exists())

    def test_deploy_aborts_when_disk_at_stop_level(self):
        self.behavior_file.write_text(json.dumps({"disk_level": "stop"}))
        self.run_cli("init", "--sha", self.sha_v1)

        code, out, _ = self.run_cli("deploy", self.sha_v2)
        self.assertEqual(code, 1)
        self.assertEqual(out["status"], "failed")
        self.assertIn(f"BACKEND_IMAGE={self.backend_v1}", self.runtime.read_text())

    def test_deploy_failure_allows_rollback_when_migrations_unchanged(self):
        self.behavior_file.write_text(json.dumps({"fail_deploy_for": self.backend_v2}))
        self.run_cli("init", "--sha", self.sha_v1)

        code, out, _ = self.run_cli("deploy", self.sha_v2)
        self.assertEqual(code, 1)
        self.assertEqual(out["phase"], "deploy")
        self.assertTrue(out["auto_rollback_allowed"])

        # Rollback restores v1 cleanly
        code, rb_out, _ = self.run_cli("rollback")
        self.assertEqual(code, 0)
        self.assertEqual(rb_out["status"], "rolled_back")
        self.assertEqual(rb_out["revision"], self.sha_v1)
        self.assertEqual(rb_out["rolled_back_from"], self.sha_v2)
        self.assertIn(f"BACKEND_IMAGE={self.backend_v1}", self.runtime.read_text())
        self.assertEqual(self.git(self.repo, "worktree", "list").count("\n"), 0)

    def test_post_deploy_browser_failure_can_rollback_to_previous(self):
        self.run_cli("init", "--sha", self.sha_v1)
        code, _, _ = self.run_cli("deploy", self.sha_v2)
        self.assertEqual(code, 0)

        # Simulate Orca browser check failing after deploy succeeded -> bot calls rollback
        code, rb_out, _ = self.run_cli("rollback")
        self.assertEqual(code, 0)
        self.assertEqual(rb_out["status"], "rolled_back")
        self.assertEqual(rb_out["revision"], self.sha_v1)
        self.assertIn(f"BACKEND_IMAGE={self.backend_v1}", self.runtime.read_text())

    def test_rollback_refused_after_migration_deploy_failure(self):
        self._write_release(self.sha_v2, self.backend_v2, self.frontend_v2, ["head_b"])
        self.behavior_file.write_text(json.dumps({"fail_diagnose_for": self.sha_v2}))
        self.run_cli("init", "--sha", self.sha_v1)

        code, out, _ = self.run_cli("deploy", self.sha_v2, "--allow-migrations")
        self.assertEqual(code, 1)
        self.assertFalse(out["auto_rollback_allowed"])

        code, rb_out, _ = self.run_cli("rollback")
        self.assertEqual(code, 3)
        self.assertEqual(rb_out["status"], "rollback_refused")
        # Must NOT overwrite runtime.env back to v1
        self.assertIn(f"BACKEND_IMAGE={self.backend_v2}", self.runtime.read_text())

    def test_rollback_refused_after_successful_migration_deploy(self):
        self._write_release(self.sha_v2, self.backend_v2, self.frontend_v2, ["head_b"])
        self.run_cli("init", "--sha", self.sha_v1)
        code, _, _ = self.run_cli("deploy", self.sha_v2, "--allow-migrations")
        self.assertEqual(code, 0)

        code, rb_out, _ = self.run_cli("rollback")
        self.assertEqual(code, 3)
        self.assertEqual(rb_out["status"], "rollback_refused")

    def test_rejects_world_readable_runtime_file(self):
        os.chmod(self.runtime, 0o644)
        code, out, _ = self.run_cli("init", "--sha", self.sha_v1)
        self.assertEqual(code, 1)
        self.assertIn("0600", out["error"])


if __name__ == "__main__":
    unittest.main()
