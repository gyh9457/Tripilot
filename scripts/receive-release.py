#!/usr/bin/env python3
"""Receive and load a Tripilot release through a forced SSH command."""
import fcntl
import filecmp
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

RELEASE_ROOT = Path("/srv/tripilot/releases")
RELEASE_FILES = {"images.tar", "images.env", "release.json"}
IMAGE_FORMAT = (
    '{{.Id}}|{{.Os}}/{{.Architecture}}|'
    '{{index .Config.Labels "org.opencontainers.image.revision"}}|'
    '{{index .Config.Labels "io.tripilot.source-hash"}}'
)


def receive_archive(stage):
    remaining = RELEASE_FILES.copy()
    with tarfile.open(fileobj=sys.stdin.buffer, mode="r|") as archive:
        for member in archive:
            if member.name not in remaining or not member.isfile() or member.size == 0:
                raise ValueError("Unexpected, duplicate or empty release file")
            with archive.extractfile(member) as source, (stage / member.name).open("xb") as target:
                shutil.copyfileobj(source, target, length=1024 * 1024)
            remaining.remove(member.name)
    if remaining:
        raise ValueError("Release archive is incomplete")


def load_release(stage, revision):
    manifest = json.loads((stage / "release.json").read_text())
    if (manifest["revision"] != revision or manifest["platform"] != "linux/amd64"
            or manifest["dirty"] is not False or not manifest["migration_heads"]):
        raise ValueError("Manifest must describe the requested clean linux/amd64 release")
    expected_env = []
    image_ids = []
    source_hash = manifest["source_hash"]
    if not re.fullmatch(r"[0-9a-f]{64}", source_hash):
        raise ValueError("Invalid source hash in release manifest")
    for role in ("backend", "frontend"):
        image_id = manifest["images"][role]["image_id"]
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", image_id):
            raise ValueError("Invalid image ID in release manifest")
        image_ids.append(image_id)
        expected_env.append(f"{role.upper()}_IMAGE={image_id}\n")
    if (stage / "images.env").read_text() != "".join(expected_env):
        raise ValueError("Image references do not match the release manifest")

    subprocess.run(["docker", "load", "--input", str(stage / "images.tar")], check=True)
    for image_id in image_ids:
        identity = subprocess.check_output(
            ["docker", "image", "inspect", "--format", IMAGE_FORMAT, image_id], text=True
        ).strip()
        if identity != f"{image_id}|linux/amd64|{revision}|{source_hash}":
            raise ValueError("Loaded image does not match the release manifest")


def main():
    command = re.fullmatch(r"tripilot-release ([0-9a-f]{40})", os.environ.get("SSH_ORIGINAL_COMMAND", ""))
    if not command:
        raise ValueError("Expected tripilot-release followed by a full Git SHA")
    revision = command[1]
    destination = RELEASE_ROOT / revision
    os.umask(0o077)
    with tempfile.TemporaryDirectory(dir=RELEASE_ROOT, prefix=".incoming-") as directory:
        stage = Path(directory) / "bundle"
        stage.mkdir()
        receive_archive(stage)
        with (RELEASE_ROOT / ".delivery.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if destination.exists() or destination.is_symlink():
                if (destination.is_symlink() or not destination.is_dir()
                        or not all((destination / name).is_file() and not (destination / name).is_symlink()
                                   and filecmp.cmp(stage / name, destination / name, shallow=False)
                                   for name in RELEASE_FILES)):
                    raise ValueError("A different release already exists for this Git SHA")
                load_release(destination, revision)
            else:
                load_release(stage, revision)
                stage.rename(destination)
    print(f"Release loaded: {destination}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, tarfile.TarError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"Release delivery failed: {error}") from None
