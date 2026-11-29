# NEPSE Historical Data Window Policy

**Status:** Engineering policy; does not certify any source or archive as complete.

## Decision

**First operational milestone: 90–120 verified NEPSE trading sessions.** This is the minimum viable recent-history target for bringing up the first data and descriptive-analysis layer. Aim for 120; 90 is the minimum acceptable launch window. Count actual exchange sessions, not calendar days. A window that contains 90–120 dated files is not automatically 90–120 verified sessions.

Six to nine months remains a useful *recent-regime* window, but it is not sufficient as the platform's only historical memory or as the sole basis for claiming that a stock, broker, or market pattern is recurring.

The platform must preserve and use a layered history. It must not discard older valid observations merely because the operational recent window is shorter.

## Required history layers

| Layer | Target window | Intended use | Guardrail |
|---|---:|---|---|
| MVP recent | Latest 90–120 verified trading sessions | First operational data layer, recent market/stock description and initial broker-flow research | 120 preferred; 90 minimum; all dates must reconcile to the verified session calendar |
| Recent | Latest 6–9 months | Broader current-regime context and short-horizon behaviour | High recency weight; not enough alone to establish recurrence |
| Intermediate | At least 2–3 years where validated data exists | Repeated stock patterns, broker/stock relationships, multiple market conditions | Compare across regimes; do not assume all dates are sessions |
| Long-cycle | 5–10+ years where validated data exists | Long-cycle context, structural changes, rare events and regime comparison | Source quality and corporate-action history may limit usable features |
| Full archive | Every legally usable, provenance-preserved record | Research, future reprocessing and historical memory | Immutable raw layer; quarantine uncertain records rather than deleting them |

These are coverage targets, not permission to fill gaps with estimates. If a source only has 6–9 months, label its coverage honestly and use it only for analyses supported by that span.

## Different data types need different minimums

- **Daily OHLCV and indices:** retain the longest verified history available. Recent 6–9 months can support short-term context, but market-regime comparisons need multiple years and a verified session calendar.
- **Floorsheet and broker flow:** prioritize continuous, row-audited recent history first, then extend backward. A short but reconciled window is preferable to a longer archive with unknown missing sessions or duplicated contracts.
- **Corporate actions, symbol master and broker master:** preserve effective dates and historical versions. Current reference data must not be backfilled into past decisions as if it were known then.
- **Intraday data:** use only where timestamp semantics, timezone, ordering and source publication times are verified. Missing execution times remain missing.

## Recency without forgetting

The feature store and research layer should expose separate fields for:
1. recent-window statistics;
2. intermediate-window statistics;
3. long-history / regime statistics;
4. history coverage, missing-session count and data-quality status.

Models may weight recent observations more heavily, but must retain the window identity and show how much evidence supports each conclusion. Avoid a single blended score that hides a short sample or a source-quality problem.

## Evidence rules for pattern claims

- A pattern seen once is an observation, not a recurring pattern.
- A pattern seen only in the recent window must be labelled **recent / low-history evidence**.
- Recurrence claims require multiple independent occurrences, not many rows from one episode.
- Validate on chronological, out-of-sample periods. Never randomly mix future and past observations.
- Report sample count, distinct episodes, date span, market regime, data coverage and uncertainty.
- Calibrate confidence against historical outcomes; do not convert a heuristic score into a probability without calibration.
- No-lookahead applies to every feature, label, broker-flow aggregate and corporate-action adjustment. A record's event date is not necessarily its first public availability date.

## Project gate implications

A longer archive is not automatically better. The canonical dataset must pass:
- verified session-calendar reconciliation;
- immutable source snapshots and provenance;
- schema and key validation;
- duplicate and conflicting-contract quarantine;
- quantity × rate = amount checks with documented rounding tolerance;
- broker and symbol master effective-date checks;
- corporate-action-aware price handling;
- cross-source reconciliation and explicit unresolved-exception reporting.

Until the relevant gates pass, data remains research/quarantine material and must not silently enter the live scanner or a performance claim.

## Current project position (2026-11-24)

The project has multi-year OHLCV candidate archives and several floorsheet source candidates, but the prior audit found unresolved OHLCV exceptions and no fully reconciled, date-by-date official session calendar. Floorsheet candidate manifests have been inspected, but the large raw archives have not yet been fully acquired and row-audited. Therefore, neither the 6–9 month floor-sheet window nor the longer candidate archives are certified as canonical yet.

## Next implementation order

1. Assemble a verified recent window of 90–120 actual NEPSE sessions, starting with OHLCV, index and floorsheet sources; 120 is preferred.
2. Establish the date-by-date session calendar and source coverage matrix needed to prove that window's continuity.
3. Reconcile and quarantine known OHLCV invalid rows and cross-source conflicts without modifying raw snapshots.
4. Acquire only rights-cleared floorsheet files under explicit byte ceilings and verify each file against publisher-provided content hashes.
5. Validate daily floorsheet rows and control totals before canonical ingestion.
6. Extend backward whenever older valid history is available; retain it in separate intermediate/long-history layers.
7. Build recent/intermediate/long-history feature views only from gate-passed records.

## Pinned 120-date acquisition window

The initial candidate date list is now pinned at
`data/reference/nepse_observed_index_dates_2026-05-18_2026-11-24.csv`.
It contains 120 dates with observed SocrateAI index files from
2026-05-18 through 2026-11-24: 116 structurally valid/non-provisional rows,
three row-anomaly dates, and one latest provisional date. The 17 missing
weekdays in this span have separate closure evidence leads, but those leads are
not primary-exchange verified; therefore the list remains a candidate acquisition
window, not a canonical 120-session calendar.

The pinned SocrateAI floorsheet archive has a dated file for all 120 candidates
(373,773,838 bytes in the manifest inventory). The pinned Urekmazino archive
has files for 70 of those 120 candidates (63,072,255 bytes); the other 50 dates
are absent from that dataset snapshot and are reported as source-coverage gaps,
not exchange closures.

Bulk acquisition is hash-gated and date-list driven. Each raw file remains under
its repository/commit/path namespace. No missing date is synthesized, and no
raw row is merged, deduplicated, corrected or promoted by acquisition alone.


## Recent-window builder evidence gate (2026-11-29)

`backend/build_recent_history_target.py` accepts only explicit `verified_open` / `verified_closed` calendar rows. Each such row must carry:
- a source identifier and evidence URI;
- the SHA-256 of the exact raw evidence object;
- timezone-aware UTC retrieval and verification timestamps, with verification no earlier than retrieval;
- when present, a timezone-aware publication timestamp no later than retrieval.

Calendar and source-manifest dates must be canonical `YYYY-MM-DD`. The builder rejects malformed digests, missing provenance, non-UTC capture timestamps, impossible timestamp ordering, duplicate dates and boolean values passed as numeric session targets. A source file date remains inventory evidence only and cannot increase the verified-session count.

The command writes reports with exclusive file creation. Existing files and symlink destinations are refused; use a new output path for each run. This is an output-safety control, not a calendar certification. The test fixtures use synthetic evidence metadata and do not certify any live NEPSE session.
