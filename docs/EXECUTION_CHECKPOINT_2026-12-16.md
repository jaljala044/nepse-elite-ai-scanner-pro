# NEPSE execution checkpoint — 2026-12-16

This addendum supersedes the operational status in the 2026-12-14 checkpoint without rewriting that historical record. All status statements below refer to exact PR heads and hosted workflow evidence checked on 2026-12-16.

## Completed integration

| Work | Result | Evidence |
|---|---|---|
| PR #658 — drawing persistence regression | Merged to main | `85a463a625272bf8fb547525322785d0e0e902f0`; frontend build, backend tests and staging acceptance passed |
| PR #659 — seven-publisher news section | Merged to Phase 8 integration branch | `42a1122442f9982d4bb37b776d0ff1e845425c09`; all 7 required workflows passed |
| PR #648 | Closed as superseded | Complete feature carried by #659; original outdated branch not merged |
| PR #655 | Closed as superseded | Useful drawing-test work carried by #658 |

## Active replacement chain for the next regression batch

| Replacement PR | Original | Scope | Exact-head workflow state at checkpoint |
|---|---:|---|---|
| #660 | #645 | Full 127-session sector membership validity window, retaining publication-before-cutoff checks | 5/5 PASS; mergeable; draft |
| #661 | #637 | Wyckoff/Minervini boundary test suite on current main | 5/5 PASS; mergeable; draft |
| #662 | #638 | Relative-strength, sector and liquidity boundary tests, stacked on #661 | 5/5 PASS; mergeable; draft |
| #663 | #639 | Broker-footprint/VSA corrections, stacked on #662 | Backend, contract, evidence audit and Docker PASS; staging running |
| #664 | #640 | SMC/failed-breakout research-only lifecycle and boundary suite, stacked on #663 | Backend and evidence audit running; staging queued |

These are draft replacements, not merged work. Keep the original PRs open until each replacement passes exact-head CI, receives independent review and is merged in dependency order. SMC and failed-breakout outputs remain research-only and cannot authorize a trade.

## Other selected open work

- **#643 / Issue #635 — evidence-bound BUY qualification:** current core head `711fb6f91dee21cc336f8b68cff8b959e660e914`; eight hosted workflows pass. Still draft. Actual authenticated canonical-security/evidence-store/named-gate adapters, endpoint adversarial tests, independent security acceptance and nonzero canonical reviewed-row coverage remain outstanding. The generic provisional/review-required evidence store must not authorize BUY. Production HOLD.
- **#644 — boolean OHLCV and per-symbol failure containment:** original head's five hosted workflows pass, but its branch is one commit behind its stacked #640 base and GitHub reports it unmergeable. It requires a current-base replacement/rebase and exact-head CI. No merge.
- **#636 / #629 — chart indicators:** #636 is stacked on #629. #629 is draft, unmergeable and has no current PR workflow runs. The #636 branch is also divergent from its base. Resolve/rebase #629 onto the current Phase 8 integration line before porting #636. Do not overwrite the newer chart shell, news or service-worker files.
- **#634 — eight-component scoring audit:** documentation-only audit against its explicitly pinned baseline. The report says the source/test review was read-only and the test suite was not executed as part of the audit. Preserve fail-closed scoring; this report is not production BUY qualification.

## Gemini evaluation — Issue #632

- PR #650 preserves the offline transcript-integrity evidence and is closed without merge.
- The preserved run contains 8 completed Gemini responses and 4 API errors; citation correspondence passed for 48/48 emitted citations, while 3/8 completed responses lacked citations.
- Full qualification is not established: independent free-tier/billing evidence, the original AI Studio source export, source-dependent guardrail replay and complete semantic/schema qualification are missing.
- Keep Issue #632 open. Do not claim a safety pass, initiate paid/live calls, enable AI/BUY or merge the evidence-only PR.

## Execution restrictions

- Preserve all canonical historical data and external archives. No overwrite, reset, deletion, bulk collection or unapproved merge/deployment.
- Green CI is not independent security review, canonical admission or production acceptance.
- Keep research-only SMC, failed-breakout and BUY-qualification previews fail-closed/NO_TRADE.
