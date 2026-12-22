# HRL 2026-11-19 — Option A owner adjudication

## Decision status

**OWNER OPTION A AUTHORIZED — FIELD MAPPING RECORDED; INDEPENDENT REVIEW APPROVED.**

On 2026-12-20, the project owner explicitly authorized Option A: adopt the source Low of NPR 480.00 and retain NPR 483.90 as Close. The historical project assertion that labelled 483.90 as Low is preserved as audit context, not silently rewritten.

- Ledger disposition: `resolved_with_owner_authorized_field_mapping`
- Independent reviewer confirmation: **APPROVED** by `yagya18124-cyber` on PR #778, exact reviewed head `edfded303f6c7f5d7d5aed772a000aa50439b344` (2026-12-21 10:43:13 UTC).
- Canonical promotion: **NOT ALLOWED**
- Training/backtest/scanner eligibility: **NOT ALLOWED**
- Raw source modification, deletion, merge or forward-fill: **NOT ALLOWED**

## Identity and evidence

- Symbol/date: `HRL` / `2026-11-19`
- Exception key: `cross_source_ohlcv_conflict:HRL:2026-11-19`

| Field | History Starter | SMC Data | NEPSE response |
|---|---:|---:|---:|
| Open | 483.00 | 483.00 | omitted |
| High | 488.00 | 488.00 | 488.00 |
| Low | **480.00** | **480.00** | **480.00** |
| Close | **483.90** | **483.90** | **483.90** |
| Volume | 49,184 | 49,184 | 49,184 |
| Trades | — | — | 420 |

Pinned archive sources:

- [History Starter row 935](https://github.com/jaljala044/nepse-history-starter/blob/6b8042e6602efad678743fd585c9b1f960dd0d4a/03_stock_charts_ohlcv/HRL_OHLCV.csv#L935), commit `6b8042e6602efad678743fd585c9b1f960dd0d4a`, file SHA-256 `2aaac3df4b8bf236d1d1864fc5af96e6548eac95dc20c23f97cec82d0c972db3`.
- [SMC Data row 654](https://github.com/jaljala044/nepse-smc-data/blob/ef9e217cd143f840ab22521b51293284d8e7a063/03_stock_charts_ohlcv/HRL_OHLCV.csv#L654), commit `ef9e217cd143f840ab22521b51293284d8e7a063`, file SHA-256 `371f9c06df7fb81309db7d86b529818fc796621799f6f68d1c994eed68b82662`.
- Preserved NEPSE response SHA-256: `5ceaa80c64abeffb80dc249764fac8a39313c9f820cbc1fd8054f67e92adff8d`; capture retrieved `2026-11-25T18:14:15.856954Z`.

The two pinned archives agree on all five OHLCV fields. The NEPSE response independently confirms High, Low, Close, Volume and 420 trades; it omits Open, for which both archives agree at 483.00.

## Owner decision and field-scoped resolution

**Option A selected:** adopt `Low = 480.00`, retain `Close = 483.90`, and preserve the earlier project assertion `open=483.00, low=483.90` as historical context now classified as a field-label error. The owner decision resolves the HRL field-mapping exception in the research ledger only.

Independent review of this adjudication and the resulting ledger is still required. This decision does not grant permission for canonical ingestion, training, backtests, scanner signals, production, or AI/BUY enablement.

## Safety and audit trail

No source row is changed, deleted, deduplicated, merged, clamped, or forward-filled. The historical project assertion remains visible alongside the owner decision and source hashes. Any future correction to a derived/canonical dataset requires a separate explicit authorization and its own provenance record.
