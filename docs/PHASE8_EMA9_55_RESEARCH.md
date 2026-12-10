# Phase 8.2 — Independent daily EMA 9/55 research

Base: Agent 8 PR #623, 7710cf731e53fb9c1619aba2df5c15e7c8ca198f.
No changes to composite scores, public APIs, historical admission or production gates.

## Preserved known rules

Daily timeframe, EMA 9 and 55, bullish crossover already observed,
sideways/range-bound market context, support/resistance context.
The original complete entry, exit, target and invalidation specification
is not available in this task. No additional trading filters are introduced.
The presenter's reported 60–65% success rate is not validated performance.

## Calculation boundary

SMA seed, recursive EMA alpha=2/(period+1), minimum 56 daily closes
to observe both sides of a crossover. This is an implementation convention,
not evidence of the original chart platform's seed convention.
A later cross below or equality clears the active observed bullish cross.
This is a descriptor of indicator state, not an original exit rule.
Calendar dates are supplied by the caller, not independently certified here.
Range-bound and near-support booleans are caller-supplied research context;
no support thresholds or range classification are inferred.
Dates later than the requested cutoff do not affect the calculation.
Publication timestamp, corporate action, identity and canonical eligibility
checks must occur upstream before any PIT replay; this module alone does not
establish PIT or data certification.

## Tests

From backend:
```sh
python -m unittest discover -s tests -p 'test_ema9_55_research.py' -v
```

Synthetic fixtures only. No strategy performance, probability or actionable
signal is produced. Production HOLD, signals disabled, admissions unchanged.
Full original rule fidelity and real historical validation remain blocked
until the original rule source and qualified data are available.
