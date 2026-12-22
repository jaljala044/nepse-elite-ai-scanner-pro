# Agent 2 → Agent 9 — Financial Dashboard API Contract & Frontend Requirements

**Date:** 2026-12-04 · **From:** Agent 2 (`agent2/final-authentication` @ see PR #558 head)
**To:** Agent 9 (application integration owner, PR #566 lineage)
**Status:** CONTRACT_DELIVERED — no frontend implementation duplicated here.
**Budget:** $0 · research-only · `production_eligible=false` everywhere.

## 1. Data sources Agent 9 may consume

| Source | Path (repo-relative, `backend/`) | Contents |
|---|---|---|
| Fundamentals store | `evidence/sharesansar_fundamentals_2026-12-02/fundamentals_store.duckdb` | `normalized_evidence_records` — record_type `fundamental_observation` (284) / `valuation` (246) |
| Fundamental observations | `.../extracted/fundamental_observations.jsonl` | 260 ShareSansar quarterly reports |
| Valuation observations | `.../extracted/valuation_observations.jsonl` | 260 records: 246 computed / 13 insufficient_inputs / 1 rejected_timing |
| Reviews | `.../reviews.jsonl` | 260 results: 196 review_candidate / 50 withheld / 14 missing_valuation |
| P158 extractions | `.../extracted/p158_financial_extractions.jsonl` (immutable) + `..._actionable.jsonl` (422 verified metrics) | text-PDF statement metrics |
| Quarantine | per-record `verification_quarantined_metrics` in actionable file | 49 unsupported metrics preserved verbatim |
| Prior conflicts | `.../extracted/prior_conflicts_quarantine.jsonl` | 31 same-period conflicts |
| Artifact hashes | `.../extracted/artifact_manifest_f01.json` | SHA-256 of every artifact |

## 2. API contracts (live)

### 2a. `GET /v1/research/financial-evidence` (added for dashboard)
Query params: `as_of` (required ISO-8601), `symbol` (optional),
`record_type` (optional: `fundamental_observation` | `valuation`).
Read-only, manifest-bound (store SHA-256 vs `artifact_manifest_f01.json`),
point-in-time (`available_at <= as_of`). Fails closed: 422 on bad as_of,
unsupported type, missing/corrupt/mismatched manifest or store.

Response:
```json
{"as_of":"...","record_count":N,"record_types":[...],
 "records":[{"record_id","record_type","symbol","reporting_period",
   "available_at","source_validation_status","finality_status","payload"}],
 "manifest_verified":true,"production_eligible":false,"research_only":true}
```
Payload is verbatim store content: fundamentals carry `metrics`,
`quarantined_metrics`, `metric_provenance`; valuations carry `metrics`,
`valuation_detail.{inputs,unavailable,completeness,timestamps,basis}`,
`authentication` checks. Requires `NEPSE_EVIDENCE_DATABASE` pointing at the
committed store (or default `backend/data/evidence.duckdb`).

### 2b. `POST /v1/research/investment-review`

Request (`InvestmentReviewRequest`, app/main.py:226):
```json
{
  "as_of_date": "YYYY-MM-DD",
  "as_of_timestamp": "ISO-8601",
  "snapshot": {"symbol": "EBL", "...": "technical snapshot fields"},
  "fundamentals_record_ids": ["<record_id>"],
  "valuation_record_ids": ["<record_id>"]
}
```
Response (verified live, EBL @ store head):
```json
{"status":"review_candidate","action":"RESEARCH_REVIEW_ONLY",
 "production_eligible":false,"research_only":true,"symbol":"EBL",
 "horizon":"investment","reasons":["fundamental_and_valuation_evidence_verified",
 "independent_horizon_eligibility_satisfied"],
 "evidence_resolution":{"fundamentals":[...],"valuation":[...],"errors":[]}}
```
Withheld example reasons observed: `valuation_coverage_out_of_range`,
`valuation_metrics_missing_recognized_multiple`, `valuation_not_verified`,
`security_identity_not_listing_eligible`, `missing_valuation`.

Record IDs are the DuckDB `normalized_evidence_records.record_id` (SHA-256).
Resolution is fail-closed: unknown IDs → errors, never fabricated evidence.

## 3. Recommended dashboard read contract

Use the existing read-only `GET /v1/research/financial-evidence?as_of=<ISO-8601>&symbol=<optional>&record_type=<optional>` endpoint. It returns manifest-bound fundamental and valuation records only when authoritative `available_at <= as_of`, and fails closed on store or manifest hash mismatch. Do not read committed JSONL/DuckDB artifacts directly from the dashboard or invent a parallel endpoint. The response is research-only and does not promote records. Required fields:

### 3.1 Financial statement metrics (fundamental_observation.payload)
- `symbol`, `reporting_period` (e.g. "1st Quarter 2083/2084"), `sector`
- `metrics`: reported figures (net_profit, total_equity, paid_up_capital,
  total_assets, interest_bearing_debt, eps, operating revenue where present)
- `publication_dates` / `available_at` — display publication date, never
  acquisition date as publication
- `source_sha256`, `fetch_id`, `parser_version`, `finality_status`

### 3.2 Growth metrics (valuation.metrics + unavailable)
- `metrics.earnings_growth` (decimal, e.g. 0.0707 = +7.07% YoY)
- `metrics.revenue_growth` — currently absent everywhere; render
  "unavailable: prior_period_unavailable", never 0 or blank
- EPS growth / ROE / ROA / margins / cash-flow growth: render only when
  present in `metrics`; `metric_kind` distinguishes `calculated` vs `reported`

### 3.3 Valuation multiples (valuation.metrics)
- `pe_ratio`, `pb_ratio`, `earnings_yield`, `debt_to_equity`,
  `liabilities_to_equity`, `roe`, `roa` — each may be in `unavailable`
  with a machine-readable reason
- `completeness.coverage` (0–1) and `partial` flag → data-quality badge
- `valuation_multiple_basis` — methodology string; display verbatim
- `inputs.price`, `inputs.price_date`, `inputs.price_source_sha256`,
  `inputs.price_evidence_tier` (always `research_lineage_unadmitted`),
  `inputs.identity.isin`, `inputs.identity.instrument_type`
- `timestamps.{published_at,acquired_at,decision_at}` — show all three

### 3.4 Provenance & quality
- Every record: `source_sha256`, `fetch_id`, `available_at`,
  `finality_status`, `parser_version`
- `security_identity_status`: `ordinary_equity_listed` |
  `identity_not_listing_eligible` (latter must render as withheld, e.g. KRBL)
- P158-sourced observations carry `verification` page_evidence
  (page_confirmed/page_mismatch/value_not_found/no_page_reference)

### 3.5 Quarantined financial observations
- 49 metrics quarantined from actionable set; originals immutable in
  `p158_financial_extractions.jsonl` under `canonical_metrics` +
  `verification_quarantined_metrics`
- 31 same-period prior conflicts in `prior_conflicts_quarantine.jsonl`
- Dashboard may show a "quarantined evidence" count per symbol; must NOT
  present quarantined values as verified

### 3.6 Review classifications
- `reviews.jsonl` → per-symbol `status`: `review_candidate` |
  `withheld` | `missing_valuation`; `action`: `RESEARCH_REVIEW_ONLY` |
  `NO_TRADE`; `reasons[]`; `production_eligible` (always false);
  `research_only` (always true); `evidence_record_ids[]`

## 4. Hard UI requirements
- `production_eligible=false` and `research_only=true` must be visible on
  every financial panel; no BUY language.
- Unavailable metrics render their reason string, never zero/blank/guessed.
- Publication date ≠ acquisition date; both shown where available.
- Quarantined/conflicted evidence visually distinct from verified.
- No price targets, fair values, or probability figures exist — do not
  render placeholders that imply them.

## 5. Verification evidence (this branch)
- Live API: EBL → 200 `review_candidate` (see FINAL_QUALIFICATION_F01_F09.md)
- Store readback: DuckDB counts 284/246; reviews 196/64/0
- Agent 9 existing panel: `frontend/v31-research.js` renders review JSON;
  statement-level panels are the gap this contract fills.
