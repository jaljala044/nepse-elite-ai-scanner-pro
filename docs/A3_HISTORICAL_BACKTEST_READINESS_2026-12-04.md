# Agent 3 — Historical Backtest Readiness (2026-12-04)

Prepared execution path for real historical backtesting. NOTHING
below executes qualified performance until Agent 8 delivers ALL of:
`eligible_records > 0`, authenticated admission approval
(p166.v1 attestation or owner-equivalent), verified generation
identity, complete provenance + integrity manifests.

## Preconditions (hard gates — all required)

| # | Requirement | Verified by |
|---|-------------|-------------|
| 1 | `eligible_records > 0` | `canonical_history_consumer.inspect_release_bundle` |
| 2 | Authenticated approval | `verify_release_gate_approval` (p166.v1 HMAC or trusted keyring) |
| 3 | Generation identity | `payload_roots` + `payload_sha256` full-file verification |
| 4 | Provenance/integrity manifests | payload hash re-check at read time (TOCTOU guard) |
| 5 | Revocation check | `release_gate_revocations.json` consumer-side verification |

Any failure -> `BLOCKED_EXTERNAL` with exact reasons. No fallback,
no partial admission.

## Execution commands (post-qualification)

```bash
cd backend
PYTHONPATH="../../nepse-smc-data" python3 - <<'PY'
from app import historical_backtest_runner as hbr
out = hbr.run_certified_historical_backtest(
    bundle_json="<agent8-bundle>/staging_bundle_<gen>.json",
    repo_root="<master-data-repo>",
    approval_path="<repo>/evidence/release_gate_approval.json",
    keyring_path="<secure>/operator_keyring.json",
    decision_cutoff="<asof ISO8601 — REQUIRED>",
    symbols=None,            # or explicit eligible symbol set
    start_date=None, end_date=None,
    partitions=("out_of_sample",),   # train/validation opt-in only
    round_trip_cost_pct="0.4",
    round_trip_slippage_pct="0.2",
    sellable_after_sessions=2,
    suspensions=<agent4/ca suspension windows>,
    signals=<verified PIT signals>)
print(out["status"], out.get("reasons"))
PY
```

`suspensions` accepts the Agent-4 suspension-ledger format
(`{symbol, start_date, end_date}`) once verified entries exist;
`signals` must carry verified PIT provenance — the runner never
mints signals.

## Acceptance criteria for a qualified run

- `status == "RESEARCH_COMPLETE"` AND consumer verdict
  `admission_allowed == true`.
- `bars_source.result_label == "HISTORICAL_RESEARCH"`;
  `production_promotion_allowed == False`; `admitted_records == 0`.
- `quarantined_rows` reported; duplicate/OHLCV integrity reasons
  empty.
- All four horizons present in `horizon_results`; each replay
  reports `performance_claimed == False`.
- Suspended sessions produce `entry_session_suspended` /
  `no_tradeable_exit_session` rejections, never fills.
- Output archived with bundle sha256, consumer verdict, runner
  version `a3-historical-backtest-runner-1.0.0`, methodology
  `p3-backtesting-engine-2.0.0`.

## Current state (2026-12-04)

Latest inspected Agent-8 generation `rel-2026-12-03w_2026-12-03x`:
`eligible_records=0`, `gate:unsigned_approval` (legacy plaintext
binding vs required p166.v1). Runner correctly returns
`BLOCKED_EXTERNAL`. Awaiting successor generation.
