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


---

## Same-day continuation — 2026-12-16, later checkpoint

This addendum supersedes earlier status statements above for the listed PRs only. Historical checkpoints are retained for auditability.

### Reconciled ten-PR window: #669–#678

| PR | Latest disposition | Exact-head state at this checkpoint |
|---|---|---|
| #669 | Active clean replacement for #629 | Head `b1813e72`; 3 hosted workflows queued; base is the Agent 1 Phase-A renderer branch |
| #670 | Active authenticated frontend/browser-contract follow-up | Head `ee95681e`; 3 hosted workflows queued; base is Agent 9 combined qualification branch |
| #671 | Active liquidity-quote point-in-time evidence | Head `93fbeb6e`; 5 hosted workflows queued |
| #672 | Closed; superseded by #679 | Stale boolean-OHLCV branch; previous exact head had 5/5 hosted checks |
| #673 | Active Issue #632 offline evidence replay | Head `5c300490`; 2/2 hosted workflows PASS |
| #674 | Closed; superseded by #681 | Partial weighted-indicator branch |
| #675 | Active Agent 2 dependency-governance task | Head `a4c51948`; 2 hosted workflows queued; do not duplicate or take ownership |
| #676 | Closed; superseded by #681 | Partial EMA21/EMA200/PSAR branch |
| #677 | Closed; superseded by #681 | Earlier integrated chart replacement |
| #678 | Closed; superseded by #681 | Partial observed-price-marker branch |

### Current-base replacements and duplicate cleanup

- **#679 — boolean OHLCV / per-symbol isolation:** clean current-main replacement for #644, #667 and #672. Head `409a9371`; current main base; mergeable. **5/5 exact-head workflows PASS**: backend tests, backend contract, integrated evidence audit, Docker persistence, and staging deployment (including Caddy authentication/security, Caddyfile validation and backup/restore). Remains draft pending independent review. #644, #667 and #672 are closed as superseded. Later duplicate #680 is also closed.
- **#681 — chart indicators and layouts:** integrated current Phase-8 chart replacement for #636 and the partial #674/#676/#677/#678 branches. Head `5de37e67`; base #669; mergeable. Frontend build, backend tests and staging workflows are queued. #629 and #636 are closed as superseded by #669/#681.
- **#682 — Issue #633 Colab runner:** draft runner only, pinned to existing EMA9/55 implementation PR #624 at `d7c8c8e2069e291c1f7fe57b085230a75d913abe`. It runs the existing EMA research and backtest-comparison suites; it does not duplicate their implementation. Latest head `f1cec672`; five hosted workflows queued. Colab has **not** been executed. Real-data remains BLOCKED_REAL_DATA: 0 reviewed rows and 0 admitted symbols. No performance claim or trade authorization.

### Other active work — exact latest heads

- **#304:** head `8fc82fe0`; backend and contract workflows queued. Its earlier exact head passed 2/2; re-qualify the latest commit.
- **#307:** head `4c6aee5a`; backend and contract workflows queued. Its earlier exact head passed 2/2; re-qualify the latest commit.
- **#643 / Issue #635:** head `85ba22f2`; frontend build in progress, seven other hosted workflows queued. An earlier exact head passed 8/8, but the latest head must be re-qualified. The generic provisional evidence store remains non-authoritative; BUY admission stays zero.
- **#624 / EMA9/55 implementation:** head `d7c8c8e2`; 6/6 hosted workflows PASS. Synthetic tests do not replace real-data qualification or the outstanding Colab run.
- **#671:** latest head changed after an earlier green run; all five workflows are queued on the latest head.
- **#673:** 2/2 hosted workflows PASS on its current head.

### Superseded predecessors closed

- #290, #292 and #293 → integrated correction #304.
- #295 → public-export correction #307; #309 → fixture correction preserved in integrated evidence successor #304.
- #629 → #669; #636 → #681.
- #644, #667 and #672 → #679.
- #674, #676, #677 and #678 → #681.
- #680 → #679.

Closures were accompanied by successor comments. No PR was merged by this cleanup.

### Remaining executable-work boundary

- Issue #633's only remaining independent action is the actual free-CPU Colab run and preservation of its output manifest; #682 supplies the runner but does not claim execution.
- Issue #134 (official index-graph source) and #146 (official sector-membership source) remain blocked on authorized first-party evidence. Do not fabricate source data or substitute unverified secondary sources.
- Issue #4's row-level quarantine ledger work is already recorded; only the owner decision remains. Do not reopen historical collection.
- #670 and #675 are already owned/active; do not duplicate or reassign them.
- No ten additional independent unassigned tasks were available after checking the open issue queue. Do not create placeholder PRs to satisfy a count.
- Production remains HOLD; AI/BUY remains disabled; canonical admissions remain zero. No paid services, historical collection, merge, deployment or production activation is authorized.
