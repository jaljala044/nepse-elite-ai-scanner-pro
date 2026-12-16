# P143 — Release-gate blocker register

Date: 2026-11-30 · Repository: `jaljala044/nepse-elite-ai-scanner-pro` ·
Main at audit time: `e2e28960`. All states verified live via GitHub API;
"merged" means `merged_at` non-null — open PRs are never treated as merged.

## Live PR state

| PR | State | Head | Base | CI (exact head) | Integrated into main? | Notes |
|---|---|---|---|---|---|---|
| #522 portfolio web CRUD | open, **draft** | `1a9627f8` | main | build+unit-tests green | No | New commit `1a9627f8` adds transaction/holding-preference UI (+126 lines) since `e009ad24`; my test-hardening commit is included |
| #523 HRL ledger fixture | open, **draft** | `a4bed743` | main | build-and-validate+unit-tests green | No | Test-only; verified fails on main |
| #525 P01 staged-archive evidence | open | `f8913388` | main | unit-tests green | No | Docs/evidence only |
| #526 docker recreate CI | open | `78ff5f11` | main | restart-persistence+unit-tests green (run 46481018181) | No | Review checklist posted |
| #527 retention/drill ops port | open | `10806c11` | main | all checks green incl. drill (run 46486888050) | No | Ports #83 unique scope |
| #78 p4-26 recovery audit | open | `85fa042b` | main | — | Content superseded | Stale stack base; main has newer hardened version |
| #79 p4-27 backup/restore | open | `d2ff40f6` | p4-26 branch | — | Superseded via #392 | Lacks main's path guards — would regress |
| #81 p4-28 deploy baseline | open | `ff0e0c19` | p4-27 branch | — | Superseded via #392 | Same staleness; missing NEPSE_PORTFOLIO_DB |
| #82 p4-29 docker smoke | open | `880a7352` | p4-28 branch | docker-persistence-verify green (run 46480486061) | Superseded by #526 | Unique workflow file redundant vs #526 |
| #83 p4-29 retention ops | open | `45d5abc1` | p4-28 branch | — | Unique scope → #527 | Stale base; ported cleanly |
| #84 p4-30 operator runner | **closed, unmerged** | `0b0f45f8` | p4-29 branch | was green at close | **Integrated** via #392 | Content identical on main |
| #469 lifecycle cohort | open, **draft** | `e86b94de` | main | all checks green (merge of main) | No | 62 unverified reproduced at this head |
| #471 NMLBBL/SMPDA first-trade | open, **draft** | `3cc95909` | main | — | No | Overlaps #469 files; coordination comment posted |

## Blocker classes

1. **Independent review** — required for #522, #523, #525, #526, #527, #469,
   #471. Sole repo collaborator/author identity is `jaljala044`; GitHub
   rejects review requests from the PR author identity, so review requests
   cannot be mechanically assigned. Review packages in
   `P143_INDEPENDENT_REVIEW_PACKAGES.md` are the deliverable; a human reviewer
   (owner or added collaborator) must approve.
2. **Lifecycle evidence** — 62 unverified starts; see case matrix. Missing:
   exchange-primary notices and independent adjudication.
3. **P01 calendar rulings** — authorized decision required; see authorization
   matrix. Evidence favors 2016-09-04 label but ruling not applied.
4. **Real-backup operations** — code ready (#392 on main, #527 pending);
   operational run requires off-host mount, quiescence, encryption — owner/ops.
5. **Stale stack hygiene** — owner decision to close #78/#79/#81/#82/#83/#84.

## Owner-decision matrix (Task 6)

| PR | Classification | Evidence |
|---|---|---|
| #78 | **Superseded** | Its 3 commits' content (read-only recovery audit) exists on main in newer hardened form (`_resolve_within_root` path-traversal guard + extra tests absent from #78 head). |
| #79 | **Superseded / redundant** | All files present on main via #392; head lacks `_validate_backup_source_destination` — merging would regress. |
| #81 | **Superseded / redundant** | Same staleness; compose.yaml would drop `NEPSE_PORTFOLIO_DB`. |
| #82 | **Superseded** | Drill+doc improvements duplicated by #526 on main; its unique `docker-persistence-verify.yml` is an alternative to the workflow #526 upgrades. Drill run 46480486061 remains valid harness evidence. |
| #83 | **Unique scope ported → #527** | 8 commits/3 files cherry-picked cleanly; 8/8 tests + CI green at `10806c11`. #83 itself stale-based. |
| #84 | **Integrated** | Closed unmerged; head `0b0f45f8` file-diff vs main is empty for all operator-runner files (via #392). |
| #526 | **Unique and awaiting review** | Only PR carrying recreate-phase + main-branch CI triggers for the drill. |
| #527 | **Unique and awaiting review** | Only carrier of retention-audit/restore-drill-log on main. |

Recommended owner actions: review+merge #526 and #527; close #78/#79/#81/#82/#83 as superseded (or request rebase if the owner prefers the original stack lineage); #84 needs no action.

## Admission posture

`admitted=0` preserved everywhere; no lifecycle promotion, no canonical OHLCV
promotion, no production BUY signals. All unresolved evidence remains
quarantined.
