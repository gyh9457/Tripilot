from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import ci_scope  # noqa: E402


class CIScopeTests(unittest.TestCase):
    def assert_scope(self, paths: list[str], **expected: bool) -> None:
        full_expected = {flag: False for flag in ci_scope.ALL_FLAGS}
        full_expected.update(expected)
        self.assertEqual(ci_scope.compute_scope(paths), full_expected)

    def test_docs_and_metadata_only_skip_all_jobs(self) -> None:
        self.assert_scope(
            [
                "README.md",
                "AGENTS.md",
                "CLAUDE.md",
                "GLOSSARY.md",
                "LICENSE",
                "docs/development/testing-and-verification.md",
                "openspec/changes/foo/proposal.md",
                ".agents/skills/pr/SKILL.md",
                "frontend/README.md",
                "frontend/AGENTS.md",
                "backend/CLAUDE.md",
                ".github/workflows/ocr-review.yml",
            ]
        )

    def test_empty_diff_skips_all_jobs(self) -> None:
        self.assert_scope([])

    def test_frontend_app_change_skips_backend_and_concurrency(self) -> None:
        self.assert_scope(
            ["frontend/src/components/trips/day-timeline.tsx"],
            run_frontend=True,
            run_browser_e2e=True,
            build_release=True,
        )

    def test_frontend_unit_test_only_runs_frontend(self) -> None:
        self.assert_scope(
            ["frontend/src/__tests__/components/day-timeline.test.tsx", "frontend/vitest.config.ts"],
            run_frontend=True,
        )

    def test_frontend_e2e_test_skips_release_build(self) -> None:
        self.assert_scope(
            ["frontend/e2e/main-flow.spec.ts", "frontend/playwright.config.ts"],
            run_frontend=True,
            run_browser_e2e=True,
        )

    def test_backend_app_change_skips_frontend(self) -> None:
        self.assert_scope(
            ["backend/src/application/use_cases/trip_use_cases.py"],
            run_backend=True,
            run_browser_e2e=True,
            run_concurrency=True,
            build_release=True,
        )

    def test_backend_unit_test_skips_frontend_e2e_and_release(self) -> None:
        self.assert_scope(
            ["backend/tests/unit/test_trip.py"],
            run_backend=True,
            run_concurrency=True,
        )

    def test_backend_shared_test_support_triggers_dependent_jobs(self) -> None:
        self.assert_scope(
            ["backend/tests/browser_support/fake_server.py"],
            run_backend=True,
            run_browser_e2e=True,
            run_concurrency=True,
        )
        self.assert_scope(
            ["backend/tests/deployment_support/helper.py"],
            run_backend=True,
            run_concurrency=True,
            build_release=True,
        )
        self.assert_scope(
            ["backend/tests/map_tools.py"],
            run_backend=True,
            run_browser_e2e=True,
            run_concurrency=True,
            build_release=True,
        )

    def test_backend_eval_separation(self) -> None:
        self.assert_scope(
            ["backend/evals/prompt_injection/run.py"],
            run_backend=True,
        )
        self.assert_scope(
            ["backend/evals/travel_knowledge/run.py"],
            run_backend=True,
            run_browser_e2e=True,
            run_concurrency=True,
            build_release=True,
        )

    def test_makefile_runs_verification_without_release_build(self) -> None:
        self.assert_scope(
            ["Makefile", "README.md", "LICENSE"],
            run_backend=True,
            run_frontend=True,
            run_browser_e2e=True,
            run_concurrency=True,
        )

    def test_deploy_and_release_scripts_only_trigger_release_build(self) -> None:
        self.assert_scope(["deploy/compose.production.yml"], build_release=True)
        self.assert_scope(["scripts/build-release.py"], build_release=True)
        self.assert_scope([".dockerignore"], build_release=True)

    def test_individual_verification_scripts(self) -> None:
        self.assert_scope(["scripts/verify-migrations.sh"], run_backend=True)
        self.assert_scope(["scripts/browser_e2e.py"], run_browser_e2e=True)
        self.assert_scope(["scripts/verify-concurrency.py"], run_concurrency=True)

    def test_verify_workflow_and_unknown_files_fail_closed(self) -> None:
        all_true = {flag: True for flag in ci_scope.ALL_FLAGS}
        self.assert_scope([".github/workflows/verify.yml"], **all_true)
        self.assert_scope(["unknown-top-level-file.txt"], **all_true)

    def test_cli_null_delimited_and_github_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            paths_file = Path(tmpdir) / "paths.bin"
            output_file = Path(tmpdir) / "github_output.txt"
            paths_file.write_bytes(b"README.md\0frontend/src/app/page.tsx\0")

            result = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts/ci_scope.py"),
                    "--paths-file",
                    str(paths_file),
                    "--null",
                    "--github-output",
                    str(output_file),
                ],
                check=True,
                text=True,
                capture_output=True,
            )
            expected = (
                "run_backend=false\n"
                "run_frontend=true\n"
                "run_browser_e2e=true\n"
                "run_concurrency=false\n"
                "build_release=true\n"
            )
            self.assertEqual(result.stdout, expected)
            self.assertEqual(output_file.read_text(encoding="utf-8"), expected)

    def test_cli_force_all(self) -> None:
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/ci_scope.py"), "--force-all"],
            check=True,
            text=True,
            capture_output=True,
        )
        for flag in ci_scope.ALL_FLAGS:
            self.assertIn(f"{flag}=true\n", result.stdout)


if __name__ == "__main__":
    unittest.main()
