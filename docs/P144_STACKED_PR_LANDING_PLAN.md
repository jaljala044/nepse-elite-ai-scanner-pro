# P144 — Stacked PR landing plan — 2026-12-01

Live state verified via GitHub API on 2026-12-01:

| PR | Branch | Head | Base | State |
|---|---|---|---|---|
| #469 | `p4114/2024-post-boundary-lifecycle-cohort` | `e86b94de5bdd` | `main` (`e2e28960`) | open, draft-ish, review findings addressed, CI green |
| #471 | `feat/p4-11-4-first-trade-cohort-20261128` | `3cc959094034` | `main` (`2024592d`) | open, **superseded by #469** |
| #529 | `fix/nimb-sail-identity-provenance-p141` | `6ffe51dc` + merge `38879ed0` | `p4114/2024-post-boundary-lifecycle-cohort` | open, zero reviews |

## Dependency analysis

- #529 is stacked on #469's branch because it edits
  `nepse_equity_lifecycle_coverage_input_2026-11-26.csv` (SAIL row), which
  #469 heavily rewrites. Merging #529 into `main` first would conflict or
  regress #469's lifecycle corrections.
- #529's base branch head moved `0e8aaee0 → e86b94de` (merge of main).
  The merge `38879ed0` on the #529 branch already incorporates
  `e86b94de`; the only overlapping file
  (`NEPSE_AI_MASTER_PROGRESS_REGISTER_2026-11-25.md`) merged cleanly —
  both append-only entries preserved.
- #471 duplicates two event IDs and two coverage rows already in #469
  with equivalent (shorter-note) wording. Its base is an older main and
  its lifecycle CSVs are stale (ACLBSL/ADBL/AHL still `unverified`).

## Required landing order

1. **#469 → main** (after human review/approval). Contains the corrected
   lifecycle semantics, capture-integrity gates and the NMLBBL/SMPDA rows.
2. **#471 — close unmerged** once #469 lands (owner action; content is
   fully subsumed — the alternate note wording is not worth a conflicting
   second merge). Until then it must not be merged.
3. **#529**: after #469 merges to main, retarget #529's base to `main`
   (GitHub will show only the P141 delta) — or, if #469 is still open,
   keep it stacked; the branch already contains `e86b94de` so it is
   current either way. The diff vs #469 head is exactly the 12-file P141
   changeset plus this P144 review-fix commit.

## Conflict notes for whoever lands second

- `nepse_equity_lifecycle_coverage_input_2026-11-26.csv`: #529 changes
  only the SAIL line; #471 changes NMLBBL/SMPDA lines — no line-level
  overlap with #529, but #471 vs #469 DO overlap on those rows.
- Progress register: append-only; trivial conflict resolution (keep both
  entries) if branches diverge.
- No event-ID duplication risk as long as #471 is not merged.

## What I did NOT do

- No merges, no retargeting of #529's base (stacking is correct while
  #469 is unmerged), no closure of #471 (owner decision), no self-review
  posted as approval.
