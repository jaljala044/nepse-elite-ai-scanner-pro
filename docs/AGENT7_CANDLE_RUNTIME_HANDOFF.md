# Agent 7 — T17 intraday candle runtime handoff (2026-12-05)

Producer: `jaljala044/Nepse-master-data`, branch
`agent7/l5-historical-intraday-qualification`, PR #79.
Consumer runtime: `backend/app/agent7_candle_runtime.py`,
endpoint `GET /v1/research/intraday/{symbol}` (existing, unchanged).

## Pinned generation

| Artifact | Value |
|---|---|
| Candle methodology | `t17-t13-candles-1.3.2` |
| Ledger methodology | `t13-strict-timestamp-2.6.3` |
| T17 manifest SHA-256 | `48132d054874b2dd7402b909768eddcc7e2bca7bb6c27ad3d32961ee2439a0f1` |
| Ledger checkpoint SHA-256 | `a358b7d117fdfa053460e2028ebfaf0a8cbd10068a370153dbfdc6d443d5c811` |
| Producer commit | see `SOURCE_COMMIT` in `agent7_candle_runtime.py` |
| Bundled partition | `2026-11-27__yonepse_tail` (payloads byte-identical across 1.3.1→1.3.2) |
| Full archive | 207 pairs; mount read-only via `NEPSE_T17_EVIDENCE_ROOT` pointing at the producer `evidence/` tree |

Prior generations (ledger 2.6.1/2.6.2, candles 1.3.0/1.3.1) remain
immutable in producer git history; only the 166 SFCL/WNLB-affected
pairs changed between 1.3.1 and 1.3.2.

## Identity reconciliation (Agent 1 PR #85 @ 05eeadee)

G12 corrected: SFCL and WNLB reclassified `EQUITY` (listing-register
`instrumentType` authoritative), SFCLP `UNCLASSIFIED`. The 286
`RESTRICTED_INSTRUMENT_TYPE_CONFLICT` observations returned to
`VERIFIED_OC` (53,143 → 53,429); all other gates unchanged. No
UNKNOWN/NON_EQUITY symbol is EQUITY in the corrected master — no other
promotion was justified. Point-in-time and lifecycle restrictions
unchanged.

## Supported contract

- Intervals: `SESSION`, `5m`, `15m`, `30m`, `60m`. `1m` →
  `unsupported_interval` (explicitly UNAVAILABLE, never synthesized).
- Sources: `hf`, `yonepse_tail`, `mazinod13`.
- Eligibility: ledger `decision == VERIFIED_OC` AND
  `instrument_type == Equity` AND unique `security_id` match AND
  zero rounding-review/quarantined groups.
- Ambiguous-timestamp buckets are withheld (`withheld_ambiguous_buckets`);
  SESSION ties are conservatively derived from 5m tie counts.
- Missing partitions, wrong IDs, future/invalid dates, restricted
  chronology, corrupt payloads → `UNAVAILABLE` with explicit `reasons`.
- Research-only: `research_only=true`, `certified=false`,
  `admitted_records=0`, `production_promotion_allowed=false`.

## Agent handoffs

- **Agent 8**: immutable candle partitions = the 207 gz CSVs +
  `t17_intraday_manifest.json` + `t13_ledger_checkpoint.json` +
  `t13_ledger_parts/*.jsonl` at the producer head. Generation binding is
  the manifest/checkpoint SHA-256 pair pinned above; directory mounts
  are operator-owned (`NEPSE_T17_EVIDENCE_ROOT`).
- **Agent 3**: `backend/app/agent7_short_term_reader.py` —
  `session_candles()` / `candle_window()` wrap the same gated report.
  No execution assumptions: open/close are first/last executed prices;
  consumers apply their own fill model. Missing sessions stay
  UNAVAILABLE inside windows.
- **Agent 9 / frontend**: existing stock-details intraday panel already
  renders SESSION/5m/15m/30m/60m and labels 1m "(unsupported)"; withheld
  buckets surface via `withheld_ambiguous_buckets` — no competing
  chart architecture added.
- **Agent 11**: tests `test_agent7_candle_runtime.py` (6) +
  `test_agent7_short_term_reader.py` (2) cover actual sessions, all
  intervals, fail-closed inputs, mounted-payload integrity, ADBL 15m
  arithmetic and withheld-bucket accounting.

Financial: $0 additional spend. `admitted_records=0`. Production AI and
BUY remain DISABLED.
