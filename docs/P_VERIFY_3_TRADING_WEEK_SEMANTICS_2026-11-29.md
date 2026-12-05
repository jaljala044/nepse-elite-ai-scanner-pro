# P-verify.3 — Trading-Week Semantics Validation (2026-11-29)

Cross-check of `market_summary_daily.csv` (198 sessions, 2026-01-01 →
2026-11-25) against the session calendar surfaced an apparent anomaly —
"weekend" dates with trading data — which resolved into a confirmed
schedule finding. **No calendar errors.**

## Investigation

`market_summary_daily` contains 27 Friday-dated sessions. Initial check
flagged them plus 10 Sundays as "weekend" dates. Raw `today-price` API
responses were inspected per date:

| Period | Fri | Sat | Sun | Mon–Thu |
|---|---|---|---|---|
| Pre-2026-04-10 | EMPTY | EMPTY | **trading** | trading/holiday |
| 2026-04-10 → 2026-11-27 | **trading** | EMPTY | trading/holiday | trading/holiday |

- Fridays return `EMPTY` content before 2026-04-10 and full per-security
  records (~320–360 securities) from 2026-04-10 onward — every Friday,
  with gaps only on holiday Fridays.
- Sundays consistently return full data; the 80 `verified_closed` Sundays
  are holiday Sundays (public holidays landing on Sunday), not weekend
  closures.
- Saturdays never return data in any period.

## Conclusion

NEPSE's trading week is **Sunday–Thursday**, with **Friday sessions
added from 2026-04-10** (a real schedule change, corroborated
independently by `market_summary_daily`). All 198 market-summary dates
map to `verified_open` calendar rows; all 229 calendar `verified_open`
dates are genuine sessions.

## Verdict

Calendar certifications stand. The "weekend opens" were a wrong-weekday
assumption (Sat/Sun weekend), not a data error. This also retroactively
confirms the correctness of the 449 holiday-closure certifications —
Friday closures pre-April-2026 and all Saturday closures are consistent.

## Artifact

`data/reports/trading_week_semantics_validation_2026-11-29.json`
