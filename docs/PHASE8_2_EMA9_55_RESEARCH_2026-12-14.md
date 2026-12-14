# Phase 8.2 — Independent daily EMA 9/55 research reference

Base: Agent 8 PR #623, `7710cf731e53fb9c1619aba2df5c15e7c8ca198f`.
Branch: `chatgpt/phase8-ema9-55-research`.
This is a research-only child of #623. It does not change composite scoring,
public APIs, trade authorization, production gates, or canonical admission.

## Owner strategy conditions preserved

The recoverable owner instructions specify:

1. Daily candles only.
2. EMA 9 has already crossed above EMA 55 and remains above at the latest
   completed observation.
3. A completed daily candle after the crossover closes above EMA 9.
4. Entry is scheduled for the next verified trading session, not the
   confirmation close. The next session's actual open/fill is not known yet.
5. The market context must be sideways/range-bound and not near resistance.
6. Price must be at a manually confirmed support reference or no more than
   3.0% above it. The support reference is supplied by the reviewer; this
   module does not invent support levels.

The reference accepts explicit context attestations and a support reference
price. It does not infer range boundaries, resistance proximity or support
from OHLCV. The 3.0% ceiling is the owner's stated maximum; no extra lower
bound is imposed.

## Explicitly blocked strategy details

The exact full December 9 prompt file was not located in the accessible
repository/library search. The earlier supplied research notebook and ZIP
manifests were already hash-checked in the owner comment on Issue #633; that
review found no explicit EMA9/55 reference calculation in the notebook source.
Those prior artifacts are not rerun or replaced here.

Exit descriptions in retained project context conflict: one version describes
first meaningful resistance / trailing stop / completed close below EMA 9;
another later strategy note describes close below EMA 55 or breakdown. The
exact authoritative exit rule is therefore blocked. Stop placement, target
calculation and the exact reward/risk threshold also lack a single
source-verified specification. Later notes mention volume, gap-up and
corporate-action/news exclusions, but the exact original numbered prompt was
not recovered. This reference does not silently add those rules.

Accordingly:
- `action` is always `NO TRADE`.
- No probability, stop, target, exit order or performance claim is emitted.
- `exit_rules_status` is `BLOCKED_ORIGINAL_SPECIFICATION_CONFLICT`.
- `stop_target_status` remains blocked.
- A completed setup-condition match is not a trade authorization.

## Calculation and input contract

- EMA uses an SMA seed and alpha `2 / (period + 1)`; this is a documented
  reference convention, not a claim about the original chart platform.
- At least 56 completed daily observations are required to evaluate both
  sides of a 9/55 crossover.
- Rows are cut off at `as_of`; future rows cannot alter the result.
- The supplied verified-session calendar must match every observed session
  through the cutoff and include the next session to schedule entry.
- The latest candle must be explicitly attested complete.
- Support distance is `(latest_close / support_reference_price - 1) * 100`.
  Values below support or above 3.0% fail the support condition.
- Range-bound and not-near-resistance inputs must be explicit booleans.
- Source lineage, rights, timestamps, corporate actions, PIT eligibility,
  volume/liquidity and exchange-calendar authenticity remain upstream gates.

## Synthetic tests

The independent suite covers EMA seed/recursion, active crossover, completed
confirmation, next-session scheduling, support distance (including the exact
3.0% boundary), broken support, range/resistance attestations, incomplete
candles, look-ahead exclusion, warm-up, duplicates, missing calendar sessions,
and malformed values.

Run from `backend/`:

```sh
python -m unittest discover -s tests -p 'test_ema9_55_research.py' -v
```

Synthetic fixtures are not historical market performance. The owner-supplied
historical gate remains blocked: prior review recorded 1/27 payload files
verified, zero reviewed records/symbols and zero admissions. No new historical
collection was performed.

## Existing CI inheritance

The parent PR #623 already had the same three hosted workflow failures
(15 backend test failures plus the integrated-audit artifact not being
produced). PR #624 inherits that base state. This child does not modify those
unrelated admission/audit tests or claim the parent CI is repaired. The
targeted EMA test result must be read separately from the inherited full-suite
failures.

Production HOLD. AI/BUY disabled. Admissions remain zero. No merge/deploy.
Additional expenditure: $0.
