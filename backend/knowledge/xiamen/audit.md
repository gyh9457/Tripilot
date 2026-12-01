# Official source audit — 2026-10-20

These five source files contain **agent-verified official-domain indexed excerpts**, not a
full HTTP mirror and not a human semantic review. `snapshots/*.txt` preserves the exact
curated extract used by ingestion. Text is normalized for whitespace; omitted surrounding
text is not represented as captured. The source-file `version` is SHA-256 of captured text; runtime importer citation versions
are derived from authoritative metadata plus text so corrected rule metadata gets a new identity. `retrieved_at`
is the audit completion timestamp, not an invented publication date. Unknown publication
dates remain JSON null. No current availability, weather, reservations or prices inferred.

| Source | Authority / observed evidence | Limits |
|---|---|---|
| botanical-succulents | xiamenbg.com operator article, title and body verified in search index | Date not displayed; historic walking/shuttle estimates, not current schedules or fares |
| museum-main-hours | xmmuseum.com operator homepage, main-branch hours/free entry/address | Publication unknown; Monday and 除夕 closures coexist with holiday extended hours; no Monday-holiday exception inferred |
| shuzhuang-guide | glyylq.cn/article.php?id=157, operator, displayed 2025-10-08 | Summer 18:00 vs adjustment notice 17:30 unresolved; do not silently choose summer rule |
| shuzhuang-hours-notice | glyylq.cn/article.php?id=1265, operator, displayed 2025-10-08, effective 2025-10-09 | No explicit expiry, not a guarantee for future holidays |
| hulishan-study-route | wlj.xm.gov.cn official cultural tourism bureau, displayed 2024-08-14 | Historical study route only; no entry rules, fare, operating hours or show guarantees |

Operator authority for glyylq.cn is independently corroborated by official Gulangyu
committee competition notice:
https://gly.xm.gov.cn/zwgk/tzgg/202411/t20241128_2903571.htm (links the operator website)
and https://www.glyylq.cn/scenic_org.php (public institution under scenic-area committee).

Direct opens attempted for xiamenbg.com and xmmuseum.com failed (502/timeout),
xmhlspt.com timed out; gly.cn was inaccessible and is **not** used as operator authority.
The official indexed records were subsequently inspected via web search. Third-party
travel guides and old English investment guide hours were rejected as operational facts.
The current Hulishan official notice on social media was not independently authenticated,
so is not included. Procurement staffing/cleaning shifts are not opening hours.

`paragraph_facts` annotates the corresponding 1-based source paragraph for audit.
Current importer retains the complete small source as one rule unit, so document-level
`facts` travels with all supporting conditions and exceptions together. Shuzhuang facts
carry `conflict:true`; these times must not silently become an unconditional rule.
Re-fetch and inspect current operator notices before treating volatile rules as current.

## Source refresh — 2026-10-21

The current inventory has **eight** source records. Three new Botanical Garden rule units
were verified from directly readable operator pages, while the museum source remains an
indexed excerpt. No holdout cases or expected answers were read to choose these sources.
`reviewed_by:agent` continues to mean source transcription/provenance review, not human
semantic acceptance. No automatic full-route accessibility conclusion is added.

| Source ID | Primary URL / capture | Supported facts and limits |
|---|---|---|
| botanical-visit-rules | https://www.xiamenbg.cn/Home/yyzn2 — direct parsed operator page | Explicit seasonal hours: May 1–October 7 06:30–18:00; October 8–April 30 06:30–17:30. West/south gates recommended; other gates are distant. Admission rules preserved. No last-entry time or route-wide wheelchair fact is invented. |
| botanical-rainforest-mist | Same current Chinese operator page — selected complete facility schedule | Seasonal mist operation windows, distinct from garden admission hours. It does not guarantee temporary equipment availability or weather suitability. |
| botanical-ticket-guide | https://www.xiamenbg.cn/Dp/gpzn — direct parsed operator page | Standard admission CNY30/person/visit, selected CNY15 and free categories, physical valid identity requirement, on-site and official mini-program buying methods. This is a selected factual excerpt, not an exhaustive list of every concession. Buying options do not prove mandatory advance reservation. |
| museum-main-hours | https://www.xmmuseum.com/ — canonical-root indexed main-branch paragraph, origin timed out | Root explicitly says “逢周一及除夕闭馆”; `closed_lunar_holidays:["new_year_eve"]` now encodes that exact main-branch statement. The older https://www.xmmuseum.com/index.htm index lists Monday only; it does not say New Year's Eve is open. No Monday-holiday exception is borrowed from the other branches. Publication/effective date remains unknown. |
| shuzhuang-guide / shuzhuang-hours-notice | https://www.glyylq.cn/article.php?id=157 and https://www.glyylq.cn/article.php?id=1265 — both directly readable | Both pages still display 2025-10-08. The guide still has June–September close18:00; the adjustment still says from2025-10-09 close17:30 without expiry. Coexistence is verified; summer/current applicability is not silently settled by fetch time. |

The Botanical Garden `.cn` pages identify the publisher as 厦门市园林植物园 and link
operator booking services under xiamenbg.cn / xiamenbg.com; page navigation and unrelated
content are omitted from the curated snapshots. The old foreign-language pages have
less-specific all-year hours and different summer mist schedules. This refresh uses the
current Chinese operator guide with explicit seasons; it does not merge those pages into
one unconditional schedule. Neither new operator page displays an official publication
or effective date; both remain null. File versions continue to hash the selected text;
the importer hashes text plus authoritative metadata for immutable citation identity.

### Hulishan and accessibility gaps remain explicit

Attempts to open https://www.xmhlspt.com/, its HTTP variant, bare-host HTTPS and
https://www.xmhlspt.com/EN/home.aspx failed or timed out again. A search-index candidate
for https://weibo.com/2/detail/5353246824072638 mentions a 2026-10-12 night-tour adjustment,
but the origin returned404 and independent operator-account authentication was not
available. It was **not** admitted. Third-party travel/booking pages give mutually
inconsistent daily hours and seasonal boundaries; none is promoted to official evidence.
The historic cultural-tourism-bureau study route remains the sole Hulishan record. Current
admission hours, reservation/ticket rules and night-tour status remain unanswered until an
authenticated current operator notice can be obtained.

The new pages provide no route-specific complete wheelchair-accessibility evidence.
Concession eligibility, normal walking/transport estimates, an entrance or a facility
cannot establish a fully accessible visit. No absence of accessibility facilities is
asserted merely because a page does not discuss them.

### Frozen eight-source inventory

The eight source files were frozen for import at 2026-10-21T07:56:32Z. Exact per-file
SHA-256, text SHA-256 and importer runtime versions are recorded in
`snapshots/source-freeze-2026-10-21.json`. Aggregate source-file digest (same sorted-byte
algorithm as the evaluation runner):
`b535a6b530058283a7ec2b01a5faa67e17adc764163a08c69d948e32696fce5d`.
All eight passed `prepare_source`, audited URL/publisher/place provenance validation,
text-version validation and snapshot text-presence validation locally, without invoking
embedding or chat services. The two legacy snapshots retain their provenance header;
their selected source text is preserved exactly after that header.

The Shuzhuang guide's explicit summer boundary is June1–September30; machine-readable
`start_month_day/end_month_day` preserves it without resolving the adjustment conflict.
The dev-only annotation impact is documented in `dev-groundtruth-delta-2026-10-21.md`.
In particular, knowledge-025's old absent-ticket evidence is stale after adding the
operator ticket guide. Frozen cases are unchanged; old score is not refreshed semantic
acceptance. Human source and case review remains pending.

## Shuzhuang Garden one-day closure — 2026-12-03

The [operator notice](https://www.glyylq.cn/article.php?id=1328), published on
2026-11-30, sets a 16:00 closure on December 3, 2026 and says normal operations
resume the next day. The new source sets both validity dates to 2026-12-03 so its
closing time is used only for visits on that day. The imported excerpt covers
Shuzhuang Garden.
