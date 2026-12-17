# Phase 8.2 — Independent daily EMA 9/55 research

Base: Agent 8 PR #623, 7710cf731e53fb9c1619aba2df5c15e7c8ca198f.
Research-only. No changes to composite scores, public APIs, historical
admission or production gates.

## Original owner rules — baseline only

- Daily timeframe.
- Sideways/range-bound daily context.
- EMA 9 crosses above EMA 55.
- Crossover at a manually confirmed support zone, not resistance, within the
  owner's stated approximately 2–3% support proximity. Broken support fails.
- Completed daily candle closes above EMA 9.
- Entry on the next verified trading day; record the observed open only when
  available, without assuming a fill.
- Exit at first resistance, on a trailing stop-loss, or on a completed daily
  close below EMA 9.

No additional filters are permitted in the baseline: no arbitrary volume
threshold, liquidity/news/corporate-action screen, opening-gap cap, minimum
reward/risk requirement, extra stop/target rules, RSI/MACD, SMC, Wyckoff,
Minervini, broker-flow or sector filter. Optional execution analysis must not
change the original technical result.

Support, first resistance and trailing-stop observations are manual/external
inputs. This module does not invent levels, trailing distances, stop changes
or orders.

## Calculation boundary

EMA uses an SMA seed and recursive alpha 2/(period+1); this is a documented
implementation convention, not evidence of the original chart platform's
seed convention. At least 56 completed daily observations are required to
observe both sides of a 9/55 crossover. Rows after `as_of` cannot affect the
result. The supplied verified-session calendar must match observed sessions
through the cutoff and include the next session. The latest candle must be
explicitly attested complete.

The next-session qualifier records only the exact scheduled date and observed
open. The exit evaluator reports caller-supplied first-resistance or trailing
stop triggers, or a completed close below EMA 9. It never submits an order.

Publication timestamp, corporate actions, identity, source rights, PIT
eligibility and exchange-calendar authenticity remain upstream evidence gates.
Synthetic fixtures are not historical market performance. The original prompt
file itself remains unavailable; this is a documented chat-specified rule
contract, not proof that the original artifact was recovered.

## Tests

From backend:
```sh
python -m unittest discover -s tests -p 'test_ema9_55_research.py' -v
```

Tests cover crossover/confirmation, support proximity, next-session open
recording, no extra filters, and the original first-resistance/trailing-stop/
completed-close-below-EMA9 exit triggers. Production HOLD, AI/BUY disabled,
admissions unchanged. Historical source qualification and real backtest
validation remain blocked.
