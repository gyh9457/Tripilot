# Fixed Xiamen API / ARQ acceptance

This is the Task 4 controller entry point, not a general evaluation framework. Default invocation is offline and performs no config, database, Redis, HTTP, model or MCP operations:

```sh
cd backend
.venv/bin/python -m evals.travel_knowledge.api_acceptance
```

`--execute` is paid and belongs to the controller **after review and final freeze**. This implementation has not executed that lane. Runtime prerequisites: shared existing development PostgreSQL, exactly one configured active evaluation admin, current corpus/index, a fresh task-owned Redis instance, and original backend dependencies from the current lock. `--preflight` is explicit read-only SQL/private Redis checking, never a paid turn. Use a different output directory for preflight and execution. No login, logout, password, account activation, session revocation, quota reset or global maintenance calls are made.

The fixed future dates are 2026-10-27/28. The one-day closure case uses Monday 2026-10-26 and the public corpus `knowledge/xiamen/sources/museum-main-hours.json`. No holdout is read. The first input names all four required attractions and explicitly confirms generation. At most one confirmation follows. Subsequent steps are full reorder, partial edit of a period selected from actual saved items, fresh-client reads/history, two explanatory turns, two hard-constraint clarifications, and one interrupted partial run. There is no automatic failure retry or retry-until-pass loop. Maximum nine paid turns; a failed initial publication stops all dependent scenarios.

The process-only overrides are `KNOWLEDGE_ENABLED=true`, model 300s, parse 350s, job 900s, independent API/Worker owner IDs, private Redis and readiness path. Maintenance `scan_once` becomes a no-op **before** original app lifespan / original full `WorkerSettings` startup. Only the Amap `open_session` boundary is fixed to unavailable, including cover lookup; this lane is `fixed_unavailable`, not real map quality. The original knowledge setting (including false/default) and effective true are recorded; the source `.env` is untouched. Production HTTP signature/active/token-version checks, actor, rate limiter, daily/global quota, SQL capacity, planner/retriever, queue, Worker, cancellation and publication remain original. Supplier observation wrappers only write sanitized start/result/usage records. An additional acceptance-only admission gate described below runs before each unchanged normal quota charge; it never supplies responses, resets counters or bypasses normal admission. API adds a task identity response header, checked without credentials before minting/sending the in-memory 15-minute access token to literal loopback. No password/refresh/browser-cookie/TLS/shared-Redis-window coverage is claimed.

The request budget is 96 normal quota-consumed calls, not a dollar cap. API and Worker share `call-budget.json`, initialized before either child starts. A nonblocking file lock serializes a fsynced slot reservation before every invocation of the **original** `ModelQuota.consume`; account checks and shared SQL quota charging still execute unchanged. No slot is refunded when SQL quota refuses, the provider fails, or a task is cancelled. Missing/corrupt/locked/foreign/expired state fails closed with a `ModelAdmissionError` so parser/planner fallbacks cannot bypass the stop. The 97th invocation cannot reach normal quota or supplier. The ledger verifies the run, admin and preallocated operation, UTC day and task deadline. Supplier/SQL totals and ledger totals remain separately reported; slots can exceed actual charges.

Turn-start reservations also conservatively check shared user/global deltas and remaining normal quotas. For the requested two-day/four-attraction shape, initial/confirmation/full reserve 19 (parse 1 + preflight embeddings 8 + Worker embeddings 8 + chats 2); partial/interrupted partial reserve 8 (parse 1 + embeddings 4 + chats up to 3); saved explanation reserves 1; current explanation reserves 1 plus all persisted item names; closure/accessibility cases reserve 8/19, including mistaken generation. Failed embeddings are **not cached**, so each name/date can charge. These are expected-shape reservations, not a bound on arbitrary model-extracted fields: the shared per-call gate enforces the absolute 96 limit even if the parser broadens dates/names. Nine turns is a maximum, not a promise that the entire sequence fits. If reservations or the per-call gate exhaust the budget, remaining scenarios stay NOT_COVERED and the run does not pass. Competitor usage is counted conservatively, never subtracted. Prices remain unknown. No configuration raises normal quota or concurrency.

The wall budget is 90 minutes with 180s cleanup reserve and 1850s per-step reserve (350 parse + 600 queue + 900 job). This conservative start rule can leave later scenarios NOT_COVERED; it never silently extends the run. Redis connect/socket timeouts are 3s, each complete Redis operation group has a 5s deadline, Redis/resource close has a separate 2s deadline, and whole readiness is bounded at 90s (plus at most 2s Redis close). Failed startup or shutdown retains the durable failure report and each actually started child's state; a failed termination is recorded without hard-killing it.

## Controller commands after runtime restoration and review

First run the isolated protocol test, never with development DSNs. It fakes only supplier output/map transport, leaves `external_call_guard` active, uses real API/JWT/SQL quota and real ARQ, and guards the exact disposable database **before** schema create/drop. Without explicit test URLs it skips. Host proxy variables are cleared only in this supplier-faked fixture. The protocol currently reports one upstream ARQ `redis.close` deprecation warning. It does not fall back to shared ports.

```sh
cd /path/to/Tripilot/backend
DATABASE_URL_TEST='postgresql+asyncpg://tripilot:tripilot@127.0.0.1:26544/tripilot_test' \
REDIS_URL_TEST='redis://127.0.0.1:26380/15' \
.venv/bin/python -m pytest tests/integration/test_api_acceptance_protocol.py -q
```

Then freeze source/corpus/index and build the current backend image. The container stays alive independently of the harness, so a blocked cleanup does not kill live children when the CLI exits. No API or Redis port is exposed externally; API listens on container loopback. The approved `.env` is mounted read-only, never copied into output. Only the database host is translated to `host.docker.internal`; database name, user, password, shared quotas and other settings stay from the original file. No full Docker environment inspection is needed.

```sh
set -e
cd /path/to/Tripilot/backend
TASK4_TAG="tripilot-accept-$(date +%s)"
TASK4_IMAGE="$TASK4_TAG:locked"
TASK4_NET="$TASK4_TAG-net"
TASK4_REDIS="$TASK4_TAG-redis"
TASK4_RUNTIME="$TASK4_TAG-runtime"
TASK4_OUTPUT="$PWD/evals/travel_knowledge/runs/$TASK4_TAG"
mkdir -p "$TASK4_OUTPUT"
docker build -t "$TASK4_IMAGE" .
docker network create --label "tripilot.acceptance=$TASK4_TAG" "$TASK4_NET"
docker run -d --name "$TASK4_REDIS" --label "tripilot.acceptance=$TASK4_TAG" \
  --network "$TASK4_NET" redis:7-alpine redis-server --save '' --appendonly no
TASK4_REDIS_ID=$(docker inspect --format '{{.Id}}' "$TASK4_REDIS")
TASK4_REDIS_RUN_ID=$(docker exec "$TASK4_REDIS" redis-cli INFO server | sed -n 's/^run_id://p' | tr -d '\r')
docker run -d --name "$TASK4_RUNTIME" --label "tripilot.acceptance=$TASK4_TAG" \
  --network "$TASK4_NET" --user "$(id -u):$(id -g)" \
  -e ACCEPTANCE_DATABASE_HOST=host.docker.internal \
  --mount "type=bind,src=/path/to/Tripilot/backend/.env,dst=/app/.env,readonly" \
  --mount "type=bind,src=$PWD/src,dst=/app/src,readonly" \
  --mount "type=bind,src=$PWD/evals/travel_knowledge,dst=/app/evals/travel_knowledge,readonly" \
  --mount "type=bind,src=$PWD/knowledge,dst=/app/knowledge,readonly" \
  --mount "type=bind,src=$PWD/uv.lock,dst=/app/uv.lock,readonly" \
  --mount "type=bind,src=$TASK4_OUTPUT,dst=/out" \
  "$TASK4_IMAGE" sleep infinity
TASK4_RUNTIME_ID=$(docker inspect --format '{{.Id}}' "$TASK4_RUNTIME")
# Non-secret, exact resource identity record BEFORE any acceptance HTTP.
.venv/bin/python - "$TASK4_OUTPUT/resources.json" "$TASK4_TAG" "$TASK4_REDIS_ID" "$TASK4_REDIS_RUN_ID" "$TASK4_RUNTIME_ID" <<'PY'
import json, sys
from pathlib import Path
Path(sys.argv[1]).write_text(json.dumps(dict(zip(
    ['label', 'redis_container_id', 'redis_server_run_id', 'runtime_container_id'], sys.argv[2:])), indent=2))
PY
docker exec "$TASK4_RUNTIME" python -c 'import lunar_python, arq, httpx, asyncpg; print("locked runtime imports available")'
docker exec "$TASK4_RUNTIME" python -m evals.travel_knowledge.api_acceptance \
  --preflight --env-file /app/.env --output /out/preflight \
  --redis-url "redis://$TASK4_REDIS:6379/0" --redis-run-id "$TASK4_REDIS_RUN_ID"
# PAID: only after the controller approves the preflight and freeze.
docker exec "$TASK4_RUNTIME" python -m evals.travel_knowledge.api_acceptance \
  --execute --env-file /app/.env --output /out/execute \
  --redis-url "redis://$TASK4_REDIS:6379/0" --redis-run-id "$TASK4_REDIS_RUN_ID"
```

The harness creates its atomic manifest before HTTP writes and records conversation/message/operation IDs before each request. It recovers lost responses by those exact operation IDs, verifies admin/conversation/trip/run ownership, then admits derived IDs to its whitelist. It does not scan other conversations, consume another Redis queue, expire/reconcile all owners, reset counters or delete Redis keys globally. Each published version is fetched over HTTP and matched to operation/run/current pointers, predecessor/sequence and saved evidence. Actual schedule changes, protected items/days, citations, unknowns, historical hashes, explanation non-mutation, version count, provider success, vector/hybrid evidence and matching SSE terminal events are asserted. For partial edits the day/period/target/protected IDs are independently derived from the requested period and frozen saved intervals, then compared with the returned scope; protected-content assertions use the independently derived set. A server-broadened scope fails before it can exempt another period. Semantic interpretation still needs human review; automatic checks do not certify 95% semantic accuracy.

Interruption waits for an observed pending **Worker** supplier call and a live model permit, then signals only the recorded Worker PID/owner. The bootstrap maps SIGUSR1 to original `worker.handle_sig`, which permits normal CancelledError/finally, `finish_run` and permit release. Parser-only or already-finished supplier calls do not qualify. A durable sent-signal receipt must match that same operation/run, owned Worker PID/owner, pending supplier observation and model permit. A natural timeout or another interruption without this receipt fails. The result must be interrupted/timed_out with unchanged v3 and history. A publication race is failure/not-covered, never relabeled validation failure or rolled back. This says nothing about full-generation failure or hard-killed owner recovery. A supplier-start observation proves entry into the real supplier client boundary, not remote receipt of a chat request; the interrupted call may be embedding.

## Recovery and resource disposal

Normal shutdown occurs only after every manifest operation is terminal and its permits are gone. `cancel_requested` alone is not drained. A started request with no completed HTTP response and no visible SQL operation is `request_outcome_unknown`; it also prevents shutdown rather than assuming the request was never admitted. Default audit objects remain in the business database. If cleanup is blocked, `manifest.json` records exact residual operation/run/owner/permit IDs and the CLI leaves the owned API/Worker alive. Keep the runtime container running. To retry only normal cancel/settlement against the same bootstrap API:

```sh
docker exec "$TASK4_RUNTIME" python -m evals.travel_knowledge.api_acceptance \
  --cleanup --env-file /app/.env --output /out/execute \
  --redis-url "redis://$TASK4_REDIS:6379/0" --redis-run-id "$TASK4_REDIS_RUN_ID"
```

`--cleanup` does not issue paid turns, scan global operations, restart dead Workers, change token versions or fake terminal states. If owner death prevents normal drain, preserve the manifest, report BLOCKED and have the controller handle that separate recovery decision. Do not destroy Redis/container or hard-kill workers to make the report pass.

Only after inspecting `cleanup.safe_to_stop=true`, no remaining permits, and the recorded process exit state (or safely stopping the now-idle owned runtime) may the controller destroy these exact resources. Check IDs and labels, not just a reused name:

```sh
set -e
# Must exit successfully BEFORE stopping either owned container.
.venv/bin/python - "$TASK4_OUTPUT/execute/manifest.json" <<'PY'
import json, sys
m = json.load(open(sys.argv[1]))
assert m['cleanup']['safe_to_stop'] and not m['cleanup']['remaining']
PY
test "$(docker inspect --format '{{.Id}}' "$TASK4_RUNTIME")" = "$TASK4_RUNTIME_ID"
test "$(docker inspect --format '{{.Id}}' "$TASK4_REDIS")" = "$TASK4_REDIS_ID"
test "$(docker inspect --format '{{index .Config.Labels "tripilot.acceptance"}}' "$TASK4_RUNTIME")" = "$TASK4_TAG"
test "$(docker inspect --format '{{index .Config.Labels "tripilot.acceptance"}}' "$TASK4_REDIS")" = "$TASK4_TAG"
docker stop --time 35 "$TASK4_RUNTIME_ID"
docker stop --time 10 "$TASK4_REDIS_ID"
docker rm "$TASK4_RUNTIME_ID" "$TASK4_REDIS_ID"
docker network rm "$TASK4_NET"
```

Run command blocks in a shell with `set -e` so failed ownership/drain checks stop disposal. There is intentionally no automatic business soft-delete option: retain run/version/evidence audit records by default. No account logout is performed. The controller's separate successful real MCP connectivity report remains `runs/2026-10-22-real-amap-connectivity.json`; this CLI does not repeat it or conflate it with fixed-map itinerary quality.
