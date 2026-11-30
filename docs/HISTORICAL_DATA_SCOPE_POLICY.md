# Historical data scope policy (2026-11-30)

User-directed scope revision: prioritize completion of historical evidence from January 1, 2015 onward as the primary research and acquisition target. Retain rolling three-year operational and five-year research/training windows as separate use-case requirements. Preserve all existing 2011–2014 data and evidence as optional archive; defer new recovery work for that period unless explicitly requested. This is a scope decision, not evidence admission or release approval.

## Windows and priorities

- P0: latest three calendar years, ending at the requested point-in-time cutoff, for operational historical coverage; latest five calendar years preferred for research and training. Evaluate actual applicable trading sessions, not calendar-day counts or fixed 252-session multiples.
- P0: independently reviewed calendar admission, OHLCV integrity, source rights, broker identity and completeness; retain 120/252-session use-case checks.
- P0: resolve all remaining historical date dispositions from 2015 onward, including 2016–2020 gaps; do not deprioritize them solely because they fall outside rolling windows.
- P1: backtesting and training readiness, subject to all existing evidence gates.
- Deferred: 2011–2014 recovery. Never delete or rewrite prior evidence solely because of scope.

## Baseline and evidence

The canonical calendar blob c5fe82bea1796fd14a004878c1c7178a75c0bf31 contains 3,630 project_accepted_open rows: 910 before 2015 and 2,720 from 2015 onward; 40 verified_closed and one verified_exceptional_closed are retained. These are baseline counts, not proof of trading or expected future coverage. The latest 2026-11-30 recovery pass in PR #488 reports dated session evidence for 2,716/2,720 retained dates, including nine new open candidates; four dates remain unresolved and zero sessions were canonically admitted. This is calendar/session evidence coverage, not complete OHLCV coverage or contract-level floorsheet evidence. PR #486's 2015+ annual floorsheet report separately sums to 2,666/2,720 dates with positive contract evidence, 53 unknown, one conflict, 230 official-evidence dates, zero multi-source dates, and zero canonical approvals. These evidence classes must remain separate and must not be combined into one completion percentage. Aim for independently supported disposition of every baseline date, including evidence-backed closure corrections where appropriate, rather than forcing all dates to be open. Recompute from current evidence for each run.

## Implementation acceptance

- [ ] Define explicit as-of date, inclusive window boundaries, leap-day handling, and applicable per-instrument lifecycle and suspension boundaries.
- [ ] Keep indicator warm-up and strategy-specific minimum histories separate; include earlier evidence when required by causal warm-up. Do not silently relax model-training history or coverage thresholds.
- [ ] Report coverage and missing/unknown/conflicting dates separately for operational, research and extended windows. Never infer a verified session from a weekday, file existence or scope inclusion.
- [ ] Ensure pre-2015 gaps alone do not block an otherwise eligible in-scope window; preserve fail-closed behavior for missing evidence inside the required window and warm-up.
- [ ] Preserve source authenticity, rights, point-in-time availability, lifecycle, corporate actions, independent admission, release gates, OHLCV/broker coverage and chronological holdout checks.
- [ ] Test cutoff boundaries, leap dates, recently listed securities, suspensions, warm-up, unresolved dates and look-ahead prevention; propagate scoped readiness to APIs, scanner, broker analytics, backtesting, training, web and Android.
- [ ] Recompute readiness only from validated evidence. No automatic canonical promotion or model training.

This policy does not modify canonical calendar data or runtime eligibility by itself. Implementation and independent review are tracked in Issue #20. Evidence PRs #485 and #486 remain subject to their own review requirements.

## Read-only audit command

From backend/:

```bash
python -m app.historical_scope --calendar ../data/reference/nepse_session_calendar.csv --as-of 2026-11-29T20:30:00Z --output /tmp/nepse-scope-report.json
```

Use the actual decision cutoff for each run. Output binds the calendar SHA-256, distinguishes unresolved dates and schedule-only non-sessions, and never authorizes training or canonical admission. Lifecycle/strategy warmup sufficiency and consumer integration remain separate work.
