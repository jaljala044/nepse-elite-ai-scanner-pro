# P0/P1 evidence recovery and safeguards

Baseline main commit: `ddefe73b0805494ae9e2721cf129b9b66dbb1244`. Existing evidence reviews #485 and #486 and scope PR #487 remain separate. No canonical, trading, or training promotion is authorized by this change.

- The historical identity audit rechecks the pinned BENH response and current equity crosswalk. Of 281 equities, 44 have secondary lifecycle start evidence and 237 have no dated start. There are zero authenticated historical stable-ID/effective-date joins and zero supplied primary corporate-action records.
- The existing floorsheet audit processed 2,471 files and found dated positive contract evidence in 2,437 (98.62%). Full-session control totals, provenance and rights still require qualifying evidence. Positive rows are not a completeness guarantee.
- The SEBON broker annexes provide 150 primary roster observations for 50 codes across three fiscal years. They do not establish a daily effective-dated contract join. The 2015 sample covers 49 of 49 observed codes against the roster, while each 2026 sample has 42 codes outside the older roster.
- The independent reviewer evaluator binds a review to exactly one repository, commit and SHA-256 of the request bytes. It excludes contributors and unauthorized reviewers, applies an explicit cutoff, and honors dismissals and change requests. Its CLI requires a trusted policy JSON with repository and authorized_reviewers, a request JSON with repository, commit, submitted_at and contributors, and an authenticated external review export. None of these files can be supplied by the requesting party as evidence of its own review. The CLI reports review status and never writes admission state.
- The recorded Tier A decision still lacks the exact immutable request and independently authenticated reviewer authority. Actual gate status remains pending.
- Historical replay validates OHLCV through each decision date. Undatable rows fail closed. Later eligible-dated malformed or duplicate bars cannot affect earlier decisions.
- Training readiness rejects boolean coverage and counters. The read-only report still passes 0 of 12 evidence gates. No production-grade holdout, cost-model result or training run is claimed.

| Stream | Measured result | Remaining acceptance condition |
| --- | --- | --- |
| A | 12 of the original 16 have dated open-session evidence, including 9 new candidates. Retained coverage is 2,716 of 2,720. | Four dates remain pending, including the proposed Saturday correction. All new candidates need independent admission. |
| B | Prior floorsheet positivity 2,437 of 2,471 audited files. Current equity snapshot crosswalk 281 of 281; historical primary lifecycle starts 0 of 281; primary corporate-action records supplied 0. | Complete exchange control totals, source lineage, rights and dated corporate-action evidence. No single combined completion percentage. |
| C | 50 of 50 roster codes agree across the three snapshots. Verified daily historical joins in this batch: 0. | Official membership-effective dates, suspensions and successor mappings. |
| D | Review evaluator checks 5 of 5 test scenarios. Current independent approval count: 0. | Authenticated reviewer export, approved reviewer policy and the exact immutable request. |
| E | 15 of 15 replay regression tests passed in the focused run. Production research windows admitted by this work: 0. | Admitted point-in-time inputs, verified fees and market constraints, reviewed chronological holdout. |
| F | 0 of 12 production training evidence gates pass. | Real reviewed upstream reports and coverage measurements. |

Three original floorsheets were compared with their pinned Git blobs and recomputed SHA-256 values. The regression checks that manifests retain those verified values. Two source-manifest digests were corrected. The January 4, 2015 arithmetic exception and November 18, 2026 contract shortfall remain quarantined.
