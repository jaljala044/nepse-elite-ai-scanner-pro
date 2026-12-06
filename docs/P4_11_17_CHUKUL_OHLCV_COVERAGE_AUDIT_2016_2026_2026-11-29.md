# P4.11.17 — Chukul OHLCV Coverage Audit 2016–2026 (2026-11-29)

Phase: per-symbol historical-data verification for every equity against the
newly certified `verified_open` calendar (3,387 sessions, 2012→2026-11-27;
2,492 within 2016+).

## Method

For each of 281 symbols: counted Chukul positive-volume bars vs
`verified_open` calendar dates between the symbol's first and last volume
bar. Artifact: `data/reports/chukul_ohlcv_coverage_audit_2016_2026.csv`.

## Results

- **Median coverage: 99.9%** — the archive is essentially complete for the
  vast majority of symbols.
- **271 symbols ≥80% coverage** — clean.
- **10 flagged**:

| Symbol | Coverage | Assessment |
|---|---|---|
| NLO | 2.8% | Known suspension candidate — zero trades since 2026-09-30, official `permittedToTrade=Y` |
| BNL | 17.4% | Severe gap — 434 volume days in ~14y; either extended suspension(s) or Chukul coverage hole (its bars are almost all vol>0, i.e., Chukul lacks even zero-volume rows) |
| NFS | 62.1% | Low — illiquid development bank, likely genuine zero-trade stretches |
| STC | 65.3% | Low — same pattern |
| UNL | 68.5% | Low |
| BBC | 69.3% | Low |
| CORBL | 71.1% | Low |
| MPFL | 73.1% | Low |
| NADEP | 74.1% | Low (listed 2018-08) |
| BNT | 78.9% | Low |

## Interpretation (fail-closed)

Zero-volume days are **ambiguous**: NEPSE has many illiquid symbols that go
days without trades, so low coverage ≠ missing data. The audit cannot
distinguish "no trades" from "Chukul didn't capture". Flags mark symbols
needing per-symbol suspension/halt review before any completeness claim.
BNL is the only severe outlier; NLO is already documented.

## Note

Chukul records zero-volume bars too (`all_dates` > `vol_dates` for most
symbols), so coverage measured on volume days is conservative — symbols
with bars-but-no-volume still appear in `chukul_total_bars`.
