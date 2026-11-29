# P4.11.16–P4.11.25 — Data Validation & Evidence Execution (2026-11-29)

Branch `p4114/2024-post-boundary-lifecycle-cohort` (PR #469). This report maps the
requested P4.11.16–P4.11.25 execution list to the evidence produced in this pass.
The repository already has P4_11_16/17/18 docs for Chukul calendar/OHLCV work; this
file is the execution report for the validation task list above. Evidence was
regenerated after the concurrent commits `de20723e` (dual-source session-date
adjudication), `f4ae5457` (KMCDB first-trade correction) and `8a15052d` (7 equity
lifecycle promotions); headline gates are unchanged.

## Results

| Task | Result | Evidence |
|---|---|---|
| P4.11.16 Correct calendar regression failure | Already committed as `01ce8e7f` (`test: isolate project-accepted calendar gate from evolving evidence`). Calendar remains 4,120 unique dates; open sessions = 3,629 (`verified_open` 3,390 + `verified_exceptional_open` 2 + `project_accepted_open` 237). | `data/reference/nepse_session_calendar.csv`, `backend/tests/test_broker_context_server.py` |
| P4.11.17 Full backend CI validation | Latest local `backend/tests` discovery: **1,852 tests, 1 failure, 0 errors**. The single failure is `test_broker_batch_manifest.py::test_approved_capture_appends_to_daily_history_and_records_receipt`, a timezone-sensitive assertion (`09:00:00+05:45` vs `03:15:00+00`) that **passes under `TZ=UTC`**; not a code regression from this pass. | `data/reports/backend_ci_validation_2026-11-29.json` |
| P4.11.18 Validate lifecycle security-ID matching | `validate_equity_lifecycle_input.py`: **0 errors**, `valid_input_with_unverified_lifecycle`; `validate_security_lifecycle_event_ledger.py`: **0 errors**, `valid_event_ledger_with_uncaptured_raw_sources` (127 events); `validate_project_ohlcv_evidence.py`: **PASS**. Current register after `8a15052d`: **200 verified / 81 unverified** (119 primary, 81 secondary). The task list's "113" is stale. | `data/reports/lifecycle_input_validation_2026-11-29.json` |
| P4.11.19 Verify raw evidence hashes | `audit_source_evidence_inventory.py`: **710/710 objects verified, 0 missing/mismatched**, `canonical_promotion_allowed=false`. | `data/reports/source-evidence-inventory.json` |
| P4.11.20 Harden Chukul OHLCV validation | Structural pass over 281 symbol payloads: 271 parsed OK, 10 payload parse errors; strict OHLC high/low consistency flagged **197 files / 19,218 rows** (review flags, e.g. ADBL 2026-04-29 open 311.8 > high 311.0). Flagged low-coverage symbols detail added: BBC/BNL have **0 zero-volume bars** and many `no_chukul_bar` dates (BBC 767, BNL 2,057, NLO 2,394) — potential omissions/suspensions, not captured no-trade rows. | `data/reports/chukul_ohlcv_integrity_audit_2026-11-29.json` |
| P4.11.21 Resolve remaining lifecycle dates | **Blocked at external evidence ceiling.** Current unverified count is **81**, not 113/88. P4.11.15 already showed `listingDate` is not first-trade proof and archives end 2012 (Chukul) / ~2011 (aabishkar2). No promotions made. | `data/reports/lifecycle_unverified_ceiling_2026-11-29.json`, `docs/P4_11_15_LISTING_DATE_CEILING_ANALYSIS_2026-11-29.md` |
| P4.11.22 Validate 719 certified calendar dates | **719 certified dates validated**: 490 `verified_closed` (holiday API + one Chukul zero-volume Saturday) + 229 `verified_open` from `NEPSE_OFFICIAL_PRICE_VOLUME_HISTORY`; all have source/evidence URI/SHA-256/verified-at fields; no duplicates. Remaining uncertified baseline: 237 `project_accepted_open` (223 pre-2011 `SS_ARCHIVE` + 14 ambiguous). `de20723e` adjudicated 5 ambiguous dates via Chukul+aabishkar2 dual-source; 14 remain. | `data/reports/calendar_certified_dates_validation_2026-11-29.json` |
| P4.11.23 Recalculate 3,122 historical gap keys | Local-archive recalculation: **4,761 source gap rows, 3,121 unique symbol/date keys** (both sources 1,640; SMC-only 1,436; history-only 45) vs documented 4,762 / 3,122 / 1,640 / 1,437 / 45. Delta = −1 source row / −1 unique key / −1 SMC-only key. Caveat: local working copies are not the pinned audit commits and current calendar open sessions are 3,629 vs the original 3,630; keys remain `UNCLASSIFIED_NO_TRADE_OR_MISSING_OR_LIFECYCLE`. | `data/reports/issue5_gap_keys_recalculation_2026-11-29.json`, `data/reports/issue5_gap_keys_recalculation_2026-11-29.csv` |
| P4.11.24 Verify 80 corporate-action candidates | **80/80 candidates reproduced from Chukul raw payloads** (NPT dates): bars exist, closes/volume/overnight return/gap days match, consecutive positive-volume bars, \|return\|>20%, gap≤5d, open calendar dates. Curated cross-check: DORDI/BNHC rights confirmed (`rights_issue_confirmed_history_starter`), LBBL 3% bonus correctly not flagged, NRN 2025-11-27 remains `chukul_anomaly_official_mismatch`. | `data/reports/corporate_action_candidates_verification_2026-11-29.json`, `data/reports/corporate_action_candidates_2026-11-29.csv` |
| P4.11.25 Merge validated improvements and update scanner eligibility | Identity readiness regenerated post-`8a15052d`: **200 dated starts / 81 undated**, primary 119, secondary 81 (41 notice + 40 first-trade archive match); event ledger 127; snapshot ID matches 281/281; all admission flags remain **false** (`historical_identity_admission_allowed`, `historical_join_admission_allowed`, `corporate_action_adjustment_admission_allowed`, `canonical_universe_promotion_allowed`, `training_promotion_allowed`). | `data/reports/identity_readiness_2026-11-29.json`, `data/reports/lifecycle_unverified_ceiling_2026-11-29.json` |

## Guardrails

- No raw OHLCV, calendar, lifecycle, or corporate-action source values were modified.
- No gap was classified as a missing trade; no corporate-action adjustment was admitted.
- `canonical_promotion_allowed` and `training_promotion_allowed` remain **false** everywhere.
- Scanner eligibility remains gated: secondary lifecycle dates are context only, predecessor IDs unresolved, and corporate-action candidates await dated primary notices.
