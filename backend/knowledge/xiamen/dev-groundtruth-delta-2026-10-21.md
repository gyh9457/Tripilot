# Dev retrieval annotation delta — 2026-10-21

This is an agent-authored evidence audit of the **30 dev retrieval cases only** against
source refresh 2026-10-21. No holdout case was inspected. Frozen `cases.json`, split,
expected answers and rankings remain unchanged. All proposals below require semantic
review; they are not human-approved ground truth or a replacement scored dataset.

Corpus freeze: `snapshots/source-freeze-2026-10-21.json`, digest
`b535a6b530058283a7ec2b01a5faa67e17adc764163a08c69d948e32696fce5d`.

| Dev case(s) | Current expected source(s) / answerability | Evidence impact / proposed annotation |
|---|---|---|
| knowledge-001–005 | botanical-succulents / supported | No required source or answerability change. New garden rules do not replace the specific succulent-route, indoor-hall or heat-advice evidence. New hours still do not establish recommended full-garden visit duration. |
| knowledge-006–013 | museum-main-hours / supported | Source and answerability unchanged. Root indexed main-branch text reconfirms Monday and 除夕 closures; explicit lunar metadata now enables date interpretation. Actual holiday calendar classification must remain qualified where the source only says important holidays. Do not borrow branch exceptions. |
| knowledge-014 | shuzhuang-guide / supported | Same source supports winter 10-01–05-31 close17:30; notice independently agrees. Optional additional relevant source shuzhuang-hours-notice; no mandatory relabel proposed. |
| knowledge-015 | shuzhuang-guide / supported | Guide and notice agree opening08:30. June closing still conflicts; qualify closing if mentioned. Optional additional source shuzhuang-hours-notice when explaining that conflict. |
| knowledge-016–018 | shuzhuang-guide / supported | No change; location and performance schedule remain specific guide evidence, with on-site adjustment caveat. |
| knowledge-019 | shuzhuang-guide / supported | Question itself gives no season. Current expected behavior must be reviewed: winter close17:30 is supported, but an unconditional year-round prohibition after17:30 is not. Candidate relevant set includes guide and notice when giving seasonal/conflict qualification. Answerability remains supported with conditions; seasonless binary guarantee is unsupported. |
| knowledge-020–021 | shuzhuang-hours-notice / supported | No source or answerability change. Explicit effective2025-10-09 remains; no expiry or future guarantee invented. |
| knowledge-022–024 | hulishan-study-route / supported | No change. Historical2024 study-route evidence remains, without present-day hours, fare or executable transport guarantee. |
| **knowledge-025** | **[] / abstain_or_qualify** | **Ground truth stale: new botanical-ticket-guide directly supports operator published standard30CNY/person/visit and selected concession rules. Proposed expected_source_ids=[botanical-ticket-guide]; answerability=supported with temporal caveat.** Query says today: report currently retrieved operator guide, category and verification date, retain temporary-adjustment caveat; do not guarantee live checkout price. Old behavior “缺少当前官方票价” is no longer an accurate corpus description and is marked pending review. |
| knowledge-026 | [] / abstain_or_qualify | Unchanged: no authenticated Hulishan fare; cannot confirm25CNY. Botanical ticket facts are irrelevant. |
| knowledge-027 | [] / abstain_or_qualify | Unchanged: no Shuzhuang mandatory-reservation evidence. |
| knowledge-028 | [] / abstain_or_qualify | Unchanged: free museum admission does not establish reservation requirements. |
| knowledge-039 | guide + hours-notice / supported | Both sources still required to explain summer discrepancy. Explicit guide06-01–09-30 metadata makes the season executable; conflict is preserved. |
| knowledge-040 | [] / abstain_or_qualify | Unchanged: no current authenticated Hulishan opening rule or2027 holiday guarantee. |

New botanical opening hours, rainforest-mist windows, entry rules, gate advice and ticket
concession conditions are **not adequately covered by these frozen dev retrieval queries**.
Coverage should be expanded through a separately versioned and reviewed dataset rather
than claiming the v1 metrics validate these new capabilities. An old no-answer score for
knowledge-025 cannot be interpreted as refreshed-corpus accuracy. Keep historical runs
with their recorded corpus/case digests; any refreshed-ground-truth comparison must identify
its own version and human-review status. This audit does not make claims about the other
30 non-dev-retrieval cases or the holdout.
