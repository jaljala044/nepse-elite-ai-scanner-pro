# Agent 2 — Prior-Conflict Quarantine Investigation

Date: 2026-12-04 · Branch: `agent2/final-authentication` · Scope: research-only
Artifact: `backend/evidence/sharesansar_fundamentals_2026-12-02/extracted/prior_conflicts_quarantine.jsonl`
(37 records, all `reason=conflicting_same_period_values`, all on `net_profit`,
tolerance `precision_bound_sum`).

## Composition

| Candidate-source combination | Rows |
|---|---|
| `p158-ocr` vs `sharesansar-announcement-title` | 15 |
| `sharesansar-announcement-title` only (two titles disagree) | 14 |
| `nepse-p158-filing-pdf` vs `sharesansar-announcement-title` | 6 |
| all three sources disagree | 2 |

Top symbols: SBI 8, EBL 5, MHNL 4, BPCL 3, NYADI 3.

## Findings

1. **Intra-source pairs look like cumulative-vs-quarterly or
   original-vs-revised figures.** All 14 single-source rows carry two
   `sharesansar-announcement-title` candidates for the same
   (symbol, quarter, FY) — frequently published the same day — with
   values differing far beyond declared precision bounds. Examples:
   - MHNL 2077/78: every quarter shows a large figure paired with a
     much smaller/negative one (Q1: 118,540 vs 81,160; Q3: 114,780 vs
     16,560; Q4: 144,750 vs 18,610) — consistent with YTD-cumulative
     vs standalone-quarter mislabeled under the same
     `figures_basis`.
   - NYADI 2078/79: negative vs small-positive pairs each quarter —
     consistent with a loss quarter vs a different basis figure.
   - SBI Q2 2073/74: 758,790 vs 61,910 (~12x).
   - HEI Q4 2078/79: 147,960 vs 70,550 (~2.1x — plausibly H1+Q3
     cumulative vs Q4 standalone).
   Because both candidates declare identical `figures_basis`,
   `statement_basis` and `unit`, the merge **cannot** certify which
   figure is the quarter-only value. Quarantine is the correct
   outcome; resolving would require page-level statement evidence
   (Agent 4 OCR of the underlying filings).

2. **Cross-source rows are genuine disagreements.** The 23
   multi-source rows exceed `precision_bound_000` sums — e.g. BNL Q4
   2078/79: filing PDF 104,000 vs announcement title 876,030
   ('000). No source is privileged beyond the existing rank order,
   and rank only breaks ties within tolerance — beyond tolerance the
   record is quarantined, not silently resolved.

3. **No quarantined conflict feeds growth metrics.** All conflicts
   are `net_profit` on prior-period records; merged priors that feed
   `earnings_growth`/`revenue_growth` are the surviving agreed
   candidates only. Valuation counts are unaffected by quarantine
   (246 computed / 13 insufficient_inputs / 1 rejected_timing).

## Disposition

- Quarantine preserved verbatim; nothing fabricated or auto-resolved.
- Recovery path: Agent 4 OCR of the underlying filing PDFs can
  supply page-certified quarterly figures to break the
  cumulative-vs-standalone ambiguity; until then these 37
  (symbol, period) pairs remain unavailable for growth computation.
- `admitted=0`, research-only.
