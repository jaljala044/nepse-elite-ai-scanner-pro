# Phase 8.2 — Independent daily EMA 9/55 research reference

Base: Agent 8 PR #623, `7710cf731e53fb9c1619aba2df5c15e7c8ca198f`.
Branch: `chatgpt/phase8-ema9-55-research`.
This is a research-only child of #623. It does not change composite scoring,
public APIs, trade authorization, production gates, or canonical admission.

## Owner-specified original strategy rules (baseline)

The baseline must reproduce only the owner's original EMA 9/55 swing rules:

1. Daily candles only.
2. Daily context is sideways/range-bound.
3. EMA 9 crosses above EMA 55.
4. The setup is at a manually confirmed support zone, not resistance, within the owner's stated approximately 2–3% support proximity. Broken support fails the setup. The module does not invent a support level or change the proximity rule.
5. A completed daily candle closes above EMA 9 after the bullish crossover.
6. Entry is the next verified trading session. The observed next-session open may be recorded when available; it is not a guaranteed fill.
7. Exit triggers are the first resistance, a trailing stop-loss, or a completed daily close below EMA 9.

No additional filters may be added to this baseline. In particular, do not impose minimum-volume thresholds, liquidity screens, news-spike filters, corporate-action windows, opening-gap caps, minimum reward/risk ratios, extra stop/target rules, RSI/MACD, SMC, Wyckoff, Minervini, broker-flow or sector filters. Separate optional execution analysis must not change the baseline technical result.

Support, first resistance and trailing-stop observations are manual/external inputs. This module does not invent support/resistance levels, trailing distances, stop adjustments or order actions.

## Implementation boundary

1. `observe_daily` checks the daily EMA 9/55 crossover, completed close above EMA 9, manually attested sideways/range context, manually confirmed support proximity, and the next verified session. It does not use future bars.
2. `qualify_next_session_entry` records the exact next-session date and observed open only. It does not apply volume, gap, liquidity, news, corporate-action, stop/target or reward/risk filters.
3. `evaluate_exit_condition` reports first-resistance and trailing-stop triggers supplied by the caller, or a completed daily close below EMA 9. It never submits or places an order.

The original prompt file itself remains unavailable; these are the user's recoverable chat-specified rules, not proof that the original source artifact was recovered. Point-in-time source qualification and historical validation remain separate gates.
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
confirmation, next-session scheduling without extra filters, support distance
(including the exact 3.0% boundary), broken support, range/resistance
attestations, first resistance, trailing-stop and completed close-below-EMA9
exit triggers, incomplete candles, look-ahead exclusion, warm-up, duplicates,
missing calendar sessions, and malformed values.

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
