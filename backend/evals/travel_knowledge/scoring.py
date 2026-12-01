"""Deterministic identity checks; semantic support requires human claim review."""

from src.application.use_cases.knowledge_evaluation_use_cases import retrieval_strategy_complete


def retrieval_metrics(retrieved: list[str], expected: list[str], k: int = 5) -> dict:
    relevant = set(expected)
    hits = relevant.intersection(retrieved[:k])
    rank = next((i for i, item in enumerate(retrieved[:k], 1) if item in relevant), None)
    return {
        "hit_at_1": float(not relevant.isdisjoint(retrieved[:1])) if relevant else None,
        "hit_at_k": float(bool(hits)) if relevant else None,
        "recall_at_k": len(hits) / len(relevant) if relevant else None,
        "mrr": 1 / rank if rank else (0.0 if relevant else None),
    }


def citation_metrics(
    cited: list[str], evidence_sources: dict[str, str], allowed_sources: list[str]
) -> dict:
    allowed = set(allowed_sources)
    valid = sum(key in evidence_sources and evidence_sources[key] in allowed for key in cited)
    return {"citation_validity": valid / len(cited) if cited else None}


def semantic_metrics(claim_reviews: list[bool] | None) -> dict:
    if not claim_reviews:
        return {
            "groundedness": None,
            "unsupported_claim_rate": None,
            "review_status": "pending_human_review",
        }
    groundedness = sum(claim_reviews) / len(claim_reviews)
    return {
        "groundedness": groundedness,
        "unsupported_claim_rate": 1 - groundedness,
        "review_status": "human_reviewed",
    }


def summarize_retrieval(rows: list[dict]) -> dict:
    """Separate requested-strategy quality from measured fallback audit results."""
    summary = {}
    for strategy in sorted({row["strategy"] for row in rows}):
        selected = [row for row in rows if row["strategy"] == strategy]
        measured = [row for row in selected if row['status'] in {'scored', 'degraded'}]
        scored = [row for row in measured if row['status'] == 'scored' and retrieval_strategy_complete(row)]
        degraded = [row for row in measured if row not in scored]
        item: dict[str, int | float | None] = {
            "scored": len(scored),
            "retrieval_metric_case_count": sum(row.get("hit_at_k") is not None for row in scored),
            "scored_without_retrieval_target": sum(row.get("hit_at_k") is None for row in scored),
            "degraded": len(degraded),
            "degraded_retrieval_metric_case_count": sum(row.get('hit_at_k') is not None for row in degraded),
            "degraded_without_retrieval_target": sum(row.get('hit_at_k') is None for row in degraded),
            "not_run": sum(row["status"] == "not_run" for row in selected),
            "execution_errors": sum(row["status"] == "execution_error" for row in selected),
        }
        for source, target in (
            ("hit_at_1", "hit_at_1"),
            ("hit_at_k", "hit_at_5"),
            ("recall_at_k", "recall_at_5"),
            ("mrr", "mrr_at_5"),
            ("latency_ms", "mean_latency_ms"),
        ):
            values = [row[source] for row in scored if row.get(source) is not None]
            item[target] = sum(values) / len(values) if values else None
            degraded_values = [row[source] for row in degraded if row.get(source) is not None]
            item[f'degraded_{target}'] = sum(degraded_values) / len(degraded_values) if degraded_values else None
        for prefix, bucket in (('', scored), ('degraded_', degraded)):
            observations = [row['retrieved_source_ids'] for row in bucket
                            if 'hit_at_k' in row and row['hit_at_k'] is None
                            and isinstance(row.get('retrieved_source_ids'), list)]
            item[f'{prefix}no_target_candidate_observations'] = len(observations)
            item[f'{prefix}no_target_with_candidates'] = sum(map(bool, observations)) if observations else None
        tokens = [row.get("usage", {}).get("provider_tokens") for row in measured]
        item["provider_tokens"] = (
            sum(tokens) if tokens and all(t is not None for t in tokens) else None
        )
        summary[strategy] = item
    return summary
