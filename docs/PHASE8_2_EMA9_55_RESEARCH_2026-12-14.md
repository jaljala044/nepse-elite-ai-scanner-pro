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

## Owner-provided strategy details and implementation boundary

The exact original December 9 prompt file was not located in the accessible
repository/library search. The earlier supplied research notebook and ZIP
manifests were hash-checked in the owner comment on Issue #633; that review
found no explicit EMA9/55 reference calculation in the notebook source. The
following additional rules are retained from the owner's subsequent ChatGPT
strategy specification, not inferred from external data:

- Daily volume must be at least 10,000 shares.
- Exclude illiquid conditions, news spikes and un-cleared earnings/AGM/bonus/
  split/corporate-action windows.
- Do not chase a next-session opening gap greater than 3% above the confirmation
  close.
- The manually selected stop must be below the owner-confirmed support level
  or below EMA55; the selected basis is explicit.
- The manually selected target must provide at least 1:2 reward/risk.
- A trailing stop must be explicitly confirmed; this module does not invent a
  trailing distance or auto-adjust a stop.
- Exit review is triggered by a completed close below EMA55 or a separately
  confirmed breakdown.

The code now implements a two-stage research boundary:
1. observe_daily checks crossover, completed confirmation, manual support,
   range/resistance attestations, calendar completeness and next-session
   scheduling. It does not use future bars.
2. qualify_next_session_entry runs only after the scheduled session open is
   observed. It checks the exact session date, <=3% opening gap, confirmation
   confirmation-day volume >=10,000 bound to the exact completed candle date,
   explicit liquidity/news/corporate-action clearances, a manually placed stop
   below support or EMA55, a manual target >=2R, and explicit trailing-stop
   confirmation.
3. evaluate_exit_condition reports a completed close below EMA55 or a
   confirmed breakdown. It never submits or places an order.

Still not automated: support/resistance detection, liquidity classification,
news-spike detection, event-calendar clearance, stop offset selection, target
selection and trailing-stop mechanics. These must be supplied as explicit
human/upstream evidence. Missing attestations fail closed. The original prompt
file remains unavailable; this is a documented owner-chat specification, not
proof that the missing source artifact was recovered.

Accordingly:
- `action` remains `NO TRADE` in every function.
- No probability, fill assumption, auto-order, backtest performance claim or
  production recommendation is emitted.
- Next-session open is a reference price, not a guaranteed fill.
- A completed setup or entry-filter match is not a trade authorization.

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
