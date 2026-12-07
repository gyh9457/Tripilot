#!/usr/bin/env python3
"""Classify changed repository paths into CI verification and release scopes."""

from __future__ import annotations

import argparse
from pathlib import PurePosixPath
import sys

ALL_FLAGS = (
    "run_backend",
    "run_frontend",
    "run_browser_e2e",
    "run_concurrency",
    "build_release",
)

DOC_BASENAMES = frozenset({"README.md", "AGENTS.md", "CLAUDE.md"})
DOC_ROOT_FILES = frozenset({"LICENSE", "GLOSSARY.md"})
DOC_TOP_DIRS = frozenset({"docs", "openspec", ".agents"})

BACKEND_RELEASE_EVAL_PREFIXES = ("backend/evals/travel_knowledge/",)
BACKEND_RELEASE_EVAL_FILES = frozenset({"backend/evals/prompt_tracking.py"})

DEPLOYMENT_SCRIPTS = frozenset(
    {
        "scripts/build-release.py",
        "scripts/build-release-on-server.py",
        "scripts/deploy.py",
        "scripts/operations.py",
        "scripts/verify-deployment.py",
        "scripts/verify-deployment.sh",
        "scripts/verify-operations-small.py",
        "scripts/verify-operations.py",
    }
)


def normalize_path(raw: str) -> str:
    path = raw.strip().replace("\\", "/")
    while path.startswith("./"):
        path = path[2:]
    return path


def is_doc_only_path(path: str) -> bool:
    if not path:
        return True
    posix = PurePosixPath(path)
    if posix.name in DOC_BASENAMES:
        return True
    if path in DOC_ROOT_FILES:
        return True
    if posix.parts and posix.parts[0] in DOC_TOP_DIRS:
        return True
    return False


def classify_path(raw_path: str) -> set[str]:
    """Return the CI scope flags required for a single changed path."""
    path = normalize_path(raw_path)
    if is_doc_only_path(path):
        return set()

    if path == ".github/workflows/ocr-review.yml":
        return set()
    if path == ".github/workflows/verify.yml":
        return set(ALL_FLAGS)

    if path == "Makefile":
        return {"run_backend", "run_frontend", "run_browser_e2e", "run_concurrency"}

    if path == ".dockerignore" or path.startswith("deploy/"):
        return {"build_release"}

    if path == "scripts/verify-migrations.sh":
        return {"run_backend"}
    if path in {"scripts/verify-browser-e2e.sh", "scripts/browser_e2e.py"}:
        return {"run_browser_e2e"}
    if path == "scripts/verify-concurrency.py":
        return {"run_concurrency"}
    if path in {"scripts/ci_scope.py", "scripts/tests/test_ci_scope.py"}:
        return set()
    if path in DEPLOYMENT_SCRIPTS or path.startswith("scripts/tests/"):
        return {"build_release"}

    if path.startswith("backend/"):
        if path.startswith("backend/tests/"):
            flags = {"run_backend", "run_concurrency"}
            if (
                path.startswith("backend/tests/browser_support/")
                or path.startswith("backend/tests/fixtures/")
                or path == "backend/tests/map_tools.py"
            ):
                flags.add("run_browser_e2e")
            if (
                path.startswith("backend/tests/deployment_support/")
                or path.startswith("backend/tests/fixtures/")
                or path == "backend/tests/map_tools.py"
            ):
                flags.add("build_release")
            return flags
        if path.startswith("backend/evals/"):
            if path in BACKEND_RELEASE_EVAL_FILES or path.startswith(BACKEND_RELEASE_EVAL_PREFIXES):
                return {"run_backend", "run_browser_e2e", "run_concurrency", "build_release"}
            return {"run_backend"}
        return {"run_backend", "run_browser_e2e", "run_concurrency", "build_release"}

    if path.startswith("frontend/"):
        if path.startswith("frontend/e2e/") or path == "frontend/playwright.config.ts":
            return {"run_frontend", "run_browser_e2e"}
        if (
            path.startswith("frontend/src/__tests__/")
            or path in {"frontend/vitest.config.ts", "frontend/vitest.node-jsdom.config.ts", "frontend/jsdom-bootstrap.ts"}
        ):
            return {"run_frontend"}
        return {"run_frontend", "run_browser_e2e", "build_release"}

    # Fail-closed: any unrecognized file triggers full verification and release build.
    return set(ALL_FLAGS)


def compute_scope(paths: list[str], *, force_all: bool = False) -> dict[str, bool]:
    if force_all:
        return {flag: True for flag in ALL_FLAGS}

    enabled: set[str] = set()
    for path in paths:
        if not path:
            continue
        enabled.update(classify_path(path))
        if len(enabled) == len(ALL_FLAGS):
            break
    return {flag: (flag in enabled) for flag in ALL_FLAGS}


def _read_paths(args: argparse.Namespace) -> list[str]:
    if args.paths_file is not None:
        raw = open(args.paths_file, "rb").read()
        sep = b"\0" if args.null else b"\n"
        return [item.decode("utf-8") for item in raw.split(sep) if item]
    return list(args.paths)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*", help="Changed repository-relative paths.")
    parser.add_argument("--paths-file", help="Read changed paths from a file.")
    parser.add_argument("--null", action="store_true", help="Paths file is NUL-delimited (git diff -z).")
    parser.add_argument("--force-all", action="store_true", help="Enable all verification and release scopes.")
    parser.add_argument("--github-output", help="Append key=value outputs to the given GITHUB_OUTPUT file.")
    args = parser.parse_args(argv)

    paths = [] if args.force_all else _read_paths(args)
    scope = compute_scope(paths, force_all=args.force_all)

    lines = [f"{flag}={'true' if scope[flag] else 'false'}" for flag in ALL_FLAGS]
    if args.github_output:
        with open(args.github_output, "a", encoding="utf-8") as handle:
            for line in lines:
                handle.write(f"{line}\n")
    for line in lines:
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
