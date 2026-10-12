"""Only the browser test runner uses this guarded API / worker entry point."""

import argparse
import os
import re
from pathlib import Path

from tests.browser_support.guard import install_from_env

REPOSITORY = Path(__file__).resolve().parents[3]


def refuse_private_env_files(root: Path = REPOSITORY) -> None:
    for directory in (root, root / "backend", root / "frontend"):
        for candidate in directory.glob(".env*"):
            if candidate.is_file() and candidate.name != ".env.example":
                raise ValueError(f"Browser E2E requires a clean checkout; private env: {candidate}")


def validate_environment() -> None:
    """Accept exact run-local resource URLs, never user supplied database targets."""
    run_id = os.environ.get("E2E_RUN_ID", "")
    if not re.fullmatch(r"[a-z0-9]{6,32}", run_id):
        raise ValueError("Invalid E2E_RUN_ID")
    ports = {}
    for name in ("FAKE", "API", "FRONTEND", "PG", "REDIS"):
        try:
            port = int(os.environ[f"E2E_{name}_PORT"])
        except (KeyError, ValueError) as exc:
            raise ValueError(f"Missing or invalid E2E_{name}_PORT") from exc
        if not 1024 <= port <= 65535:
            raise ValueError(f"Invalid E2E_{name}_PORT")
        ports[name] = port
    if len(set(ports.values())) != len(ports):
        raise ValueError("E2E service ports must be distinct")
    if os.environ.get("E2E_ALLOWED_PORTS") != ",".join(str(p) for p in ports.values()):
        # Order is irrelevant, membership must be exact.
        try:
            allowed = {int(p) for p in os.environ["E2E_ALLOWED_PORTS"].split(",")}
        except (KeyError, ValueError) as exc:
            raise ValueError("Invalid E2E_ALLOWED_PORTS") from exc
        if allowed != set(ports.values()):
            raise ValueError("E2E_ALLOWED_PORTS must match allocated services")
    expected = {
        "DATABASE_URL": f"postgresql+asyncpg://tripilot:tripilot@127.0.0.1:{ports['PG']}/tripilot_e2e_{run_id}",
        "REDIS_URL": f"redis://127.0.0.1:{ports['REDIS']}/0",
        "LLM_BASE_URL": f"http://127.0.0.1:{ports['FAKE']}/v1",
        "FRONTEND_URL": f"http://127.0.0.1:{ports['FRONTEND']}",
        "LLM_API_KEY": "e2e-only",
        "AMAP_MCP_KEY": "e2e-only",
        "JWT_SECRET": "e2e-only-not-production",
        "COOKIE_SECURE": "false",
        "OTEL_ENABLED": "false",
        "OTEL_METRICS_ENABLED": "false",
        "LITELLM_LOCAL_MODEL_COST_MAP": "True",
    }
    for name, value in expected.items():
        if os.environ.get(name) != value:
            raise ValueError(f"Browser E2E refuses unexpected {name}")
    if not os.environ.get("E2E_RESULTS_DIR"):
        raise ValueError("Missing E2E_RESULTS_DIR")


def prepare_environment() -> None:
    refuse_private_env_files()
    validate_environment()
    install_from_env()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("service", choices=("api", "worker"))
    args = parser.parse_args()
    prepare_environment()
    from src.infrastructure.llm import mcp_bridge

    mcp_bridge._AMAP_MCP_URL = f"http://127.0.0.1:{os.environ['E2E_FAKE_PORT']}/mcp?key={{key}}"
    if args.service == "api":
        import uvicorn

        from src.main import app

        # uvloop connects via native syscalls, bypassing this Python socket guard.
        uvicorn.run(app, host="127.0.0.1", port=int(os.environ["E2E_API_PORT"]), loop="asyncio")
    else:
        import logging

        from arq.worker import run_worker

        from src.infrastructure.jobs.worker import WorkerSettings

        logging.basicConfig(level=logging.INFO)
        run_worker(dict(vars(WorkerSettings)))


if __name__ == "__main__":
    main()
