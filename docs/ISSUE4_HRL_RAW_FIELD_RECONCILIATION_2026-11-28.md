# Issue #4 — HRL 2026-11-19 raw-field reconciliation (superseding addendum, 2026-12-20)

This addendum supersedes the unresolved interpretation in the 2026-11-28 note. It preserves the historical assertion and prior evidence while recording the later pinned-source and primary-exchange confirmation.

## Verified current pinned rows

| Source | Commit | CSV line | Open | High | Low | Close | Volume | Source-file SHA-256 |
|---|---|---:|---:|---:|---:|---:|---:|---|
| History Starter | `6b8042e6602efad678743fd585c9b1f960dd0d4a` | 935 | 483.00 | 488.00 | 480.00 | 483.90 | 49,184 | `2aaac3df4b8bf236d1d1864fc5af96e6548eac95dc20c23f97cec82d0c972db3` |
| SMC Data | `ef9e217cd143f840ab22521b51293284d8e7a063` | 654 | 483.00 | 488.00 | 480.00 | 483.90 | 49,184 | `371f9c06df7fb81309db7d86b529818fc796621799f6f68d1c994eed68b82662` |

Both current rows agree exactly. The project assertion that labelled NPR 483.90 as Low was a field-label error: NPR 483.90 is Close; Low is NPR 480.00.

## Primary NEPSE confirmation

The preserved raw response is `responses/HRL.response-body.bin` under `data/evidence/raw/nepse/conflict-ohlcv/2026-11-25-main-preserved-82b898d82b96/`.

- Raw response SHA-256: `5ceaa80c64abeffb80dc249764fac8a39313c9f820cbc1fd8054f67e92adff8d`
- Retrieval: `2026-11-25T18:14:15.856954Z`
- NEPSE session: `2026-11-19`
- NEPSE reports High 488.00, Low 480.00, Close 483.90, Volume 49,184 and 420 trades.
- NEPSE response omits Open; both pinned archives agree on Open 483.00.

## Disposition

The HRL field-mapping conflict is resolved with field-scoped NEPSE evidence plus matching pinned archive values. The previous owner assertion remains preserved separately, with its field label corrected. No raw source was modified, and canonical/training/backtest/scanner/production promotion remains disabled.

Independent reviewer confirmation of this adjudication remains required before Issue #4 closure.
