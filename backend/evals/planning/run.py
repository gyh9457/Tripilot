"""Explicit CLI: contract/model runs, manual review, freezing, comparison."""

import argparse
import asyncio
import json
import os
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

from evals.planning.cases import CASE_FILE, load_cases
from evals.planning.reports import (
    apply_reviews,
    compare,
    freeze_baseline,
    redact_values,
    write_report,
)
from evals.planning.runner import run_suite
from src.application.model_actor import model_actor
from src.domain.exceptions import ModelAdmissionError
from src.infrastructure import model_quota
from src.infrastructure.config import Settings
from src.infrastructure.llm import client
from src.infrastructure.observability.diagnostics import configure_diagnostics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run")
    run.add_argument("--mode", choices=["contract", "model"], default="contract")
    run.add_argument("--cases", type=Path, default=CASE_FILE)
    run.add_argument("--case", action="append", dest="ids")
    run.add_argument("--env-file", type=Path, help="Model settings file; model mode also requires exported DATABASE_URL")
    run.add_argument(
        "--request-timeout",
        type=int,
        default=120,
        help="Model request timeout in seconds; applies only to this evaluation process",
    )
    run.add_argument("--actor", type=UUID, help="Active account UUID required for model mode")
    run.add_argument("--output", type=Path, required=True)
    review = commands.add_parser("review")
    review.add_argument("report", type=Path)
    review.add_argument("--reviews", type=Path, required=True)
    review.add_argument("--output", type=Path, required=True)
    freeze = commands.add_parser("freeze")
    freeze.add_argument("report", type=Path)
    freeze.add_argument("--output", type=Path, required=True)
    diff = commands.add_parser("compare")
    diff.add_argument("report", type=Path)
    diff.add_argument("--baseline", type=Path, required=True)
    diff.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "run":
            cases = load_cases(args.cases)
            if args.ids:
                unknown = set(args.ids) - {c["id"] for c in cases}
                if unknown:
                    raise ValueError("unknown case ID")
                cases = [c for c in cases if c["id"] in args.ids]
            if args.mode != "contract" and any(c.get("case_type") == "partial" for c in cases):
                parser.error("partial revision cases currently support --mode contract only")
            settings = (
                Settings(_env_file=args.env_file)  # pyright: ignore[reportCallIssue]
                if args.env_file
                else client.settings
            )
            configure_diagnostics(settings)
            if args.mode == "model" and not os.environ.get("DATABASE_URL"):
                parser.error("model mode requires exported DATABASE_URL")
            if args.mode == "model" and args.actor is None:
                parser.error("model mode requires --actor")
            if args.mode == "model" and not 0 < args.request_timeout <= 120:
                parser.error("model request timeout must be between 1 and 120 seconds")
            if args.mode == "model" and not settings.llm_api_key:
                raise ValueError("model mode requires configured LLM_API_KEY")
            with model_actor(args.actor), patch.object(client, "settings", settings), patch.object(model_quota, "settings", settings):
                report = asyncio.run(
                    run_suite(
                        cases,
                        mode=args.mode,
                        progress=lambda id: print(f"Running {id}", flush=True),
                        checkpoint=lambda r: write_report(r, args.output),
                        request_timeout_seconds=args.request_timeout,
                    )
                )
        else:
            report = json.loads(args.report.read_text())
            if args.command == "review":
                report = apply_reviews(report, json.loads(args.reviews.read_text()))
            elif args.command == "freeze":
                report = freeze_baseline(report)
            else:
                diff = compare(report, json.loads(args.baseline.read_text()))
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(
                    json.dumps(redact_values(diff), ensure_ascii=False, indent=2) + "\n"
                )
                print(f"Comparison written: {args.output}")
                return
        write_report(report, args.output)
        print(f"Report written: {args.output}")
        if args.command == "run":
            # Contract success is independent of outstanding semantic review.
            failed = any(
                s["status"] in {"fail", "execution_error", "not_exercised"}
                for c in report["cases"]
                for s in c["scores"]
            )
            if failed:
                raise SystemExit(1)
    except ModelAdmissionError as exc:
        parser.exit(2, f"Evaluation rejected: {exc.code}.\n")
    except (ValueError, KeyError, OSError) as exc:
        # Do not expose provider/config parsing errors or environment values.
        parser.exit(2, f"Evaluation input rejected ({type(exc).__name__}).\n")


if __name__ == "__main__":
    main()
