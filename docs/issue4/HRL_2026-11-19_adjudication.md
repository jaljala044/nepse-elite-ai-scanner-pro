# HRL 2026-11-19 — OHLCV Field-Mapping Evidence Refresh

## Status

**EVIDENCE REFRESHED — QUARANTINED / UNRESOLVED PENDING OWNER A/B/C DECISION.**

The current pinned History Starter and SMC archive rows agree on all five OHLCV fields, and the preserved NEPSE response independently confirms High, Low, Close, Volume and trade count. This materially strengthens Option A, but does not select an owner option or authorize changing the historical project assertion.

- Canonical promotion: **NOT ALLOWED**
- Training/backtest/scanner eligibility: **NOT ALLOWED**
- Raw source modification, deletion, merge or forward-fill: **NOT ALLOWED**
- Ledger disposition: **quarantined_unresolved**
- Independent reviewer confirmation: **pending**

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

Both pinned rows contain the same values:

```csv
2026-11-19,483.00,488.00,480.00,483.90,49184
2026-11-19,483.0,488.0,480.0,483.9,49184.0
```

## Primary NEPSE evidence

- Raw response: `data/evidence/raw/nepse/conflict-ohlcv/2026-11-25-main-preserved-82b898d82b96/responses/HRL.response-body.bin`
- Parsed response: `data/evidence/raw/nepse/conflict-ohlcv/2026-11-25-main-preserved-82b898d82b96/responses/HRL.parsed-response.json`
- Capture report: `data/evidence/raw/nepse/conflict-ohlcv/2026-11-25-main-preserved-82b898d82b96/capture-report.json`
- Raw response SHA-256: `5ceaa80c64abeffb80dc249764fac8a39313c9f820cbc1fd8054f67e92adff8d`
- Retrieval time: `2026-11-25T18:14:15.856954Z`
- NEPSE session: `2026-11-19`
- NEPSE security ID: `9234`

The response reports High 488.00, Low 480.00, Close 483.90, Volume 49,184 and 420 trades. Its schema omits Open. Both pinned archives agree on Open = 483.00.

## Field-mapping finding

The prior project assertion was `open=483.00, low=483.90`. The current source rows show that 483.90 is the **Close**, not the **Low**; Low is 480.00. This is a field-label discrepancy in the project assertion, not a disagreement between the current pinned archive rows.

## Owner decision still required

The issue's earlier explicit decision request remains controlling. Select exactly one:

- **A — Adopt raw Low 480.00.** Preserve the historical project assertion separately as a mislabelled context value; record the field mapping above.
- **B — Retain 483.90 as the designated Low with a documented geometry exception.** Keep raw Low 480.00 separately and retain all downstream restrictions.
- **C — Keep quarantined.** Make no decision and retain the conflict unresolved.

No option is selected by this evidence refresh or by CI. Until the owner explicitly selects A/B/C and an independent reviewer verifies the decision, the ledger remains `quarantined_unresolved`.

## Safety

No source row has been modified. No canonical, training, backtest, scanner or production promotion is authorized.
