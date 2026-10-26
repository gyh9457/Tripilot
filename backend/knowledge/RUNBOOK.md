# Official knowledge RAG operation

PostgreSQL must provide pgvector 0.8.2 for PostgreSQL 16. Development and CI images
are pinned to `pgvector/pgvector:0.8.2-pg16`. Run Alembic upgrade before enabling
retrieval; a missing server extension fails migration explicitly. Migration rollback
retains knowledge snapshots and the shared vector extension for historical references.

Set `KNOWLEDGE_ENABLED=true` and configure the independent embedding provider using
`EMBEDDING_PROVIDER`, `EMBEDDING_BASE_URL`, `EMBEDDING_API_KEY`, `EMBEDDING_MODEL`,
`EMBEDDING_DIMENSIONS`, and `EMBEDDING_INDEX_VERSION`. The selected Chinese model is
`qwen3.7-text-embedding-flash`, 1024 dimensions, with an OpenAI-compatible embedding endpoint. This is
a configured deployment target, **not a live-provider verification claim**. No live
embedding quality benchmark has been run. Verify the selected endpoint supports the
model and requested dimension before production enablement. Chat credentials are not reused.
The official [model API documentation](https://help.aliyun.com/en/model-studio/text-embedding-synchronous-api)
lists 1024 (default), 768, 512 and 256 dimensions for this Flash model; this project keeps
1024. `EMBEDDING_PROVIDER=openai` selects the OpenAI-compatible protocol, not OpenAI as
the model vendor. Configure `EMBEDDING_BASE_URL` for your Alibaba Cloud Model Studio
region/workspace and put its key in `EMBEDDING_API_KEY`. No region is assumed here.
Switching from any previous model requires reimporting all sources under the new
`qwen3.7-text-embedding-flash-1024-v1` index version; do not reuse old-model vectors.

From `backend/`, import the reviewed excerpt snapshots explicitly:

```sh
uv run python -m src.infrastructure.knowledge.importer knowledge/xiamen/sources/*.json
```

Only reviewed records in the audited exact URL/publisher/place allowlist are accepted.
The initial small excerpts stay in one complete evidence unit, preserving conditions
and exceptions together. Import checks content hashes and index versions, generates
and validates vectors before opening the publication transaction, then atomically
sets separate retrieval intervals for source replacement. Future-effective rules do not
remove currently applicable rules; original effective dates remain unchanged. Authoritative
metadata changes create a new version even when the text is unchanged, reusing compatible
text-hash vectors. Failed embedding leaves old sources active.
Old snapshots and chunks are retained. Source replacement uses an advisory transaction
lock. Unknown official dates remain null; capture dates never become official dates.

Online query embeddings acquire the existing shared model permit and consume one
existing model quota per actual provider request. Offline imports have separate
`admin_import` usage logs and do not spend a user's quota. Both log provider token
usage when available. Each request has a 15-second default whole-operation timeout,
zero automatic retries, one concurrent request per client, a configured batch bound,
and a 12000-character input bound. Each planning retriever reuses up to64 query vectors;
failed requests are never cached. Model/dimension changes require a fresh index version
and full import before switching the configured retrieval index. No mixed vector spaces
are queried.

Retrieval scopes both paths by city, exact reviewed attraction alias, completed source and its retrieval interval,
model, dimensions, index version, and inclusive effective dates. Without an explicit
visit date the current Asia/Shanghai date excludes expired/future rules. Unknown
effective dates stay explicitly unknown. Keyword indexing uses jieba0.42.1 segmentation
and PostgreSQL `simple` text search; vector ranking uses exact cosine distance without
an approximate index. Each path returns at most20 candidates; RRF k=60 fuses rankings,
with citation ID providing stable ties; final Top-K=5. A provider failure returns actual
keyword evidence labeled `keyword_fallback`; admission/quota failures and cancellation
propagate. Scores are ranking values and never answer confidence.

Run isolated database checks with a dedicated disposable database, never development data:

```sh
KNOWLEDGE_DATABASE_URL=postgresql+asyncpg://tripilot:tripilot@127.0.0.1:6544/tripilot_test \
uv run pytest tests/integration/test_travel_knowledge.py
```

These checks use real PostgreSQL/pgvector and explicit synthetic embeddings; they do
not measure live model quality. Frozen semantic evaluation remains pending human review.

For deferred retrieval comparisons, `retrieve(..., strategy="keyword"|"vector"|"hybrid")`
selects the actual path; production defaults to hybrid. Keyword makes no embedding call.
Vector-provider failure returns no keyword evidence and records `vector_unavailable`.
`last_retrieval_stats` records mode even for empty results, candidate counts, cache hits,
embedding-client calls (`embedding_requests`), actual provider attempts (`provider_requests`,
null for injected clients lacking counters), and provider token usage when returned.
Provider cost remains null for actual calls without verified pricing; no-call paths cost0.
