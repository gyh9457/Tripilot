#!/usr/bin/env python3
"""Build a Tripilot candidate through a forced SSH command."""

import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

REPOSITORY = Path.home() / "repos" / "Tripilot"
RELEASE_ROOT = Path("/srv/tripilot/releases")
IMAGE_FORMAT = (
    '{{.Id}}|{{.Os}}/{{.Architecture}}|'
    '{{index .Config.Labels "org.opencontainers.image.revision"}}|'
    '{{index .Config.Labels "io.tripilot.source-hash"}}'
)


def check_release(directory, revision):
    manifest = json.loads((directory / "release.json").read_text())
    if (manifest["revision"] != revision or manifest["platform"] != "linux/amd64"
            or manifest["dirty"] is not False or not manifest["migration_heads"]):
        raise ValueError("Manifest must describe the requested clean linux/amd64 release")
    source_hash = manifest["source_hash"]
    if not re.fullmatch(r"[0-9a-f]{64}", source_hash):
        raise ValueError("Invalid source hash in release manifest")
    expected_env = []
    for role in ("backend", "frontend"):
        image_id = manifest["images"][role]["image_id"]
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", image_id):
            raise ValueError("Invalid image ID in release manifest")
        expected_env.append(f"{role.upper()}_IMAGE={image_id}\n")
        identity = subprocess.check_output(
            ["docker", "image", "inspect", "--format", IMAGE_FORMAT, image_id], text=True
        ).strip()
        if identity != f"{image_id}|linux/amd64|{revision}|{source_hash}":
            raise ValueError("Local image does not match the release manifest")
    if (directory / "images.env").read_text() != "".join(expected_env):
        raise ValueError("Image references do not match the release manifest")


def build_candidate(revision):
    git = ["git", "-C", str(REPOSITORY)]
    destination = RELEASE_ROOT / revision
    with (RELEASE_ROOT / ".candidate-build.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        subprocess.run(
            [*git, "fetch", "--no-tags", "origin", "refs/heads/main"],
            check=True,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        )
        head = subprocess.check_output([*git, "rev-parse", "FETCH_HEAD"], text=True).strip()
        if head != revision:
            raise ValueError("Requested revision is no longer the tip of origin/main")
        if destination.is_symlink():
            raise ValueError("Release directory must not be a symlink")
        if destination.exists():
            check_release(destination, revision)
            return destination

        with tempfile.TemporaryDirectory(dir=RELEASE_ROOT, prefix=".build-") as directory:
            workspace = Path(directory)
            checkout = workspace / "source"
            output = workspace / "release"
            subprocess.run([*git, "worktree", "add", "--detach", str(checkout), revision], check=True)
            try:
                subprocess.run(
                    ["python3", str(checkout / "scripts/build-release.py"), "--platform", "linux/amd64",
                     "--output", str(output)],
                    cwd=checkout,
                    check=True,
                )
                check_release(output, revision)
            finally:
                subprocess.run([*git, "worktree", "remove", "--force", str(checkout)], check=True)
            output.rename(destination)
    return destination


def main():
    command = re.fullmatch(r"tripilot-build-release ([0-9a-f]{40})", os.environ.get("SSH_ORIGINAL_COMMAND", ""))
    if not command:
        raise ValueError("Expected tripilot-build-release followed by a full Git SHA")
    os.umask(0o077)
    print(f"Candidate ready: {build_candidate(command[1])}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"Candidate build failed: {error}") from None
