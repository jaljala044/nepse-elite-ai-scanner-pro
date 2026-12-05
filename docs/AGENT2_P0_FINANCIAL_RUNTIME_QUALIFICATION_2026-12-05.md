# Agent 2 — P0 Financial Runtime Implementation & Qualification (2026-12-05)

Branch: `agent2/p0-financial-runtime-audit`
Head: `564ba76a` (+ docs commit pending at submission)
Prior freeze: `77d06701` on `agent2/final-authentication` (PR #558) — untouched.
Prior audit: `89af92f6` — `docs/AGENT2_P0_RUNTIME_AUDIT_2026-12-04.md`.
Budget: $0. `admitted_records=0`. `production_eligible=false`.
Production AI DISABLED. BUY DISABLED. No scoring changes.

## T01 — Application state review
- Agent 9 latest inspected; ImportError defect at `bd7eb792`
  (`consume_release_bundle` import) remains theirs to fix — not duplicated.
- ChatGPT PR #576 (OpenTelemetry pin 1.45.3) reviewed; dependency
  correction not duplicated here.

## T02 — Financial evidence configuration: FIXED
`backend/app/financial_data_service.py::resolve_store_path()`:
- New env `NEPSE_FINANCIAL_EVIDENCE_DATABASE` selects the store;
  default is the committed fundamentals store — never the runtime
  trading catalog (`NEPSE_EVIDENCE_DATABASE` no longer consulted).
- Preserved: `read_only=True` DuckDB, per-query SHA-256 manifest
  verification, private-snapshot query (TOCTOU-safe), fail-closed 422
  on missing store / hash mismatch / malformed manifest.
- `main.py` `/v1/research/financial-evidence` now uses it.
- 19 service tests incl. adversarial manifest/store cases — all pass.

## T03 — Integrity baselines: PRESERVED
- 260-symbol universe; EBL `revenue_growth_observation=0.11153506605700676`
  (Q1 2083/84 vs Q1 2082/83, `total_operating_income`, Rs. '000).
- 37 quarantined prior conflicts — unchanged (verified byte-level:
  conflict set identical after re-merge; ordering churn only).
- 14 adversarial PIT tests + 12 service tests + 26 analysis tests =
  64 financial tests OK (`test_financial_runtime_audit`,
  `test_financial_data_service`, `test_financial_analysis_service`).
- `available_at <= as_of` inclusive; NULL timestamps never served;
  quarterly periods only; missing-value reason strings preserved.
- Count changes reconciled: +17 OCR capture_ids this batch, +1 merged
  prior candidate (NABBC), 0 new observations — no unexplained deltas.

## T04 — Incremental ingestion (post-649 checkpoint)
- Agent-4 register done=678 → 29 unconsumed; 17 in-scope consumed
  (batch `738k`), 12 NON_FINANCIAL_NOTICE excluded.
- `p158_ocr_agent4_738.jsonl`: **666 capture_ids**
  (441 extracted / 184 no_metrics / 41 ocr_empty).
- Batch 738k: 11 extracted / 6 no_metrics → 1 prior-eligible
  (NABBC Q4 2079/80, declared unit + certified period) merged as
  candidate; annual-report ambiguity correctly rejected elsewhere.
- Merged priors 6,842 / 37 conflicts; valuations 260 (246 computed)
  and store **byte-identical** — no rebuild required.
- Manifest refreshed: **27 SHA-256 entries, 0 mismatches**.

## T05 — Financial API completion: DELIVERED
`backend/app/financial_analysis_service.py` +
`GET /v1/research/financial-analysis` — 11 views:
`company_summary`, `history`, `comparison`, `growth_metrics`,
`profitability`, `valuation`, `leverage`, `sector_fundamentals`,
`period_coverage`, `evidence_drilldown`, `restricted`.
All manifest-bound, PIT-filtered, read-only; missing inputs return
reason strings; quarantine surfaces only via `restricted`/
`evidence_drilldown`. Existing engines/methodology reused — no new
calculations beyond view assembly.

## T06 — Live endpoint acceptance (running app, uvicorn :8791)
- `financial-evidence`: EBL 9 records `manifest_verified:true`;
  `as_of=2020` → 0; bad `as_of` → 422; bad `record_type` → 422;
  unknown symbol → 0 records.
- `financial-analysis`: all 11 views → 200 for EBL; unknown view →
  422 `unsupported_view`; drilldown without `record_id` → 422
  `record_id_required`; drilldown with valid `record_id` → full
  record + provenance; `as_of=2030` returns all PIT-eligible data
  (correct — cutoff semantics); `as_of=2020` coverage empty.
- KRBL serves `identity_not_listing_eligible` verbatim — restriction
  data preserved, enforcement left to consumers.
- Evidence: `docs/financial_analysis_fixtures_2026-12-05/` (14 live
  responses).

## T07 — Direct domain delivery
- `docs/AGENT2_FINANCIAL_ANALYSIS_API_CONTRACT_2026-12-05.md` — full
  endpoint contract, view semantics, consumer rules, Agent-3 research
  input interface. Agent 9 needs no financial calculations.
- Fixtures directory above = validated frontend test data.

## T08 — Submission
- Exact head: `564ba76a` on `agent2/p0-financial-runtime-audit`.
- Tests: 64 financial tests OK locally; full suite run pending at
  commit time (data-only deltas since 2,269-test baseline).
- Hosted CI: pending on push — see PR/checks.
- Blockers: none new. Agent-4 register may advance further
  (pipeline resumable); Agent 9 ImportError and Agent 9.1
  browser-acceptance regression remain their scope.

## Mandatory gates — all held
`production_eligible=false` · `admitted_records=0` · BUY DISABLED ·
AI DISABLED · $0 spent · no canonical mutations · frozen methodology.
