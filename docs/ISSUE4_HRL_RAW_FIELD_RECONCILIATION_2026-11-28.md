# Issue #4 — HRL 2026-11-19 Option A owner adjudication (2026-12-20)

The project owner explicitly selected **Option A** on 2026-12-20: adopt raw Low 480.00 and retain 483.90 as Close. This supersedes the prior pending A/B/C decision request; it does not authorize raw-source edits or downstream promotion.

Both pinned project archives agree on Open 483.00, High 488.00, Low 480.00, Close 483.90 and Volume 49,184:

| Source | Commit | CSV line | File SHA-256 |
|---|---|---:|---|
| History Starter | `6b8042e6602efad678743fd585c9b1f960dd0d4a` | 935 | `2aaac3df4b8bf236d1d1864fc5af96e6548eac95dc20c23f97cec82d0c972db3` |
| SMC Data | `ef9e217cd143f840ab22521b51293284d8e7a063` | 654 | `371f9c06df7fb81309db7d86b529818fc796621799f6f68d1c994eed68b82662` |

The preserved NEPSE response SHA-256 is `5ceaa80c64abeffb80dc249764fac8a39313c9f820cbc1fd8054f67e92adff8d`. It confirms High 488.00, Low 480.00, Close 483.90, Volume 49,184 and 420 trades; Open is omitted by that endpoint and supported by both pinned archives.

The prior project assertion `open=483.00, low=483.90` remains preserved as historical context and is now classified as a field-label error: 483.90 is Close, not Low. The research-ledger disposition is `resolved_with_owner_authorized_field_mapping`, with independent review approved by `yagya18124-cyber` on PR #778 at exact head `edfded303f6c7f5d7d5aed772a000aa50439b344`.

**Safety boundary:** no raw source rows are modified; no canonical, training, backtest, scanner, production or AI/BUY promotion is authorized. Independent review is required before Issue #4 closure.
