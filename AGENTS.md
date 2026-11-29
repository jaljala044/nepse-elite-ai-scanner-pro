# nepse-elite-ai-scanner-pro — agent notes

## Local test invocation (matches CI `backend-tests.yml`)

CI installs `nepse_shared_validation` via pip from
`jaljala044/nepse-smc-data.git`. Locally, use the sibling checkout instead:

```bash
cd backend
PYTHONPATH="../../nepse-smc-data" python3 -m unittest discover -s tests
```

Requires `duckdb`, `fastapi`, `python-multipart`, `pydantic`, `pypdf`,
`huggingface_hub` (see `backend/requirements.txt`). Result: 1,872 tests.

Do NOT run `unittest discover -s backend/tests` from the repo root —
cross-test imports (`from test_broker_daily_history import ...`) require
the `tests` dir as top-level.
