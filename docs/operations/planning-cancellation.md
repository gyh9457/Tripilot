# Planning cancellation verification and operation

## Behavior and guarantee

An explicit stop cancels the identified operation and all messages already waiting in that conversation. The page retains existing content and drafts, and gives no cancellation status or error message. Messages actively sent after stop wait for the old execution to exit. Navigation and closing a subscription do not request business cancellation.

`cancel_requested` still occupies capacity. `cancelled` means the execution and its cleanup have completed, or no executor owned the queued operation. Do not force an unconfirmed operation to a terminal state merely to clear capacity. Inspect operation ownership and prove the old executor has exited before reconciling it.

Cancellation closes local HTTP requests and prevents subsequent tool calls, retries, fallback and result publication. A disconnected HTTP request does **not** prove that a remote provider stopped computing or stopped billing. No supplier-side cancellation or billing guarantee is established by the local fake-service suite. Already admitted model usage remains consumed; a cancelled request with no returned token usage must remain unknown, not be recorded as zero cost.

## Reproducible verification

Run in a clean checkout without private `.env` files. Install the locked backend and frontend dependencies, Docker, and the repository's Playwright Chromium first. Both runners allocate unique loopback ports and temporary PostgreSQL/Redis containers; they refuse private environment files and use the guarded deterministic model/MCP supplier.

```sh
python3 scripts/verify-cancellation.py
python3 scripts/browser_e2e.py cancellation.spec.ts
```

The first command starts two independent API processes and one ARQ worker. Its assertions observe a real in-flight model HTTP disconnect within two seconds, cancellation through a different API process, unrelated-request isolation, queued cancellation, in-flight MCP tool HTTP disconnect and session closure, no later model retries, no late worker dispatch, terminal replay rejection, released capacity reuse, and preservation of an already completed result. It writes `test-results/cancellation/<run-id>/cancellation.json`, process logs, supplier journal and `summary.json`. A passed summary must also confirm owned-resource cleanup.

The second command builds and starts the real frontend. Browser assertions cover parsing and worker-generation stop, draft retention, silent loss of an actual cancellation response, cancelled queued-message text recovery across reload and another tab, continued conversation, cross-tab pending-message serialization across refresh, and navigation without implicit cancellation. Network routing restricts origins and substitutes only the external font stylesheet. The cancellation fault sends the real API request and discards only its response. Evidence and retained failure traces go under `frontend/test-results/browser-e2e/<run-id>/`.

The supplier journal's `start` and `end` events correlate by `call_id`; an `end` with `outcome=disconnected` demonstrates transport closure observed at the supplier. Model/MCP counters and database permit counts demonstrate resource release. A passing local suite must not be described as production-provider cancellation evidence. Provider credentials and production traffic are never used by these runners.

These commands are intended verification entrypoints. Their presence is not evidence that a run passed; use the generated summaries and actual command exit codes.

## Diagnostics and rollout

Operation diagnostics include `cancel_requested` and `cancelled` counts. `tripilot.planning.transitions` reports state transitions and `tripilot.planning.cancel_duration` reports the time between cancellation request and terminal confirmation. Correlate structured logs using `operation_id` and `run_id`; do not log message bodies, credentials or provider keys. A growing pending count or long confirmation duration requires inspecting the executor and external-call cleanup, even though the page remains quiet.

Deploy the API, ARQ worker and frontend from the same revision. Stop admission, drain or prove termination of old API execution and workers, apply the new migration, and then start the new processes. An old worker must not claim work while the API accepts cancellation states it does not understand.

Before rollback, stop admission and resolve every `cancel_requested` operation by confirmed cleanup or confirmed executor exit. Do not downgrade the database or run the old application against unresolved cancellation states. Preserve completed itinerary data and investigate unknown provider usage separately; cancellation does not refund an already consumed admission.

## Recorded local verification — 2026-10-16

`python3 scripts/verify-cancellation.py` completed successfully. Run `b76d464a3e44` records `result=passed` and `cleanup=true` in `test-results/cancellation/b76d464a3e44/summary.json`. Its `cancellation.json` contains all three passing scenario groups. The supplier journal records `disconnected` for the cancelled parse and worker-generation calls; the unrelated parse finishes successfully. The assertions enforce the two-second cancellation boundary, zero remaining permits, no new supplier starts after queued/running cancellation, successful capacity reuse, and terminal-result preservation. This evidence is from the isolated fake supplier, not a live provider. Browser verification remains a separate command and is not implied by this result.

## Implementation verification (2026-10-16)

The implemented backend passed 636 unit, integration and HTTP-flow tests (one existing conditional skip) against dedicated temporary PostgreSQL/Redis services. The frontend passed 257 tests; production build and TypeScript checking passed, and ESLint reported no errors (existing warnings remain).

The real-process cancellation run `test-results/cancellation/2e136f69b712/summary.json` passed with owned-resource cleanup. Its supplier journal verifies both model-request disconnects and a blocked MCP tool-request disconnect, session cleanup, no subsequent model call and capacity release. Existing concurrency verification `test-results/concurrency/f7096de4626c/summary.json` also passed with cleanup. These are local protocol-fake results, not remote-provider billing guarantees.

A supplemental backend static-type scan still reports existing SQLModel/SQLAlchemy annotation and dynamic-domain-field errors; it is not recorded as passing. New cancellation-task optional-value errors found during that scan were corrected and the affected 26 unit tests passed.

A routing regression was reproduced with a component remount before an asynchronous queue write completed. Same-tab durable-write notifications now refresh the mounted composer, and the dedicated real-browser navigation test passed in run `frontend/test-results/browser-e2e/f377c676080c/`.

The final complete browser run `frontend/test-results/browser-e2e/5d22b854172a/` passed all 12 tests (five cancellation/cross-tab scenarios and seven existing main-flow scenarios), including the navigation regression. Its runner confirmed owned-resource cleanup.
