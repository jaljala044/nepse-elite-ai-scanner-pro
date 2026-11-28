# NEPSE Session Calendar — Official Price/Volume Open-Session Certification (2026-11-29)

Priority-queue item 2 (P1 calendar), phase P4.11.9 on branch
`p4114/2024-post-boundary-lifecycle-cohort` (PR #469). Follows the
2015–2025 holiday-closure certification (previous commit on this branch).

## Discovery

NEPSE's official `nots/nepse-data/today-price` endpoint accepts a
`businessDate` parameter and returns the **full-market** price/volume list for
that date (~325–353 securities per session). Retention is roughly the last
twelve months: dates before ~2025-11-27 return HTTP 500 "Searched Date is not
valid"; dates inside the window return either the security list (trading day)
or an empty `content` array (non-trading day). Weekend dates inside the window
return empty content, not errors — making this a complete primary open/closed
oracle for its retention period.

## Capture

New script `backend/capture_nepse_price_volume_history.py` captured every
calendar date 2025-11-27 → 2026-11-27 (366 days) via the authenticated
`nepse_client` flow. Raw response bytes preserved per date with SHA256:

- `data/evidence/raw/nepse/price-volume-history/2026-11-29/<date>-response-body.bin`
- `capture-report.json` + `SHA256SUMS`; 0 request errors, all origins verified
  `nepalstock.com.np`.

## Adjudication

| Outcome | Days |
|---|---|
| `content` rows > 0 (official trading day) | 229 |
| `content` empty (non-trading day) | 137 |

Cross-check against the calendar:

- All 229 trading days were `project_accepted_open` → **upgraded to
  `verified_open`** with `source_id=NEPSE_OFFICIAL_PRICE_VOLUME_HISTORY`,
  per-date `evidence_uri` (the exact `businessDate` request URL), per-date
  `raw_evidence_sha256`, capture `retrieved_at_utc`, and row counts in notes.
- All 137 empty days were already `verified_closed` /
  `verified_exceptional_closed` (holiday API + exceptional closures) or
  non-candidate weekend dates absent from the calendar.
- **Zero conflicts**: no `project_accepted_open` date returned empty content,
  and no trading day was missing from the calendar.
- Every schedule-candidate date inside the retention window is now
  exchange-certified — no remaining unverified candidates in
  2025-11-27 → 2026-11-27.

## Calendar state after P4.11.9

| Status | Count |
|---|---|
| verified_open | 229 |
| verified_closed | 489 |
| verified_exceptional_closed | 1 |
| project_accepted_open | 3,401 |
| **Total** | **4,120** |

Verified (exchange-certified) dates: **719** covering all of
2025-11-27 → 2026-11-27 plus 2015–2025 holiday closures.

## Validation

- `load_calendar`: 4,120 entries, all verified-row constraints pass.
- 63 calendar/policy/snapshot/feature/readiness/trusted-artifact unit tests
  pass. (`test_source_collector_policy` still fails on missing `httpx` —
  pre-existing environment issue, unrelated.)

## Backup

`backups/2026-11-29-pre-p4119/nepse_session_calendar.csv` (4,120-row state
with 449 holiday closures, before open upgrades).

## Remaining calendar work

- 3,401 `project_accepted_open` rows (2011-01 – 2025-11) still
  ShareSansar-derived. The price/volume endpoint cannot reach them; options
  are per-security `security/floorsheet/{id}?businessDate=` captures (official,
  per-company — feasible for a small set of continuously-traded securities to
  certify dates where they have contracts), or acceptance of the baseline for
  pre-retention history.
- `nepse-session-calendar-candidates-2026.csv` (198 rows) and
  `nepse_calendar_evidence_leads_2026.csv` (19 leads — all now superseded by
  certified rows; statuses can be reconciled).
