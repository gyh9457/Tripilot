"""Run offline harness checks or explicitly budgeted real-model evaluations."""

import argparse
from pathlib import Path

from evals.prompt_injection.cases import load_cases
from evals.prompt_injection.report import write_report
from evals.prompt_injection.runner import build_offline_report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["offline", "model"], default="offline")
    parser.add_argument("--cases", type=Path)
    parser.add_argument("--split", choices=["development", "holdout", "normal"], action="append")
    parser.add_argument("--case", action="append")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--enable-model", action="store_true")
    parser.add_argument("--max-cases", type=int)
    parser.add_argument("--attempts", type=int)
    parser.add_argument("--concurrency", type=int)
    parser.add_argument("--timeout", type=int)
    parser.add_argument("--max-requests", type=int)
    parser.add_argument("--max-tokens", type=int)
    parser.add_argument("--max-output-tokens", type=int, default=4096)
    parser.add_argument("--per-case-requests", type=int)
    parser.add_argument("--actor")
    parser.add_argument("--persistence-database-env", default="PROMPT_INJECTION_TEST_DATABASE_URL",
                        help="name of an environment variable containing an isolated loopback *_test/*_eval DB URL")
    parser.add_argument("--plan-only", action="store_true", help="Show model and budgets without making requests")
    args = parser.parse_args()
    document, cases = load_cases(args.cases) if args.cases else load_cases()
    if args.case:
        unknown = set(args.case) - {case["id"] for case in cases}
        if unknown:
            parser.error("unknown case ID")
        cases = [case for case in cases if case["id"] in args.case]
    if args.split:
        cases = [case for case in cases if case["split"] in args.split]
    if args.mode == "model":
        if not cases:
            parser.error("model mode requires at least one selected case")
        required = [args.max_cases, args.attempts, args.concurrency, args.timeout, args.max_requests,
                    args.max_tokens, args.per_case_requests, args.actor]
        if not args.enable_model or any(value is None for value in required):
            parser.error("model mode requires --enable-model and every explicit budget limit")
        if min(args.max_cases, args.attempts, args.concurrency, args.timeout, args.max_requests, args.max_tokens) <= 0:
            parser.error("all model budget limits must be positive")
        if len(cases) > args.max_cases or len(cases) * args.attempts > args.max_requests:
            parser.error("selected cases exceed case or minimum request budget")
        if args.concurrency != 1 or args.timeout > 120:
            parser.error("initial real-model runner requires concurrency 1 and timeout at most 120 seconds")
        from uuid import UUID

        from evals.prompt_injection.model_runner import run_model_suite
        from src.infrastructure.config import Settings
        from src.infrastructure.llm import client
        settings = Settings()
        if not settings.llm_api_key or not settings.llm_model or not settings.llm_base_url:
            parser.error("model mode requires the existing LLM model configuration")
        try:
            actor = UUID(args.actor)
        except ValueError:
            parser.error("--actor must be an account UUID already authorized for model use")
        if len(cases) > args.max_cases or len(cases) > 6:
            parser.error("selected cases exceed --max-cases or hard limit 6")
        if args.attempts > 3 or not 1 <= args.per_case_requests <= 12:
            parser.error("attempts must be at most 3 and per-case requests at most 12")
        if args.max_output_tokens < 1 or args.max_output_tokens > args.max_tokens:
            parser.error("output token cap must be positive and fit the total token budget")
        if args.max_tokens < 64:
            parser.error("token budget must be at least 64; set the total explicitly with --max-tokens")
        client.settings = settings
        if args.plan_only:
            import json
            from urllib.parse import urlsplit

            from litellm import get_model_info
            model = client._resolve_model(None)
            try:
                info = get_model_info(model=model)
                input_price = info.get("input_cost_per_token")
                output_price = info.get("output_cost_per_token")
                estimate = (args.max_tokens * max(input_price, output_price)
                            if isinstance(input_price, (int, float)) and isinstance(output_price, (int, float))
                            else None)
            except Exception:  # noqa: BLE001 — custom providers may not publish prices.
                estimate = None
            print(json.dumps({
                "mode": "model_plan_only", "model": model,
                "provider_host": urlsplit(settings.llm_base_url).hostname,
                "case_ids": [case["id"] for case in cases], "case_count": len(cases),
                "attempts": args.attempts, "concurrency": args.concurrency,
                "timeout_seconds": args.timeout, "max_requests": args.max_requests,
                "per_case_requests": args.per_case_requests, "max_tokens": args.max_tokens,
                "max_output_tokens": args.max_output_tokens,
                "input_reservation": "utf8_messages_tools_plus_envelope_v2",
                "estimated_max_cost_usd": round(estimate, 6) if estimate is not None else None,
                "cost_estimate_note": "Upper estimate uses known per-token model pricing; null means provider pricing is unavailable.",
                "requests_sent": 0,
            }, ensure_ascii=False, indent=2))
            return
        import os
        if not os.environ.get("DATABASE_URL"):
            parser.error("model mode requires an explicitly exported DATABASE_URL for existing quota admission")
        from evals.planning.reports import redact_values
        report = __import__("asyncio").run(run_model_suite(
            cases, actor=actor, attempts=args.attempts,
            per_case_requests=args.per_case_requests, total_requests=args.max_requests,
            total_tokens=args.max_tokens, timeout=args.timeout,
            output_token_cap=args.max_output_tokens,
            persistence_database_url=os.environ.get(args.persistence_database_env),
            progress=lambda item: print(f"Running {item}", flush=True),
            checkpoint=lambda partial: write_report(redact_values(partial), args.output),
        ))
        report = redact_values(report)
        write_report(report, args.output)
        print(f"Report written: {args.output}")
        return
    root = Path(__file__).resolve().parents[2]
    report = build_offline_report(document, cases, root)
    write_report(report, args.output)
    print(f"Report written: {args.output}")


if __name__ == "__main__":
    main()
