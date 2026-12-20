# Issue #4 — HRL 2026-11-19 raw-field reconciliation (evidence refresh, 2026-12-20)

This addendum supersedes the 2026-11-28 evidence summary but **does not supersede the owner's A/B/C decision requirement**. The new evidence strengthens Option A; HRL remains quarantined until the owner explicitly selects A, B or C and an independent reviewer confirms the decision.

## Current pinned source rows

| Source | Commit | CSV line | Open | High | Low | Close | Volume | Source-file SHA-256 |
|---|---|---:|---:|---:|---:|---:|---:|---|
| History Starter | `6b8042e6602efad678743fd585c9b1f960dd0d4a` | 935 | 483.00 | 488.00 | 480.00 | 483.90 | 49,184 | `2aaac3df4b8bf236d1d1864fc5af96e6548eac95dc20c23f97cec82d0c972db3` |
| SMC Data | `ef9e217cd143f840ab22521b51293284d8e7a063` | 654 | 483.00 | 488.00 | 480.00 | 483.90 | 49,184 | `371f9c06df7fb81309db7d86b529818fc796621799f6f68d1c994eed68b82662` |

The current pinned rows agree on all five OHLCV fields. The old project assertion `low=483.90` is not the Low field in these rows; 483.90 is Close and Low is 480.00.

## Primary NEPSE confirmation

- Raw response path: `data/evidence/raw/nepse/conflict-ohlcv/2026-11-25-main-preserved-82b898d82b96/responses/HRL.response-body.bin`
- Raw response SHA-256: `5ceaa80c64abeffb80dc249764fac8a39313c9f820cbc1fd8054f67e92adff8d`
- Retrieval: `2026-11-25T18:14:15.856954Z`
- NEPSE reports High 488.00, Low 480.00, Close 483.90, Volume 49,184 and 420 trades.
- NEPSE omits Open; both pinned archives agree on Open 483.00.

## Decision status

The evidence supports Option A's field mapping, but **Option A has not been selected**. Keep the ledger disposition `quarantined_unresolved` until the owner records A/B/C and an independent reviewer confirms the adjudication. Do not treat this evidence refresh as authorization to alter source data or promote canonical/training/backtest/scanner/production records.
