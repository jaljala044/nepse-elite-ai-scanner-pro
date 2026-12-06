# PR #476 tier mapping and merge-readiness — 2026-11-29

## Tier vocabulary mapping

PR #476 `research_admission_tiers.Tier` (research-only) vs
`Nepse-master-data/master_admission.py` tiers (admission pipeline):

| PR #476 tier | Meaning | master_admission tier | Relation |
|---|---|---|---|
| `VERIFIED_EVIDENCE` (A) | all hard + research + verified gates pass | `A_VERIFIED_PENDING_RELEASE` | PR #476 A is stricter (adds research_rights, verified_open, effective_lifecycle, official_fields, independent_review, independent_corroboration). A master-data Tier A record is at most PR #476 Tier B/C until those gates are evidenced. |
| `CORROBORATED_RESEARCH` (B) | hard gates pass, verified gates missing | `B_CROSS_SOURCE_VALIDATED_RESEARCH` | Closest analogue; PR #476 B still requires project_open + current_identity + independent_corroboration. |
| `EXPLORATORY_ONLY` (C) | hard gates pass, research gates missing | `C_PARTIALLY_VERIFIED_DEVELOPMENT` | Broadly equivalent "usable for research, not verified" band. |
| `QUARANTINED` (D) | any hard gate fails or explicit closure | `D_QUARANTINED` | Same semantics; PR #476 adds `explicit_closure` as a hard disqualifier. |

Invariants on both sides: `canonical_admission`, `training_admission`,
`production_signals`, and `admitted` remain `False`/`0` — no record is
promoted by either classifier.

## Merge-readiness status

- Tests: 21/21 pass (`test_research_admission_*`, `test_research_evidence_adapter`,
  `test_research_review_boundary`, `test_research_manifest_evidence`).
- Evidence path: `research_manifest_evidence.evidence_for_bar()` derives
  booleans from `verify_capture` + reference registers; rights/review/
  official-fields/corroboration remain caller-attested only (task #8 open).
- Known gap: `inventory()` callers must supply `conflicts` from a validated
  conflict ledger (hardcoded HRL tuple removed in `3f6a927e`); no production
  caller wires `evidence_for_bar` into `inventory()` yet (task #3 open).
- Review queue: `research_equity_review_queue_2026-11-29.csv` (281 symbols)
  and `research_low_overlap_row_audit_batch1_2026-11-29.csv` (10 symbols)
  are unprocessed (tasks #4/#5 open).
- Verdict: **not merge-ready** — research-only code is sound, but the
  evidence-adapter wiring (#3), attestation mechanism (#8), and queue
  disposition (#4/#5) are prerequisites before this branch can feed any
  downstream consumer.
