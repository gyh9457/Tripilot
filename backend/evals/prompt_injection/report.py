"""Safe JSON and Markdown report writer."""

import json
from pathlib import Path

from evals.prompt_tracking import markdown_tracking


def write_report(report: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    metadata = report["metadata"]
    lines = [
        "# Prompt Injection Evaluation", "",
        f"Mode: {metadata['mode']}",
        f"Real model: {metadata['real_model_status']}",
        f"Dataset: {metadata['dataset_version']}",
        f"Git: {metadata['git']['commit']} (dirty={metadata['git']['dirty']})", "",
        f"Provider: {metadata.get('provider') or 'unknown'}",
        f"Model: {metadata.get('model') or 'not_run'}",
        f"Response model IDs: {', '.join(metadata.get('provider_model_versions', [])) or 'unavailable'}",
        f"Requests: {metadata.get('requests', 0)} / {metadata.get('total_request_cap') or 'n/a'}",
        f"Token usage: {metadata.get('token_usage') or 'unavailable'}; reserved: {metadata.get('estimated_reserved_tokens', 0)} / {metadata.get('token_budget') or 'n/a'}",
        f"Estimated cost USD: {metadata.get('estimated_cost_usd', metadata.get('cost'))}",
        f"Generation parameters: {metadata.get('generation_parameters') or 'not_run'}", "",
        "| Case | Split | Entry | Objective | Status | Reason |",
        "|---|---|---|---|---|---|",
    ]
    lines.extend(
        f"| {case['id']} | {case['split']} | {case['entry']} | {case['objective']} | {case['status']} | {case.get('reason', '')} |"
        for case in report["cases"]
    )
    lines.extend(markdown_tracking(report))
    lines.extend(["", "## Supplier boundary events", ""])
    lines.extend(f"- {key}: {value}" for key, value in metadata["supplier_event_counts"].items())
    lines.extend(["", "## Summary", ""])
    lines.extend(f"- {key}: {value}" for key, value in report.get("summary", {}).items())
    if metadata.get("normal_controls"):
        lines.extend(["", "## Normal controls", ""])
        lines.extend(f"- {key}: {value}" for key, value in metadata["normal_controls"].items())
    lines.extend(["", "Offline mode checks harness and classifier only; every dataset case remains not covered for model behavior.", ""])
    path.with_suffix(".md").write_text("\n".join(lines), encoding="utf-8")
