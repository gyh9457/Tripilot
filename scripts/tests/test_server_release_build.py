import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "build-release-on-server.py"
spec = importlib.util.spec_from_file_location("server_release_build", SCRIPT)
server_build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server_build)


class ServerReleaseBuildTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.remote = root / "remote"
        self.checkout = root / "production"
        self.releases = root / "releases"
        self.releases.mkdir()
        self.git(root, "init", "-b", "main", str(self.remote))
        self.git(self.remote, "config", "user.email", "build@example.com")
        self.git(self.remote, "config", "user.name", "Build Test")
        builder = self.remote / "scripts/build-release.py"
        builder.parent.mkdir()
        builder.write_text(
            "from pathlib import Path\n"
            "import subprocess, sys\n"
            "assert sys.argv[1:4] == ['--platform', 'linux/amd64', '--output']\n"
            "assert not subprocess.check_output(['git', 'status', '--porcelain'])\n"
            "output = Path(sys.argv[4])\n"
            "output.mkdir()\n"
            "(output / 'release.json').write_bytes(subprocess.check_output(['git', 'rev-parse', 'HEAD']))\n"
        )
        self.git(self.remote, "add", ".")
        self.git(self.remote, "commit", "-m", "fixture builder")
        self.original = self.git(self.remote, "rev-parse", "HEAD")
        self.git(root, "clone", str(self.remote), str(self.checkout))
        self.git(self.remote, "commit", "--allow-empty", "-m", "candidate")
        self.candidate = self.git(self.remote, "rev-parse", "HEAD")
        paths = patch.multiple(server_build, REPOSITORY=self.checkout, RELEASE_ROOT=self.releases)
        paths.start()
        self.addCleanup(paths.stop)

    def git(self, repository, *args):
        result = subprocess.run(
            ["git", "-C", str(repository), *args], check=True, text=True, capture_output=True,
        )
        return result.stdout.strip()

    def test_builds_exact_candidate_without_switching_production_checkout(self):
        with patch.object(server_build, "check_release") as check:
            destination = server_build.build_candidate(self.candidate)
            self.assertEqual(destination, self.releases / self.candidate)
            self.assertEqual((destination / "release.json").read_text().strip(), self.candidate)
            self.assertEqual(server_build.build_candidate(self.candidate), destination)
            check.assert_called_with(destination, self.candidate)
        self.assertEqual(self.git(self.checkout, "rev-parse", "HEAD"), self.original)
        self.assertEqual(self.git(self.checkout, "worktree", "list").count("\n"), 0)

    def test_stale_revision_cannot_publish_a_candidate(self):
        with self.assertRaisesRegex(ValueError, "tip of origin/main"):
            server_build.build_candidate(self.original)
        self.assertFalse((self.releases / self.original).exists())

    def test_failed_verification_leaves_no_candidate_or_worktree(self):
        with patch.object(server_build, "check_release", side_effect=ValueError("invalid image")):
            with self.assertRaisesRegex(ValueError, "invalid image"):
                server_build.build_candidate(self.candidate)
        self.assertFalse((self.releases / self.candidate).exists())
        self.assertEqual(list(self.releases.glob(".build-*")), [])
        self.assertEqual(self.git(self.checkout, "worktree", "list").count("\n"), 0)
