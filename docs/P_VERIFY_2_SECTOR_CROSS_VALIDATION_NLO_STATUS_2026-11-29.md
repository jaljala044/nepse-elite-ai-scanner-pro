# P-verify.2 — Sector Cross-Validation & NLO Status Evidence (2026-11-29)

Two remaining verification threads closed.

## 1. Sector membership — dual-source confirmation

Compared the official NEPSE company-list `sectorName` capture (652 records,
SHA256 `0d353d75…`) against `nepse-history-starter/scanner_inputs/sectors.csv`
— which itself cites yonepse `securities.json` cross-checked with
nepal-market-data.

**Result: 281/281 symbols, zero sector differences.** Current sector
membership is now confirmed by two independent source families. The
candidate CSV stays `candidate_unverified` only for *historical* validity
intervals (sector reclassifications over time remain undocumented).

## 2. NLO trading-status evidence

Official `getCompanyDetails('NLO')` captured to
`data/evidence/raw/nepse/company-details/2026-11-29/NLO.json`
(SHA256 `5c79622a…`).

| Field | Value |
|---|---|
| security_id / ISIN | 198 / NPE183A00001 |
| listing_date | 1986-12-14 |
| permitted_to_trade | **Y** |
| business_date | 2026-11-27 |
| total_trade_quantity / total_trades | **0 / 0** |
| last_updated | **2026-09-30T11:26:59** |
| last_traded_price | 279.4 |
| in current price-volume list | **No** |

Combined with prior findings (both OHLCV archives end 2026-09-30, absent
from floorsheets): NLO is officially tradeable but has recorded **zero
trades for ~2 months**. Interpretation: trading suspension or extreme
illiquidity — the API exposes no formal suspension flag, so status stays
`unverified`/flagged rather than asserted.

## Artifacts

- `data/reports/sector_cross_validation_and_nlo_status_2026-11-29.json`
- `data/evidence/raw/nepse/company-details/2026-11-29/NLO.json`
