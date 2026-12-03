# F01 — Correction Population Reconciliation (Agent 3)

Date: 2026-12-03. Sources inspected:

- Agent-10 ledger v5 CSV `agent10_correction_request_ledger_v5_2026-12-03.csv`
  @ `23eaa1d3` (PR #67 successor) — 1,489 data rows.
- Agent-10 PR #77 @ `0fd0d7b0` (master-data repo) — L5 owner review
  package `agent10_l5_owner_review_package_2026-12-03.csv` (1,397
  records) and correction-impact artifact
  `agent10_l5_correction_impact_2026-12-03.csv` (1,418 staged
  corrections / 1,167 candles / 247 symbols).
- Agent-3 `correction_impact.load_correction_ledger` @ branch head.

## Record-level set comparison (cell = symbol|trade_date|field)

| Population | Count | Relation |
|---|---|---|
| Ledger v5 rows | 1,489 | superset |
| Agent-3 accepted proposals | 1,423 | ledger − 66 rejected |
| Agent-3 rejected | 66 | 60 `turnover` field + 6 empty `original_value` |
| Agent-10 owner review cohort | 1,397 | ⊂ Agent-3 accepted |
| Agent-3 accepted − owner cohort | 26 | FAIL-72 verified-field candidates + REBIND_SINGLE_SOURCE rebinds not in the staged owner cohort |
| Agent-10 impact staged corrections | 1,418 | ⊂ Agent-3 accepted |
| Agent-3 accepted − impact | 5 | SKBBL 2014-09-18 cells — pre-2015, out of impact-sim scope |

Every difference is explained:

1. **66 Agent-3 rejections** — all carry
   `admission_status=PROPOSED_REPAIR_PENDING_RELEASE_GATE`, proving
   PROPOSED status alone cannot bypass field/identity validation:
   - 60 rows have `affected_field=turnover`. The canonical OHLCV
     schema carries no turnover field (Agent-8 certification notes
     agree: turnover is a separate dimension,
     SOURCE_TURNOVER_MISSING / PRESENT_NOT_CARRIED, never VERIFIED).
     Price-field replay cannot consume them.
   - 6 rows (AHPC, population `fail72_verified_fields`) have empty
     `original_value` — non-numeric, rejected.
2. **26 proposals outside the owner cohort** — `fail72_verified_fields`
   population (FAIL-72 verified field candidates, e.g. MERO/MEROLAG,
   AHPC) plus `REBIND_SINGLE_SOURCE` rebinds (SKBBL 2014-09-18).
   These are valid research candidates but were never part of the
   1,397-record owner review package.
3. **5 cells outside impact scope** — SKBBL 2014-09-18 (pre-2015
   reference-only; `in_scope_2015plus` gate excludes it from the
   impact simulation but the proposal remains visible for research).

## Disposition classes inside the 1,423

Ledger `population` values: `open_field_repair_archive` 560,
`ato_repair_candidates_chukul` 518, `fail72_verified_fields` 303,
`ato_repair_candidates_chukul+fail72_verified_fields` 47,
`ledger_anomaly_repair+revalidated221_sharehub` 33,
`fail72_verified_fields+ledger_anomaly_repair` 12,
`open_field_repair_archive+revalidated232_official` 11,
`revalidated221_sharehub` 2, `ledger_anomaly_repair` 2,
`sypnl_close_suspect` 1.

Valid staged research candidates = the 1,397 owner-cohort cells plus
the 26 verified-field/rebind proposals = 1,423. Invalid geometry,
incomplete-evidence and pre-2015 reference-only records are already
excluded upstream by Agent-10 dispositions and by this loader's
field/status/value checks.

## Restrictions verified

- `admission_status` must be a PROPOSED-class value; `ADMITTED` rows
  are rejected outright.
- Only price fields {open, high, low, close} and `volume` are
  replayable; `turnover` and unknown fields fail closed.
- Conflicting proposals for the same cell are never applied.
- All outputs carry `admitted_records: 0` and
  `research_only`/`research_replay_corrections_unadmitted` labels.
