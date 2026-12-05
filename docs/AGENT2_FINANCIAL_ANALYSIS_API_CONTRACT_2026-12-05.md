# Agent 2 — Financial Analysis API Contract (2026-12-05)

Branch: `agent2/p0-financial-runtime-audit` @ `564ba76a`
Status: research-only. `production_eligible=false` on every response.
`admitted_records=0`. No scoring inputs. No fabricated metrics.

## Endpoints

### 1. `GET /v1/research/financial-evidence`
Manifest-bound, read-only, point-in-time record access.

Query params:
- `as_of` (required, ISO-8601): inclusive cutoff. Records with
  `available_at <= as_of` only. Naive timestamps are treated as UTC.
- `symbol` (optional): exact, case-sensitive symbol filter.
- `record_type` (optional): `fundamental_observation` | `valuation`.
  Any other value -> `422`.

Store selection: `NEPSE_FINANCIAL_EVIDENCE_DATABASE` env var, defaulting
to the committed fundamentals store
`backend/evidence/sharesansar_fundamentals_2026-12-02/fundamentals_store.duckdb`.
It NEVER falls back to the runtime trading catalog. Per-query SHA-256
verification against `extracted/artifact_manifest_f01.json`; the service
queries a private snapshot of the verified bytes (TOCTOU-safe).
Fail-closed `422` on missing store, hash mismatch, or malformed manifest.

Response:
```json
{
  "as_of": "...", "record_count": 9,
  "record_types": ["fundamental_observation","valuation"],
  "records": [{"record_id","record_type","symbol","reporting_period",
               "available_at","record": {...full parsed payload...}}],
  "manifest_verified": true,
  "manifest_verification": {"store_key","store_sha256",...},
  "production_eligible": false, "research_only": true
}
```

### 2. `GET /v1/research/financial-analysis`
Computed research views. Same store binding, PIT filter, and manifest
verification as above.

Query params:
- `view` (required): one of
  `company_summary`, `history`, `comparison`, `growth_metrics`,
  `profitability`, `valuation`, `leverage`, `sector_fundamentals`,
  `period_coverage`, `evidence_drilldown`, `restricted`.
  Anything else -> `422 {"detail":"unsupported_view"}`.
- `symbol` (required): exact symbol.
- `as_of` (required): ISO-8601 cutoff (same semantics as above).
- `record_id` (required only for `evidence_drilldown`): the
  `record_id` from a prior response; missing -> `422
  {"detail":"record_id_required"}`.

Every response carries `view`, `symbol`, `as_of`, `research_only:true`,
`production_eligible:false`, `manifest_verified`, and
`manifest_verification`.

View payloads (see `docs/financial_analysis_fixtures_2026-12-05/` for
live-captured examples — all responses above were produced by the
running app at `as_of=2026-12-02T10:30:00Z`):

- `company_summary`: latest PIT fundamental_observation + valuation for
  the symbol; `fundamentals.status` is `ok` or an unavailable reason.
- `history`: all PIT fundamental observations ordered by period.
- `comparison`: same-period cross-sectional context where available.
- `growth_metrics`: `earnings_growth_observation` /
  `revenue_growth_observation` computed only from certified same-quarter
  prior-FY pairs; otherwise `{"status":"unavailable","reason":...}`.
  Also surfaces producer-computed `valuation_earnings_growth` /
  `valuation_revenue_growth` verbatim.
- `profitability`: reported ROE/ROA/EPS etc. pass-through; calculated
  margins only when inputs exist; else reason strings.
- `valuation`: valuation record metrics (`pe_ratio`, `pb_ratio`,
  `debt_to_equity`, ...) plus `unavailable` reasons and
  `metric_kind` (`calculated`|`reported`).
- `leverage`: debt/equity, liabilities/equity, interest coverage when
  reported; unavailable reasons preserved.
- `sector_fundamentals`: sector-level aggregates of PIT records.
- `period_coverage`: which reporting periods are covered at `as_of`;
  empty coverage returns empty lists, never fabricated periods.
- `evidence_drilldown`: full `record` payload + `available_at`,
  `source_validation_status`, `finality_status`, provenance.
- `restricted`: records withheld from promotion — quarantined-metric
  records and identity-restricted records with `reasons`.

## Semantics consumers must respect

- Missing inputs stay unavailable: reason strings are data, not errors.
- Quarantined metrics never merge into served `metrics`; they surface
  only via `restricted`/`evidence_drilldown`.
- `security_identity_status` (e.g. KRBL `identity_not_listing_eligible`)
  is served verbatim; downstream eligibility logic owns enforcement.
- Reporting periods are quarterly (`Q1`-`Q4 FYspan`); annual-report
  figures without certified quarterly periods are never emitted.
- Units are `Rs. '000` normalized; `unit`/`unit_normalization_factor`
  travel with every record.

## Fixtures

`docs/financial_analysis_fixtures_2026-12-05/` — 14 live responses:
EBL all 11 views + evidence endpoint, KRBL summary (restricted
identity), EBL period coverage at `as_of=2020` (empty). Regenerate by
running the app and issuing the same GETs.

## For Agent 3 (research input interface)

Financial research inputs are the `records[].record` payloads and the
`growth_metrics`/`valuation`/`profitability`/`leverage` view outputs.
No financial calculation is required of the consumer — all metrics are
precomputed or explicitly unavailable. Use `as_of` equal to the
strategy decision timestamp to guarantee PIT correctness.
