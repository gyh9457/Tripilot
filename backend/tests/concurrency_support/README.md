# Deterministic supplier protocol

Run from `backend/` with `python -m tests.concurrency_support.fake_services`.
Set the allocated loopback port in `E2E_FAKE_PORT`, exact permitted resource ports
in `E2E_ALLOWED_PORTS`, and the run-local diagnostic directory in `E2E_RESULTS_DIR`.
The normal API and Worker can use the existing test-only
`tests.browser_support.bootstrap api|worker` entry points with their validated
run-local environment. This changes supplier URLs and guards network access;
application handlers, model SDK calls, MCP sessions, and Worker execution stay real.

The concurrency supplier uses stateful MCP and disables the browser's generation
gate. The browser supplier keeps its existing defaults. No production endpoint or
configuration enables these controls.

## Controls

`POST /control/reset {"scenario":"success"}` clears calls, counters, journal and
operation settings. `failure` retains the browser's deterministic generation
failure. Protocol violations survive reset, so a later successful scenario cannot
hide earlier invalid requests. Reset and configure return 409 while any call or
observed MCP session remains active.

`POST /control/configure` replaces all operation controls, for example:

```json
{"operations":{"llm.requirement_incomplete":{"block":true},"mcp.tools/call":{"delay_seconds":0.1,"outcome":"success"}}}
```

Allowed operations:

- `llm.requirement_incomplete`, `llm.requirement_dates`, `llm.requirement_confirm`
- `llm.generation_tools`, `llm.generation_plan`, `llm.generation_fallback`
- `mcp.initialize`, `mcp.notifications/initialized`, `mcp.notifications/cancelled`,
  `mcp.tools/list`, `mcp.tools/call`, `mcp.ping`

Each control accepts `delay_seconds` (default 0), `block` (default false),
`outcome` (`success`, `http500`, `timeout`; default success), and
`timeout_seconds` (default 300, supplier watchdog). Delay is applied before the
response and an optional barrier also waits for release. A timeout outcome hangs
until the application's own client deadline closes the connection; explicit
release or the watchdog yields HTTP 504, never success. Injected HTTP failures do
not count as protocol violations.

`POST /control/release {"operations":["llm.requirement_incomplete"]}` releases
selected barriers; an omitted body releases all barriers and the legacy browser
gate. Unknown controls/operations fail validation.

`GET /control/concurrency` returns `counters`, `journal` and configured
`operations`. Every counter has `current` and `peak`. Groups are `llm`, `mcp`
(POST protocol requests), and `mcp_sessions`; each named operation also has its
own counter. `mcp.session` counts initializing and observed live sessions. A
successful initialization transfers its token to the SDK session header; DELETE
or an observed long-lived GET disconnect closes it. This measures observed client
transport lifetime, not server SDK registry garbage collection or DB permits.
Successful GET reconnection with the same SDK session ID restores the observed
session count and keeps reset/configure refused until that transport ends.

Journal entries contain `call_id`, `operation`, `group`, `event` (`start`/`end`),
and monotonic `time`; end entries also contain `outcome`. Poll current counters
under a total deadline to establish a barrier before asserting capacity. All
request counters decrement in `finally`, including cancellation/disconnect.

`GET /control/records` retains the browser protocol records and persistent
violations. Diagnostics are saved as `fake-records.json` and
`fake-concurrency.json`. The verifier must fail on nonempty violations or the
guard's `network-violations.jsonl`, even if application fallback succeeds.

## Accepted fixtures

The three dialogue turns remain `想去厦门玩两天，两人同行，喜欢文化`,
`2099-05-01 到 2099-05-02`, and `没问题，开始安排吧`. The exact legacy initial
parse wrapper is recognized. Direct create uses 厦门/中国, dates
2099-05-01..2099-05-02, interests `["文化"]`, budget `medium`, pace `moderate`.
Tool schema, tool result correlation and the fixed POI result remain strict.
Unknown cities, dates, turns, tool names, arguments or protocol envelopes fail
and persist a violation. Multiple users may reuse these deterministic inputs;
the supplier does not depend on request ordering.

A configured `mcp.initialize` or `mcp.tools/list` HTTP500/timeout permits the
exact fixed trip's tool-free model fallback only after the actual MCP request's
start is observed in the journal. Client deadlines may trigger this recovery
before the supplier asynchronously observes disconnect and records the end.
It returns the fixed plan and uses the controllable
`llm.generation_fallback` stage, so degradation remains measurable against L.
Configuring a fault without observing the MCP request does not permit fallback.
Unknown fallback inputs still persist protocol violations.
Client-deadline cancellation notifications use the real MCP SDK envelope and must
reference a request ID/session observed in this scenario; unknown correlations
persist a violation. Known correlations remain valid after asynchronous request
closure, since a legitimate cancellation notification may arrive later.
