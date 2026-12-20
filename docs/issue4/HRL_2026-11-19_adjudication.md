# HRL 2026-11-19 — OHLCV Field-Mapping Adjudication

## Status

**RESOLVED WITH FIELD-SCOPED NEPSE EVIDENCE — source rows preserved.**

The earlier project assertion labelled NPR 483.90 as the Low. The pinned source rows show that NPR 483.90 is the **Close** and NPR 480.00 is the **Low**. The current pinned History Starter and SMC archives now agree on all five OHLCV fields, and the captured NEPSE response independently confirms High, Low, Close, Volume and transaction count.

- Canonical promotion: **NOT ALLOWED**
- Training/backtest/scanner eligibility: **NOT ALLOWED**
- Raw source modification, deletion, merge or forward-fill: **NOT ALLOWED**

## Identity

- Symbol: `HRL`
- Trade date: `2026-11-19`
- Historical exception key: `cross_source_ohlcv_conflict:HRL:2026-11-19`

## Current pinned archive rows

| Field | History Starter | SMC Data |
|---|---:|---:|
| Open | 483.00 | 483.00 |
| High | 488.00 | 488.00 |
| Low | 480.00 | 480.00 |
| Close | 483.90 | 483.90 |
| Volume | 49,184 | 49,184 |

| Repository | Commit | Source-file SHA-256 | CSV line |
|---|---|---|---:|
| [nepse-history-starter](https://github.com/jaljala044/nepse-history-starter/blob/6b8042e6602efad678743fd585c9b1f960dd0d4a/03_stock_charts_ohlcv/HRL_OHLCV.csv#L935) | `6b8042e6602efad678743fd585c9b1f960dd0d4a` | `2aaac3df4b8bf236d1d1864fc5af96e6548eac95dc20c23f97cec82d0c972db3` | 935 |
| [nepse-smc-data](https://github.com/jaljala044/nepse-smc-data/blob/ef9e217cd143f840ab22521b51293284d8e7a063/03_stock_charts_ohlcv/HRL_OHLCV.csv#L654) | `ef9e217cd143f840ab22521b51293284d8e7a063` | `371f9c06df7fb81309db7d86b529818fc796621799f6f68d1c994eed68b82662` | 654 |

The two source rows were re-read from their exact pinned commits. Their full rows are:

```csv
2026-11-19,483.00,488.00,480.00,483.90,49184
2026-11-19,483.0,488.0,480.0,483.9,49184.0
```

## Primary NEPSE evidence

The preserved NEPSE security-history capture is stored at:

- Raw response: `data/evidence/raw/nepse/conflict-ohlcv/2026-11-25-main-preserved-82b898d82b96/responses/HRL.response-body.bin`
- Parsed response: `data/evidence/raw/nepse/conflict-ohlcv/2026-11-25-main-preserved-82b898d82b96/responses/HRL.parsed-response.json`
- Capture report: `data/evidence/raw/nepse/conflict-ohlcv/2026-11-25-main-preserved-82b898d82b96/capture-report.json`
- Raw response SHA-256: `5ceaa80c64abeffb80dc249764fac8a39313c9f820cbc1fd8054f67e92adff8d`
- Retrieval time: `2026-11-25T18:14:15.856954Z`
- Endpoint security ID: `9234`
- Response session: `2026-11-19`

The response reports:
- High: NPR 488.00
- Low: NPR 480.00
- Close: NPR 483.90
- Total traded quantity: 49,184
- Total trades: 420

The NEPSE response omits Open. Both current pinned project archives independently agree on Open = NPR 483.00, so the complete OHLCV field mapping is established without inferring the omitted exchange field.

## Corrected interpretation

| Field | Accepted research value | Evidence |
|---|---:|---|
| Open | 483.00 | Both pinned archives agree |
| High | 488.00 | Both archives and NEPSE |
| Low | 480.00 | Both archives and NEPSE |
| Close | 483.90 | Both archives and NEPSE |
| Volume | 49,184 | Both archives and NEPSE |
| Trades | 420 | NEPSE response |

The historical project assertion `open=483.00, low=483.90` is retained as a separate owner-context assertion, but its field label is corrected: **483.90 is Close, not Low**. The source rows are not rewritten.

## Decision and controls

- Field-mapping conflict: **resolved with field-scoped NEPSE evidence and matching pinned archive values**.
- Historical project assertion: retained separately with corrected field interpretation.
- Raw source rows modified: **no**.
- Canonical promotion allowed: **no**.
- Training/backtest/scanner/production use allowed: **no**.
- Independent reviewer confirmation for this adjudication: **pending**.

This adjudication resolves the HRL field-mapping conflict for Issue #4. It does not authorize any raw-data correction or downstream promotion.
