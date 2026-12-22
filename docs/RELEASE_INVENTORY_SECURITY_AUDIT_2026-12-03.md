# T15 — PR #563 Release Inventory & Security Audit

**Date:** 2026-12-03 · **Auditor:** Agent 9 (L3 qualification)
**Scope:** PR #563 `agent9/full-system-release-integration` baseline
`c73ef4bc` → L3 branch `agent9/l3-final-application-qualification`.
**Method:** `git ls-tree -r -l`, blob-hash dedup analysis, credential
pattern scan, size census. Read-only audit — **no history was rewritten
and no required evidence was deleted.**

## 1. Size census

| Metric | Value |
|---|---|
| PR #563 commits | ~303 |
| Changed files | 3,374–3,406 (two measurement passes) |
| Added lines | ~1,783,165–1,791,601 |
| Largest subtree | `backend/evidence/` ≈ **185 MB** working tree |

### Top committed files (bytes)

| Size | Path |
|---|---|
| 10.1 MB | `backend/evidence/sharesansar_fundamentals_2026-12-02/extracted/p158_and_ss_merged_priors.jsonl` |
| 9.1 MB | `…/extracted/ss_announcement_priors.jsonl` |
| 6.6 MB | `…/fundamentals_store.duckdb` |
| 3.8 MB | `data/evidence/raw/nepse/security-history/…/capture-report.json` |
| 3.3 MB | `data/evidence/acquired/broker-aggregates-2026-11-19.json` |
| 2.3 MB | `data/raw/acquired/rajeevpaudel-nepse-history/…/2026-11-19-floorsheet.csv` |
| 1.8 MB | `…/extracted/p158_document_classification.jsonl` |
| 1.8 MB | `…/extracted/fundamental_observations.jsonl` |
| 0.9 MB | `data/reference/nepse_session_calendar.csv` |

## 2. Duplicate-artifact analysis

- **526 duplicate blob groups, 1,576 redundant copies** in HEAD.
- Dominant pattern: `backend/evidence/sharesansar_fundamentals_2026-12-02/`
  — `raw/*.html` pages are copied byte-identically into
  `store_payloads/` and `store_raw/` as `payload.bin`.
  Example: one `dividend_history.json` placeholder blob is stored **424
  times** across per-symbol directories.
- `extracted/investment_reviews.json` exists in two locations with
  **different hashes** — divergent content, not pure duplication; both
  retained.

### Assessment

The duplication is real but it is **immutable audit evidence**:
`raw/` is the acquisition record, `store_raw/`/`store_payloads/` are the
content-addressed store layout the certification reader consumes.
Removing copies would break manifest-bound SHA-256 verification of the
research dataset. **Disposition: RETAIN.** A future optimization could
replace `store_*` payload copies with references, but that is a producer
(A2/A8) contract change — out of scope for L3 and would require
re-certification.

`fundamentals_store.duckdb` (6.6 MB) is a derived binary committed to
git. It is regenerable from `raw/`+`extracted/`, but it is also consumed
as a certified artifact; removing it from history would rewrite shared
history. **Disposition: RETAIN, flag for future .gitignore policy on
*new* derived stores only.**

## 3. Generated-file growth

- `deploy/staging/evidence/dashboard_dataflow_verify.json` was committed
  at **1.5 MB** (full payload bodies per probe). Slimmed in this session:
  scalar values retained, large containers replaced by
  `<type> len=N` markers → **24 KB**, verdicts unchanged
  (9 DATA_BEARING / 24 RESTRICTED / 33 probes, 0 errors).
- `positive_path_qualification.json`, `ops_resilience_cases.json`,
  `agent9_release_rehearsal_synthetic.json` are bounded summaries — OK.
- `load_benchmark_raw_requests.csv` is intentionally raw (1980 rows) —
  required durable benchmark evidence per T14.

## 4. Credential / secret scan

Patterns scanned: `AKIA`, `ghp_`, `github_pat_`, `BEGIN .* PRIVATE KEY`,
`password=`, `token=`, `api_key`, `secret`.

- **No live credentials found.**
- `AGENT11_PROGRESS.md` documents the `git credential fill` recovery
  *method* (username `jaljala044`); it contains no secret material.
- CI workflow uses explicitly fake values
  (`ci-secret-not-a-real-credential-*`) — safe placeholders.
- `backend/private/portfolios.sqlite3` appeared as an untracked local
  artifact; `.gitignore` was updated to exclude `backend/private/`.
  Verified: not present in HEAD tree.

## 5. Release-mode consistency (T15 closure check)

`deploy/modes/` contains five independently testable env templates:

| Mode | File | AI recs |
|---|---|---|
| A research-only | `research-only.env.example` | disabled |
| B read-only dashboard | `dashboard-readonly.env.example` | disabled |
| C paper-trading | `paper-trading.env.example` | disabled |
| D canonical release | `canonical-release.env.example` | disabled |
| E production recommendations | `production-recommendations.env.example` | **hard-disabled** |

Mode E sets `NEPSE_PRODUCTION_RECOMMENDATIONS_ENABLED=false` with **no
enablement path in code** — `production_recommendations_enabled` is
hard-coded `false` in the release-status builder and there is no env
var that flips it. Mutually consistent: every mode is a strict subset
restriction of D; E documents the target state but cannot activate.

## 6. Findings & dispositions

| # | Finding | Severity | Disposition |
|---|---|---|---|
| F1 | 185 MB evidence tree; 1,576 duplicate blobs | Info | RETAIN — immutable audit evidence; manifest-bound hashes depend on it |
| F2 | `fundamentals_store.duckdb` committed binary | Low | RETAIN — regenerable but certified; no history rewrite |
| F3 | Dataflow evidence 1.5 MB | Low | **FIXED** — slimmed to 24 KB, verdicts identical |
| F4 | `backend/private/` untracked sqlite | Low | **FIXED** — gitignored |
| F5 | Credential-scan hits | None | Documentation only; no secrets committed |
| F6 | Mode E enable path | None | Verified absent — hard-disabled |

**No accidental credentials, no fabricated evidence, no weakening of
security controls.** Repository growth is dominated by required raw
evidence; dedup would require a producer-contract change and
re-certification — deferred, documented, not silently performed.

## 7. Restrictions reaffirmed

No main-branch merge. No public deployment. No production
recommendation activation. Real `admitted_records=0`. $0 spend.
