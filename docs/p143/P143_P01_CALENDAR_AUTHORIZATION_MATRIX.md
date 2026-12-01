# P143 — P01 calendar authorization matrix

Date: 2026-11-30 · Scope: five unresolved P01 dates. Evidence summary from
PR #525 (`f8913388`, `docs/p01-recovery-20261130/staged_archive_session_evidence_2026-11-30.md`)
and prior session-gap research. **No session invented; no date changed;
`admitted_records: 0`.** All rulings below are PROPOSALS awaiting authorization.

## Per-date matrix

| Date | Staged-archive evidence | Contract-level floorsheet | Secondary reports | Conflict | Proposed ruling (PROPOSAL ONLY) | Authorization needed |
|---|---|---|---|---|---|---|
| 2016-04-05 (Tue) | srijan 124 sym / NPR 547.1m; menace 41; sharehub 60; hf NEPSE 1375.26 | **None** (kaggle has 04-03/04/06) | SKDBL trading-commencement report same day | None material | Recognize as trading session (activity strongly corroborated); completeness UNPROVEN | Independent reviewer sign-off on session identity + completeness standard |
| 2016-09-03 (Sat) | srijan only (146 sym) — labels the session other archives call 09-04 | None | None supporting Saturday session | **Date-label conflict**: srijan 09-03 rows ≈ sharehub/menace/kaggle 09-04 rows (97 common symbols, 89 exact close+volume; ADBL triple-match incl. floorsheet amount 13,681,335) | EXCLUDE as separate session; treat srijan 09-03 rows as the 2016-09-04 session mislabeled (UTC→NPT artifact) | **Authorized calendar ruling** — the exact decision the policy reserves to an authorized reviewer |
| 2016-09-04 (Sun) | menace 45; sharehub 123; hf NEPSE 1819.83 | **kaggle floorsheet 8,972 contracts / 141 symbols**, all `Transact. No.` prefixed `20160904`, zero arithmetic failures, NPR 1,629,873,414.32 | — | Weekend label vs exchange-dated contract IDs | RECOGNIZE as the real session date per contract identifiers; still non-standard weekday → requires explicit authorized exception | Same authorized ruling as 09-03 (paired decision) |
| 2017-03-06 (Mon) | srijan 140 sym / NPR 655.0m; menace 50; sharehub 80; hf NEPSE 1358.41 | None (kaggle has 03-01/02/07) | Artha Bazar + TUCL thesis corroborate session | **Turnover conflict**: archives NPR 655,004,593 vs Artha Bazar NPR 747.3m — preserved unresolved | Recognize session; turnover figure remains contested → quarantine turnover-dependent uses | Reviewer ruling on session + explicit turnover-conflict disposition |
| 2017-10-17 (Tue) | srijan 161 sym / NPR 608.3m; menace 52; sharehub 92; hf NEPSE OHLC matches Scribd | None (kaggle has 10-15/16/18) | Scribd + −5.72pt report corroborate | hf `turnover_values` 554,140,032 == Scribd "volume" → suspected shared lineage, not independent | Recognize session; treat hf/Scribd turnover linkage as single-lineage | Reviewer ruling on session + lineage caveat acceptance |

## Lineage caveats (must survive any ruling)

- kaggle_floorsheet ≡ nepse_historical_floorsheet 2016-09-04 byte-identical —
  one lineage, counted once.
- hf_indices is secondary; `turnover_values` semantics unverified.
- menace is partial (77 files); close/volume agreement is the valid comparison.
- Daily-bar agreement is NOT proof of first executed contract; no floorsheet
  exists for 2016-04-05, 2017-03-06, 2017-10-17 → completeness unproven for
  those dates even if sessions are recognized.
- Official NEPSE `today-price` retains ~12 months — cannot supply 2016/2017
  primary records; NEPSE daywise market summary archives are the missing
  primary source.

## Exact authorization required

1. **2016-09-03/09-04 paired ruling** — an authorized reviewer must explicitly
   accept or reject the "srijan 09-03 = mislabeled 09-04 session" finding and
   the weekend-session exception. Until then both labels stay quarantined.
2. **Session-recognition rulings** for 2016-04-05, 2017-03-06, 2017-10-17 —
   secondary evidence supports sessions; contract-level completeness evidence
   is missing for all three.
3. **Turnover-conflict disposition** for 2017-03-06 (655.0m vs 747.3m).
4. **Provenance/rights review** before ANY staged archive promotes — all remain
   `UNVERIFIED_SOURCE_ONLY`.
