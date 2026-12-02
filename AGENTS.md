# nepse-elite-ai-scanner-pro — agent notes

## Repository agent instructions

Before making any repository change, read and follow
[Evidence acceptance and source-discovery policy](docs/EVIDENCE_ACCEPTANCE_POLICY.md).

Mandatory rule: **NO EVIDENCE — NO CHANGE.** Evidence discovery is open-ended; the
listed providers are examples, not an allowlist. Assess source provenance, timing,
lineage, completeness, claim-specific authority, validation and rights. Preserve
conflicts and uncertainty. Do not fabricate data, tests, approvals or status. If
evidence is insufficient, stop the affected change and report the blocker.

Do not promote unverified data into canonical records, scanner scores, rankings,
signals, backtests or production use. Apply stricter domain-specific evidence
thresholds where defined. Passing tests does not replace independent review.

## Local test invocation (matches CI `backend-tests.yml`)

CI installs `nepse_shared_validation` via pip from
`jaljala044/nepse-smc-data.git`. Locally, use the sibling checkout instead:

```bash
cd backend
PYTHONPATH="../../nepse-smc-data" python3 -m unittest discover -s tests
```

Requires `duckdb`, `fastapi`, `python-multipart`, `pydantic`, `pypdf`,
`huggingface_hub` (see `backend/requirements.txt`). Result: ~1,872 tests.

Do NOT run `unittest discover -s backend/tests` from the repo root —
cross-test imports (`from test_broker_daily_history import ...`) require
the `tests` dir as top-level.
