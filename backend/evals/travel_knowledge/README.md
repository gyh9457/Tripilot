> 提交证据范围见[提交整理与归档说明](../../../docs/operations/acceptance/xiamen-rag/README.md)。下文历史轮次中未精选的报告、临时脚本和日志仅在本地保留，不是新checkout的运行依赖。

# Xiamen knowledge evaluation

The automated entry point also supports `--publish`, `--env-file`, `--baseline`,
`--require-complete`, `--min-hit-at-1`, `--min-hit-at-5`, `--min-recall-at-5` and
`--max-recall-drop`.
Published reports are available in the authorized internal console at
`/internal/knowledge-evals`; the page does not start paid requests.
See [console operation](../../../docs/operations/knowledge-evaluation-console.md)
for permissions, persistent storage, CLI examples and gate semantics.

`cases.json` has 60 readable, agent-authored annotated cases: 40 dev / 20 holdout,
40 retrieval / 20 planning (10 planning cases in each split). Split assignments are fixed. Expected source identities and
behavior notes are visible for reviewer audit. They have **not** been human reviewed;
this is a provisional benchmark, not evidence of production answer quality. Avoid using
holdout cases to tune ranking. No fabricated baseline or semantic quality scores are shipped.

Run deterministic metric tests:

```sh
cd backend
uv run pytest tests/unit/evals/test_travel_knowledge_eval.py
```

`scoring.retrieval_metrics` measures source recall@k and reciprocal rank@k, using unique
expected source identities. Pass ordered results (duplicates occupy a retrieval slot).
No-answer cases return null, rather than a misleading perfect recall. These metrics
measure source retrieval, not claim correctness or precise paragraph coverage.

`citation_metrics` checks cited evidence IDs exist in the evidence actually returned and
belong to an allowed expected source. A valid citation ID does not prove that a claim is
supported by the text. Missing citations return null and should be reviewed for omissions.

`semantic_metrics` must receive **human** per-claim boolean judgments: whether the cited
excerpt supports the entire factual claim, including date, branch and conditions. It
returns groundedness and unsupported claim rate only after review; otherwise both null
and `pending_human_review`. Do not substitute lexical overlap or an agent self-rating.
Also manually inspect citation completeness, unknown-rule abstention, branch confusion,
planning date/opening constraints and conflicts. Preserve claim text and evidence IDs in
a review record before entering judgments. The 20 planning cases are a manual behavioral
rubric; automated retrieval success does not imply itinerary constraint compliance.

Corpus limitations and the provenance capture method are in
`backend/knowledge/xiamen/audit.md`. Missing ticket/reservation/hours data are deliberate
knowledge-gap cases. Shuzhuang summer hours conflict with an open-ended adjustment notice;
answers must disclose that rather than selecting the more convenient version.

Score captured predictions (this makes no provider calls):

```sh
uv run python -m evals.travel_knowledge.run --split dev \
  --predictions /tmp/knowledge-predictions.json --output /tmp/knowledge-score.json
```

Prediction format is an object keyed by `case_id`, for example:

```json
{"knowledge-006": {"retrieved_source_ids": ["museum-main-hours"],
 "evidence_sources": {"actual-returned-chunk-id": "museum-main-hours"},
 "cited_evidence_ids": ["actual-returned-chunk-id"]}}
```

Only use IDs captured from a real run. Missing case predictions are `not_run` and receive
no invented retrieval scores. CLI reports always leave semantic values null; a reviewer
can call `semantic_metrics` after storing their claim-by-claim review separately. This
runner scores provided artifacts; it does not run retrieval or planner inference itself.

## Execute production paths

```sh
# 20 planning probes, including knowledge-060 partial revision; no paid model calls
uv run python -m evals.travel_knowledge.run --mode contract --split all --output /tmp/contract.json
# Live chat/retrieval with a fixed unavailable-map boundary (requires configuration)
uv run python -m evals.travel_knowledge.run --mode model --split dev --actor-user-id USER_UUID --output /tmp/model.json
# Actual configured pgvector/keyword retrieval; disabled configuration is recorded not_run
uv run python -m evals.travel_knowledge.run --mode retrieval --split dev --output /tmp/retrieval.json
```

Contract mode calls the real `graph.plan_itinerary` for 19 cases and
`revision_planner.generate_revision` for one; only external boundaries are scripted.
Its snapshot retriever uses exact-place filtering and MUST NOT be reported as measured
hybrid retrieval quality. Fixture proposals deliberately include invalid entries to probe
validation. `plan_returned` is an execution outcome, **not a semantic pass**. In model mode the prompt includes each query in a production PlanningContext. Chat and
retrieval use configured real providers; map access defaults to `--map-mode fixed_unavailable`
so baseline and RAG planning share the same controlled unavailable-map boundary. Use
`--map-mode live` explicitly for a separate real-MCP run. Provider failures are recorded
by exception type without secret-bearing raw errors.

The recorded `runs/2026-10-20-contract.json` executed 20 cases: 9 validation rejections,
11 plans returned, no execution errors. This is not a quality acceptance report. Lunar New
Year's Eve closure has no machine-readable lunar-calendar rule in this corpus; conflict
and reservation cases require manual output inspection. `runs/2026-10-20-retrieval.json`
records 40 **not_run** entries because production retrieval was disabled in this environment.
No live retrieval Recall/MRR or model groundedness claim is available. Keep holdout results
for final inspection; do not use this first inventory execution as a tuning dataset.


## Retrieval comparison and usage

```sh
# Runs three independent strategies against the same fixed case/corpus/model/index version
uv run python -m evals.travel_knowledge.run --mode retrieval --strategy compare --split dev --output /tmp/retrieval-compare.json
# Identical planning input/fixture with and without knowledge, no paid calls
uv run python -m evals.travel_knowledge.run --mode contract --knowledge compare --split all --output /tmp/contract-compare.json
# Explicitly opt in later, after real services are configured; makes real model calls
uv run python -m evals.travel_knowledge.run --mode model --knowledge compare --split dev --output /tmp/model-compare.json
```

`--strategy keyword|vector|hybrid` selects one strategy; `compare` runs all three.
`--retrieval-date YYYY-MM-DD` selects the visit-date window passed to every actual
retrieval probe, including all three strategies in comparison mode. It requires a
valid calendar date in that exact format and defaults to `2026-10-20` to reproduce
older commands. Per-case audit configuration, progress reports and final reports
record the selected value as `visit_date_for_retrieval`. Planning/model execution
continues to use each case's declared fixture dates; this option only changes its
report configuration, not those planning dates. Existing reports are not rewritten.

For final retrieval acceptance, explicitly select the actual metadata import day.
If the controller imports on October 23, 2026, the parameter is
`--retrieval-date 2026-10-23`:

```sh
uv run python -m evals.travel_knowledge.run --mode retrieval --strategy compare \
  --retrieval-date 2026-10-23 --cases-file evals/travel_knowledge/cases-final-v3.json \
  --split all --actor-user-id USER_UUID --output /tmp/final-retrieval-compare.json
```

Use the actual import day if it differs. The controller owns the final import,
configuration and live run; selecting a date does not import metadata or enable services.

Hit@1 is 1 when the first result is an expected source. Hit@5 is 1 if any expected
source is among the first five results. Recall@5 measures the
fraction of expected source IDs returned. These scores are null for deliberately
unanswerable cases. The summary counts observed no-target cases and how many
returned retrieval candidates. Judge abstention from the actual answer during
review. When a case supplies a place and that place has fewer than five sources,
use Hit@1 and MRR to check ordering within the candidate set.
`latency_ms` measures each retrieval invocation or whole planning invocation, not an
invented service-only latency. Reports record requested strategy, actual returned modes,
RRF k=60 and Top-K=5. Each strategy gets a separate retriever instance to avoid sharing
query-vector caches between strategies. Provider token/cost values remain null when not
reported. Model mode records response usage when the production LLM exposes it; it does
not estimate cost from token counts. Contract mode states that no provider calls occur.
Embedding usage/statistics are carried from `last_retrieval_stats` when available.

Local `runs/2026-10-20-contract-comparison.json` contains 40 executions: knowledge enabled
9 rejected / 11 returned; disabled baseline 20 returned. The baseline deliberately uses
the same scripted proposal and proves the validator changes behavior, not improved model
quality. `runs/2026-10-20-retrieval-comparison.json` records all 120 strategy/case attempts
as `not_run` because retrieval is disabled. No paid model or embedding calls were made.

## Remaining acceptance work (tasks 5.1 / 5.2)

`human-review-template.json` contains empty per-case records for rules actually satisfied,
hard-condition evidence, unknown visibility, and preservation of outside-scope content and
citations. Claim records should contain claim text, evidence IDs, supported boolean,
reviewer and review date. Fill these only after actual human inspection. Local production
regression tests validate selected contracts, but do not replace this semantic review.

The code for strategy comparison, same-input baseline, timings and usage capture is ready.
After services are configured, import the frozen corpus, record embedding/index versions,
run live retrieval comparisons and real-model planning comparisons, then review semantics.
These unexecuted service measurements and human reviews remain acceptance gaps. Do not
mark tasks 5.1/5.2 or quality thresholds fully passed based on contract execution alone.
No generation-task orchestration/full-rerank or explanation-followup end-to-end quality
score is claimed by this graph/revision harness.

Model generation probes return `not_run/model_provider_unconfigured` with zero LLM calls when
model name, endpoint or API key is absent. This preflight does not call a provider.

## Live actor and evidence provenance

Live retrieval/model evaluation requires an active database user via `--actor-user-id`.
If omitted, exactly one UUID in `KNOWLEDGE_EVAL_ADMIN_USER_IDS` is selected; missing,
ambiguous or inactive identity is refused before provider execution. Requests retain the
production permit and quota checks; the recorded actor is the account charged by those
existing quotas. No credentials enter the report. Offline corpus import has its own
admin-import usage boundary and is separate from this evaluator.

Model runs record actual retrieved evidence even when plan validation rejects a proposal,
and revision reports retain the original snapshot, scope, full resulting snapshot and
unknowns. Database index manifests are captured before/after live planning as well as
retrieval. Contract runs still use explicitly scripted boundaries. The frozen planning
inventory mostly exercises graph generation; do not claim full orchestration, full-replan
or explanatory-follow-up quality coverage merely because these graph cases execute.

## Final acceptance v3 audit artifacts

`cases-final-v3.json` preserves `cases.json` and `cases-v2.json` as historical inputs. The
new set has 40 dev / 20 holdout cases: 10 planning cases in each split, 30 dev
retrieval cases (20 positive / 10 unknown), and 10 holdout retrieval cases (6 positive /
4 unknown). Expected-source metrics exclude unknown cases and remain null for those
cases; `summarize_retrieval` exposes both denominators. Annotations remain
agent-authored and pending human review. The evaluation role authored held cases
from the archived official corpus; production fixes must not use held content/results.

Retrieval rows record `strategy_complete` from `actual_modes`. Keyword fallback,
unavailable vector execution, and missing or unknown mode evidence produce
`status: degraded`; their retrieved evidence and per-case scores remain in the audit.
Only completed requested strategies enter the normal `scored`, Hit/Recall/MRR and
latency summaries. Separate `degraded`, `degraded_retrieval_metric_case_count`,
`degraded_without_retrieval_target`, and `degraded_*` metric fields expose the excluded
denominators and measurements. Reported provider tokens include both completed and
degraded measured rows. Completion/quality gates and baseline comparability reject
degraded or unverified paths, including no-target cases. Historical reports remain
readable; a legacy `scored` status alone cannot establish the requested execution path.

Every final planning fixture explicitly declares dates, scenario, constraints,
travelers, must-visit names and the saved evidence input where applicable. Initial
and full-revision generation probes call `graph.plan_itinerary`. Partial probes call
`revision_planner.generate_revision`. Explanation probes call
`KnowledgeExplainer.explain` with saved evidence and record snapshot equality.

The two dev cases with `preflight_expected_reply` call the production
`KnowledgeExplainer.preflight` with the declared requirements and saved trip.
With knowledge enabled, the runner checks the expected source and clarification.
With knowledge disabled, it records whether preflight lets the request proceed.
Both variants check snapshot equality and complete without calling chat or
entering generation. A mismatch fails `--require-complete`. In model mode the
enabled variant uses the configured retriever and requires an active evaluation
actor for embedding calls.

`intended_scenario`, `execution_route`, `parser_exercised=false` and
`api_publication_exercised=false` prevent claiming parser/API/ARQ publication coverage.
Contract mode uses scripted candidates and exact-place corpus fixtures, so it is not
model-quality or retrieval-quality evidence. Legacy fixtures retain their old fallback
inputs; use explicit v3 fixtures for final acceptance.

The evaluator wraps graph validation and revision knowledge/merge validation without
production hooks. `candidate_audit` stores pre/post-validation candidates and errors,
up to 8 stage observations per case and 30,000 characters per candidate/error field.
Oversized values include a safe preview, digest and truncation marker; skipped rounds
are counted. A revision attempt may produce both knowledge and merge observations.
Only structurally parsed candidates are retained; provider errors retain their type
without raw messages. Credentials are redacted before report writes using structured secret keys, explicit credential text and decoded JOSE headers; ordinary public source URLs and citation IDs are preserved. The wrappers
are scoped to one sequential evaluation; do not run parallel cases in the same process.

Chat usage preserves per-response usage with both usage-object and numeric-total coverage counts. The aggregate provider token count is null unless every attempted call reports a finite nonnegative numeric total; `known_token_subtotal` records the available subtotal separately.
Embedding usage is a separate aggregate of actual retriever statistics, with bounded
observations. Missing usage and unreported price remain unknown; never treat these as
complete billing totals. Reports fingerprint working-tree Python code and source
content/versions, case content, effective model/deadline configuration, and live index
manifests. The code digest covers backend source and evaluation Python files; it is
not a dependency lockfile or full repository attestation.

When `--output run.json` is set, each completed case writes `run.progress.json`
atomically; `--progress-output` overrides the location. Partial reports have
`completed_at: null`. Counts go to stderr, preserving final stdout JSON compatibility;
progress never prints questions, answers, credentials or raw exceptions. A pending
provider call is bounded by the configured timeout, not periodic heartbeats.

Generate pending factual review materials from a completed run using the existing CLI:

```bash
uv run python -m evals.travel_knowledge.run \
  --review-report evals/travel_knowledge/runs/your-run.json \
  --review-packet evals/travel_knowledge/runs/your-run-review
```

Alternatively append `--review-packet path/prefix` to an evaluation command. The packet
contains actual answers/candidates, question text, item/sentence claim prompts,
actual cited excerpts including citation purpose/target, unknowns, validation feedback, declared inputs, original snapshot, resolved revision scope, actual execution route
and empty reviewer/support fields. Claim splitting is intentionally incomplete:
humans must add missing atomic facts and judge each one against the excerpts. No
lexical score is converted into semantic support, and no 95% human-quality conclusion
is generated. A historical report without candidate observations keeps that gap.
`runs/2026-10-22-pending-human-review-dev.{json,md}` demonstrates this export using the
existing timeout300 development report, without another model call.

### 提示词追溯

新报告的 `prompt_tracking` 含 `manifest_format: 1`、安全的固定组合 `definitions`、按案例（知识对照和注入重试附带配置/轮次后缀）关联的 `observed_calls` 与实际 `execution_mode`。调用记录包含用途、固定指令摘要、知识开关、阶段、工具 Schema 摘要及调用序号；不含用户正文、检索正文或源码。原有模型、Git、源码、语料、索引和评分字段保持不变。

contract、captured、offline 或绕过模型客户端的 mock 只声明定义，实际调用记录为空，不能作为真实模型验收。已到达客户端边界的失败、取消及预算中止调用仍保留在收集列表；checkpoint 保存其已完成状态。旧报告缺字段或源码不可读时追溯为 unknown/unavailable，不补写历史。规划比较的 same/changed/unknown 独立于原有可比性；changed 不阻断质量比较，工具及知识差异单独展示，不能据此推断因果。

镜像需保留 `.py` 源码以生成固定身份；代码镜像发布/回滚同时切换提示词组合。生产 trace 仍受采样和保留期限制，本地契约验证不产生模型费用，也不代表生产验收。
