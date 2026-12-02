# Data Validation & Verification Pass (2026-11-29)

Phase: data validation and verification across all registers touched by the
P4.11.x / P-market.x work on branch `p4114/2024-post-boundary-lifecycle-cohort`
(PR #469).

## Register validators

| Validator | Result |
|---|---|
| `validate_equity_lifecycle_input.py` | **0 errors** — `valid_input_with_unverified_lifecycle`; 168 verified / 113 unverified starts, 281 rows, crosswalk consistent |
| `validate_security_lifecycle_event_ledger.py` | **0 errors** — `valid_event_ledger_with_uncaptured_raw_sources`; 127 unique events |
| `validate_project_ohlcv_evidence.py` | **PASS** — eight adjudicated OHLCV records meet approved-provider policy |

## Unit test suite

`python -m unittest discover -s backend/tests` (CI-equivalent runner):

- **1,710 tests ran — 0 failures**
- 26 errors, all `ModuleNotFoundError: duckdb` — no cp315 wheel exists;
  local venv is Python 3.15 while CI installs duckdb on Python 3.12.
  These modules are covered by the `backend-unit-tests` workflow.
- Environment: `/tmp/nepse-venv`; `nepse_shared_validation` installed at the
  CI-pinned commit `edbdfcff`; all other `requirements.txt` deps installed.

## Cross-source evidence state (unchanged, re-verified)

- Lifecycle register: 168/281 verified (60%); 113 unverified blocked on
  pre-2015 listing evidence (API retention + archive ceilings).
- Calendar: 719 exchange-certified dates; 3,401 `project_accepted_open`
  pre-2025-11-27 rows remain below the NEPSE API retention horizon.
- Source manifest: 710/710 objects hash-verified (P4.11.10).
- Broker: floorsheet codes 100% in CDSC directory; `broker_summary` archive
  validated row-level on 2 overlapping sessions (22,591 pairs, 0 mismatch).
- Sector: 281/281 equity symbols matched to official `sectorName`
  (candidate_unverified pending dated history).

## Artifact

`data/reports/data_validation_verification_2026-11-29.json`
