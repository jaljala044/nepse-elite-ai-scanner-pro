# P144 — Independent review of PR #529 (P141 integration) — 2026-12-01

Scope: exact head `6ffe51dc89aa599e8c440e27ad4a836ae70849f9` (reviewed
pre-merge with `e86b94de`; merge `38879ed0` brings the branch onto the
current #469 head without semantic changes to P141 files).

## NIMB ticker-reuse boundary

Verified against `data/reference/nepse_ticker_reuse_boundaries.json` and
`backend/app/symbol_identity_boundaries.py`:

- Predecessor contamination ends **2023-01-10** (`predecessor_last_bar`,
  inclusive) — matches P137 evidence (Chukul predecessor bars end
  2023-01-10; zero pre-boundary floorsheet transactions in both archives).
- Transition gap **2023-01-11 → 2023-02-22** (44 days) classifies as
  `IDENTITY_TRANSITION_GAP` → quarantined with
  `identity_transition_gap`. P137 records zero bars in this window; any
  bar appearing here is suspect and fails closed.
- Successor begins **2023-02-23** (`successor_valid_from`, security_id
  132) → `SUCCESSOR_SECURITY`, eligible for review when other gates pass.
- Adjacent-day regression coverage added in P144:
  2023-01-09/10 → contamination, 2023-01-11/2023-02-22 → gap,
  2023-02-23/24 → clean (`test_day_before_and_after_each_boundary`).
- Preservation: the pipeline only annotates/quarantines; no source row is
  deleted or rewritten. Contaminated bars remain available under
  predecessor attribution (`predecessor_name` carried in the
  `identity_boundary` annotation).
- Downstream protection is two-layered: (a) lifecycle
  `valid_from=2023-02-23` makes `broker_lifecycle_gate` return
  `before_reported_trading_start` for pre-boundary windows; (b) the
  evidence pipeline quarantines contaminated/gap rows so they cannot be
  marked `eligible_for_review`. Residual note: consumers that bypass both
  gates are out of scope of this change — the register's `promotion_allowed`
  remains `False` everywhere.
- Fail-closed registry: malformed JSON/records raise `ValueError`; a
  missing registry file raises `FileNotFoundError` (pipeline call fails,
  no rows admitted). Default path is anchored to the module file
  (`Path(__file__).parents[2]`), independent of process cwd — covered by
  `test_registry_path_resolves_from_module_location` and
  `test_missing_registry_fails_closed`.

## SAIL provenance

- Register row: `valid_from=2025-11-23`,
  `valid_from_evidence_status=verified_primary_notice`, URI = official
  NEPSE classification API; note records the zero-trade debut and first
  executions 2025-11-24 @301.70.
- `test_sail_lifecycle_provenance.py` asserts the register `valid_from`
  equals the captured `tradingStartDate` (2025-11-23), differs from
  `listingDate` (2025-11-21), and that the lifecycle gate keeps
  2025-11-22 excluded (`before_reported_trading_start`) while treating
  the zero-trade debut session 2025-11-23 as in-scope
  (`historical_identity_not_certified` — still not certified, just not
  pre-start).
- Raw capture verified: `parsed-classification.json` reports id 9301,
  `permittedToTrade=Y`, `tradingStartDate=2025-11-23T00:00:00`.
- No other equity promoted: the CSV diff vs base is exactly one line
  (SAIL); verified by `git diff` inspection and the lifecycle-input
  validator suite.

## P139 lineage enforcement — defect found and fixed

Initial implementation matched mirror aliases by `startswith(alias+"_")`
against normalized tokens, but the alias set contained hyphenated entries
(`jaljala044/nepse-history-starter`) that could never equal a normalized
token — dead aliases. Fixed in this branch:

- Aliases are now normalized into `OHLCV_MIRRORED_TOKENS` with the same
  `_identity_token` transform.
- Matching is whole-token or underscore-delimited-part equality (no
  substring), so `chukulish_research` does **not** collapse while
  `backup_sharehub_export` and `chukul_mirror` do (fail-closed direction).
- Added `nepse_history_starter`/`nepse_smc_data` bare-repo aliases.
- New tests: `test_mirror_alias_variants_all_collapse` (13 spelling
  variants), `test_unrelated_feeds_are_not_collapsed` (4 unrelated feed
  pairs stay independent), `test_embedded_mirror_name_parts_fail_closed`,
  `test_mirror_collapse_is_scoped_to_chart_records` (floorsheet feeds
  named `chukul_tape` keep declared lineage).

Floorsheet behavior is unchanged: `canonical_ohlcv_upstream` is applied
only when `record_type == "chart"`.

## Verdict

No remaining correctness defects found in the P141 diff after the alias
normalization fix. The change is review-only: `promotion_allowed` stays
`False`, `admitted=0` unchanged, no lifecycle promotions beyond the
evidence-supported SAIL primary-provenance upgrade.
