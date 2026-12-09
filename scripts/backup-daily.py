"""Scheduled PostgreSQL backup bound to the running Tripilot release."""
import os
import re
import runpy
import subprocess
import sys

CONTROLLER = "/usr/local/bin/tripilot-release-ctl"


def command(args, timeout=15):
    result = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError("Failed to inspect the running production release")
    return result.stdout.strip()


def running_images(project):
    template = ('{{.State.Running}}|{{.Image}}|'
                '{{index .Config.Labels "com.docker.compose.project"}}|'
                '{{index .Config.Labels "com.docker.compose.service"}}')
    images = {}
    for service in ("api", "worker", "frontend"):
        active, image, project_label, service_label = command([
            "/usr/bin/docker", "container", "inspect", "--format", template, f"{project}-{service}-1",
        ]).split("|")
        if (active, project_label, service_label) != ("true", project, service):
            raise RuntimeError("Production service identity or running state changed")
        images[service] = image
    return images


def backup():
    # Share the lock and checkout lifecycle with the installed release controller.
    controller = runpy.run_path(CONTROLLER)
    try:
        ctl = controller["ReleaseController"](
            repository=controller["DEFAULT_REPOSITORY"],
            release_root=controller["DEFAULT_RELEASE_ROOT"],
            state_dir=controller["DEFAULT_STATE_DIR"],
            backup_root=controller["DEFAULT_BACKUP_ROOT"],
            runtime_file=controller["DEFAULT_RUNTIME_FILE"],
            project=controller["DEFAULT_PROJECT"],
        )
        with ctl.lock():
            state = ctl.load_state()
            if not state or not state.get("active") or state.get("in_progress") is not None:
                raise RuntimeError("No settled production release in release state")
            revision = state["active"]["revision"]
            release = controller["load_release_manifest"](ctl.release_root, revision)
            images = {
                "api": release["backend_image"],
                "worker": release["backend_image"],
                "frontend": release["frontend_image"],
            }
            if running_images(ctl.project) != images:
                raise RuntimeError("Running production images do not match the active release")
            with ctl.worktree(revision) as checkout:
                result = ctl._run_operations(
                    checkout, release["release_path"], "backup", "--root", str(ctl.backup_root), timeout=480,
                )
            backup_id = result["backup_id"]
            if result["state"] != "created" or not re.fullmatch(r"[A-Za-z0-9-]+", backup_id):
                raise RuntimeError("Invalid backup result")
            if running_images(ctl.project) != images:
                raise RuntimeError("Production release changed during scheduled backup")
            return f"created revision={revision} backup_id={backup_id}"
    except controller["ReleaseError"] as exc:
        raise RuntimeError(str(exc)) from None


def write_log(message, failed=False):
    level = "daemon.err" if failed else "daemon.info"
    subprocess.run(["/usr/bin/logger", "-p", level, "-t", "tripilot-backup", "--", message], check=True)
    print(message, file=sys.stderr if failed else sys.stdout)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        write_log(backup())
    except (RuntimeError, KeyError, ValueError, OSError, subprocess.SubprocessError) as exc:
        reason = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
        write_log("failed: " + reason, failed=True)
        try:
            from backup_mail import send_failure
            send_failure(reason)
        except (RuntimeError, OSError, ImportError) as mail_error:
            detail = str(mail_error) if isinstance(mail_error, RuntimeError) else type(mail_error).__name__
            write_log("email alert failed: " + detail, failed=True)
        raise SystemExit(1) from None
