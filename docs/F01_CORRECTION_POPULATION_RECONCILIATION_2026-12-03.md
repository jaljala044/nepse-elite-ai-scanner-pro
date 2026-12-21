# F01 — Correction Population Reconciliation (Agent 3)

Date: 2026-12-03 (revised after acceptance-defect patch; re-verified @ head with excluded-21 separation).
Sources inspected:

- Agent-10 ledger v5 CSV `agent10_correction_request_ledger_v5_2026-12-03.csv`
  @ `23eaa1d3` (PR #67 successor) — 1,489 data rows.
- Agent-10 PR #77 @ `0fd0d7b0` (master-data repo) — L5 owner review
  package `agent10_l5_owner_review_package_2026-12-03.csv` (1,397
  records) and correction-impact artifact
  `agent10_l5_correction_impact_2026-12-03.csv` (1,418 staged
  corrections / 1,167 candles / 247 symbols).
- Agent-3 `correction_impact.load_correction_ledger` @ branch head.

## Population accounting — all figures reconcile to 1,489 ledger rows

The `population` dispositions below describe **all 1,489 ledger
rows**, not the accepted subset:

| population | rows |
|---|---|
| open_field_repair_archive | 560 |
| ato_repair_candidates_chukul | 518 |
| fail72_verified_fields | 303 |
| ato_repair_candidates_chukul+fail72_verified_fields | 47 |
| ledger_anomaly_repair+revalidated221_sharehub | 33 |
| fail72_verified_fields+ledger_anomaly_repair | 12 |
| open_field_repair_archive+revalidated232_official | 11 |
| revalidated221_sharehub | 2 |
| ledger_anomaly_repair | 2 |
| sypnl_close_suspect | 1 |
| **total** | **1,489** |

Loader output on the real ledger (verified by execution):

- `total_rows` = 1,489
- `accepted_proposals` (inventory-visible) = **1,423**
  - `replay_eligible` = **1,397** — exactly the Agent-10 unsigned
    owner review package population (1,418 staged = 1,397 + 21
    invalid-geometry experiments, per
    `agent10_l5_excluded_21_keys_2026-12-03.json` @3fad0e9c)
  - `inventory_only` = **26** — two distinct classes:
    - 5 SKBBL 2014-09-18 cells: `chronology_status=pre_2015_reference`,
      `lifecycle_eligibility=pre_2015_reference`,
      `value_binding=REBIND_SINGLE_SOURCE` (historical-scope and
      source-binding restrictions block replay)
    - 21 `REJECT_INVALID_GEOMETRY` experiments (AHPC/MERO/SPDL/SKBBL
      cells whose ORIGINAL candles violate OHLC geometry — excluded
      via `excluded_keys_path`, blocker
      `agent10_excluded_invalid_geometry_experiment`)
- `rejected_rows` = **66**
  - 60 `turnover`-field rows — canonical OHLCV schema carries no
    turnover dimension (SOURCE_TURNOVER_MISSING / PRESENT_NOT_CARRIED
    per Agent-8 certification); classified inventory-ineligible at
    field level, rejected here because turnover values are empty
    non-numeric in those rows
  - 6 AHPC `fail72_verified_fields` rows with empty `original_value`

Cross-artifact comparison (cell = symbol|trade_date|field):

- Agent-3 replay-eligible **1,397** == Agent-10 owner review package
  **1,397**.
- Agent-10 impact artifact **1,418 staged** is not the replay-eligible
  population: it consists of **1,397 replay-eligible** cells plus **21
  invalid-geometry experiments** explicitly excluded by the owner
  excluded-21 artifact.
- Agent-3 inventory-only **26** = 5 pre-2015 reference cells + 21
  invalid-geometry experiments. Neither group is replay-eligible.
  The 1,397/1,418 distinction is preserved; no excluded experiment is
  counted as an accepted correction.
- Every rejected row carries
  `admission_status=PROPOSED_REPAIR_PENDING_RELEASE_GATE`, proving
  PROPOSED status alone cannot bypass field/identity/provenance
  validation.

## Restrictions enforced by the loader (acceptance patch)

Replay eligibility requires ALL of: field ∈ {open,high,low,close,
volume}; `chronology_status=session_verified`;
`lifecycle_eligibility=in_scope_2015plus`;
`calendar_status=VERIFIED_OPEN`;
`corporate_action_restrictions` explicitly set to `none` or
`none_known` (empty/missing values are blocked);
`price_basis` ∈ {raw, unadjusted};
`value_binding=PRIMARY_VALUE_MATCH`;
`replacement_verified=VERIFIED_BYTES`; valid ISO date; positive
prices / nonnegative volume; both source hashes present.

`load_correction_ledger` additionally accepts `excluded_keys_path`
(Agent-10 excluded-21 artifact): matching cells are demoted to
inventory_only and counted as `excluded_invalid_geometry` — the
1,397 staged corrections and 21 invalid-geometry experiments remain
separate populations. `corporate_action_restrictions` must now be
EXPLICIT (`none`/`none_known`); a missing value blocks replay.

`replay_with_corrections` additionally: applies only
`replay_eligible` records; verifies the bar's existing value equals
the ledger `original_value` before replacement (mismatches reported,
never overwritten); validates resulting OHLC geometry and
nonnegative volume, reverting all of a bar's corrections on
violation. Inputs are never mutated; outputs carry
`research_replay_corrections_unadmitted` and `admitted_records: 0`.
