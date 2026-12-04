# Agent 2 — Financial Metric Glossary & Historical Comparison Contract

Date: 2026-12-04 · Branch: `agent2/final-authentication` · Scope: research-only
(`research_only=true`, `production_eligible=false` everywhere).

This document is the display contract for Agent 9's financial dashboard.
It maps every machine-readable metric served by
`GET /v1/research/financial-evidence` and the dashboard endpoints to a
human-readable name, unit, formula and evidence basis. **Never invent a
value for an `unavailable` entry — render the reason string.**

## 1. Statement metrics (`fundamental_observation.payload.metrics`)

Values are in the record's declared `unit` (all current records:
`Rs. '000` = thousand Nepalese rupees) unless the metric name says
otherwise. `*_pct` fields are percentages (divide by 100 for fractions).

| Machine name | Display name | Unit / basis | Notes |
|---|---|---|---|
| `net_profit` | Net profit | Rs. '000 | After-tax profit for the period as reported |
| `total_operating_income` / `operating_income` | Operating income | Rs. '000 | Banks: interest+non-interest income basis; do NOT relabel as industrial revenue |
| `net_interest_income` | Net interest income | Rs. '000 | Banking sector only |
| `total_revenue` / `revenue` | Revenue | Rs. '000 | Only when explicitly reported; never derived |
| `total_assets` | Total assets | Rs. '000 | Balance-sheet date aligned to period end |
| `total_equity` / `shareholders_equity` | Total equity / shareholders' equity | Rs. '000 | |
| `total_liabilities` | Total liabilities | Rs. '000 | |
| `interest_bearing_debt` | Interest-bearing debt | Rs. '000 | Strict subset used for D/E; not total liabilities |
| `paid_up_capital` | Paid-up capital | Rs. '000 | |
| `reserves` | Reserves | Rs. '000 | |
| `outstanding_shares` | Outstanding shares | count | Basic count as reported |
| `eps` / `eps_annualized` | Earnings per share | Rs. per share | `eps_annualized` = reported EPS annualized by source |
| `book_value_per_share` | Book value per share | Rs. per share | |
| `roe_pct` / `roa_pct` | ROE / ROA (reported) | percent | Pass-through from filing; may be negative |
| `capital_adequacy_pct` | Capital adequacy | percent | Banking regulator ratio |
| `credit_deposit_ratio_pct` | Credit-deposit ratio | percent | Banking |
| `npl_ratio_pct` | NPL ratio | percent | Banking asset quality |
| `current_ratio` | Current ratio | x | |
| `cash_dividend` | Cash dividend | as stated in `unit` | Ambiguous scope (total vs per-share) — do not compute yield without certified per-share basis |
| `bonus_shares` | Bonus shares | ratio/count as stated | Corporate action, not a ratio |

Provenance: every P158 observation carries `metric_provenance` (page,
selection rule, alternates) and `quarantined_metrics` /
`verification_quarantined_metrics` — quarantined values must be
labelled "unverified — excluded", never displayed as facts.

## 2. Valuation metrics (`valuation` record `valuation_detail`)

| Machine name | Display name | Formula / basis |
|---|---|---|
| `pe_ratio` | P/E | price_close ÷ annualized EPS (EPS>0 only) |
| `earnings_yield` | Earnings yield | EPS ÷ price |
| `pb_ratio` | P/B | price_close ÷ book value per share |
| `debt_to_equity` | Debt-to-equity | interest-bearing debt ÷ total equity |
| `liabilities_to_equity` | Liabilities-to-equity | total liabilities ÷ total equity |
| `roe` | ROE | reported `roe_pct` ÷ 100 (fraction) |
| `roa` | ROA | reported `roa_pct` ÷ 100 (fraction) |
| `earnings_growth` | Earnings growth (YoY) | (NP_cur − NP_priorFY_sameQ) ÷ \|NP_prior\|; same units+basis, prior published ≤ decision |
| `revenue_growth` | Revenue/income growth (YoY) | same rule on operating income; banks use interest-income basis |

`unavailable` reasons to render verbatim: `eps_not_positive`,
`eps_or_price_unavailable`, `bvps_or_price_unavailable`,
`interest_bearing_debt_or_equity_unavailable`,
`liabilities_or_equity_unavailable`, `roe_unavailable`, `roa_unavailable`,
`prior_period_unavailable`, `unit_mismatch`, `basis_incomparable`,
`period_unparseable`, `period_incomparable`,
`prior_not_available_at_decision`, `pit_price_unavailable`,
`division_failed`.

Sector rule: for banks/financial institutions `total_operating_income`
means interest+non-interest income — never present it as industrial
"revenue". `statement_basis` (`consolidated`/`standalone`/`unspecified`)
and `figures_basis` (`quarterly_cumulative_as_reported`) must be shown
when comparing across periods.

## 3. Historical comparison data

`extracted/p158_and_ss_merged_priors.jsonl` (6,842 records) is the
prior-period series: one record per (symbol, quarter, fiscal-year),
keyed by `reporting_period` = `"Nth Quarter YYYY/YYZ"`. Each record:

- `canonical_metrics` — merged verified metrics (net_profit always;
  EPS, operating income, equity, debt etc. where agreeing candidates
  supplied them)
- `canonical_metrics_sources` — per-metric winning source
  (`nepse-p158-filing-pdf` > `sharesansar-announcement-title` >
  `p158-ocr`)
- `dropped_conflicting_metrics` — metrics excluded because candidates
  disagreed (render as "conflicted — excluded")
- `prior_candidates` — every candidate's net_profit + provenance
- `publication_dates`, `unit`, `statement_basis`, `figures_basis`
- `admitted: false`, `trust_tier: research_lineage_unadmitted`

Display rule for "vs prior year": only compare same quarter index,
consecutive fiscal years, identical `unit`/`statement_basis`/
`figures_basis`, and prior `publication_dates` ≤ the view's `as_of`.
Q3-YTD vs Q1-YTD and consolidated vs standalone comparisons are
incomparable — show "not comparable" rather than a number.

## 4. Quarantine & review surfaces

- `quarantined_metrics` (per observation): metrics that failed literal
  page verification — count + label, never values-as-fact.
- `prior_conflicts_quarantine.jsonl` (37 records): same-period
  net_profit disagreements exceeding declared precision bounds — all
  currently `conflicting_same_period_values`; dominated by SBI (8).
- `reviews.jsonl` / review block: `review_candidate` (196),
  `withheld` (64), `missing_valuation` (14); `production_eligible`
  is always false.

## 5. Integrity binding

Every payload carries `manifest_verification` — the store SHA-256 is
re-verified per query; `normalized_evidence_records.jsonl` is the
deterministic export whose digest is exposed for pinning. A
`store_hash_mismatch` or `manifest_*` error must render as
"evidence integrity check failed" — never partial data.
