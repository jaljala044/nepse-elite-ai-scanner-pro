# Load & benchmark evidence — Agent 9 L3 (T14)

Date: 2026-12-03 · Branch: `agent9/l3-final-application-qualification`

## Sources

| source | environment | dataset | status |
|---|---|---|---|
| CI run 47077645487 @ `86635429` | `nepse-staging:ci` container, python:3.12-slim, single container, `NEPSE_DEPLOYMENT_MODE=private` | 60-session NABIL ingest fixture + baked reference data | committed doc `AGENT9_PWA_RELEASE_READINESS_2026-12-03.md` |
| CI run 47080756039 @ `c304e196` | same image recipe | same | workflow SUCCESS; raw logs admin-gated |
| Local benchmark (this branch) | bare-metal macOS, `uvicorn app.main:app`, ThreadPoolExecutor client | identical 60-session NABIL seed via real `/v1/ingest/csv` | raw artifacts committed under `deploy/staging/evidence/load/` |

## Local benchmark results (durable raw evidence)

`scripts/load_benchmark.py` — Historical CI matrix: 11 endpoints × 60 requests at worker limits of 10, 50 and 100 = **1,980 requests**. These are worker limits, not verified counts of simultaneous in-flight requests; in particular, 60 total requests cannot establish 100 simultaneous users. The historical run recorded 0 unexpected errors (404/422 deliberate client rejections classified separately). Raw per-request latencies: `deploy/staging/evidence/load/load_benchmark_raw_requests.csv`;
aggregates + environment: `load_benchmark_summary.json`.

Local bare-metal latencies are ~5–10× the CI container numbers
(p99 worst `scan_post` ≈ 643 ms @100u local vs 101 ms CI) — expected:
ThreadPoolExecutor client on a shared dev machine is not the CI
container profile, and uvicorn ran uncontainerized. **The local run is
recorded as environment-different evidence, not a regression** — zero
5xx and zero unexpected errors is the qualification signal; absolute
latency claims remain bound to the CI container numbers below.

### CI container numbers (run 47077645487, committed)

Per-endpoint p50/p95/p99/max at worker limits 10/50/100 — all cells 60×HTTP
200 except deliberate `invalid_symbol`→404×60 and `malformed_post`→
422×60 at every level; zero 5xx. Worst endpoint `scan_post`:
p50 30/76/81 ms, p95 41/88/100 ms, p99 44/96/**101 ms**, max 101 ms.
Post-load `docker stats`: cpu=0.10%, mem=55.17 MiB.

## p99 101 ms vs 121 ms reconciliation

- **101 ms**: committed in `AGENT9_PWA_RELEASE_READINESS_2026-12-03.md`
  for run 47077645487 @ `86635429` — independently verifiable.
- **121 ms**: reported in session notes for run 47080756039 @
  `c304e196` (PR #557 head). The job logs require admin rights
  (`GET /actions/jobs/{id}/logs` → 403 "Must have admin rights"), and
  no committed artifact contains 121 ms. The two runs are on different
  heads and different ephemeral CI runners — run-to-run variance of
  ~20% on a sub-150 ms p99 is plausible and is the most likely
  explanation, but **it cannot be independently confirmed**; recorded
  honestly as UNRESOLVED variance, not silently selected.
- **Remediation (this change)**: the load-test job now uploads raw
  per-request files (`/tmp/ep_*.txt`, `/tmp/lat_*.txt`) as a durable
  `load-benchmark-raw-<sha>` workflow artifact on every run, so future
  p99 claims are auditable without admin log access.

## Cold vs warm cache

Not separately measured in CI (single warm container). The local
benchmark includes every request in raw order; first-request-per-
endpoint cold effects are inside the raw CSV. Documented limitation,
unchanged.

## Hardware / environment record

- CI: `ubuntu-latest` GitHub runner, `python:3.12-slim` container,
  1 uvicorn worker, DuckDB on container fs.
- Local: Apple Silicon macOS (platform recorded in summary JSON),
  CPython 3.15, bare `uvicorn`, `NEPSE_DEPLOYMENT_MODE` unset
  (public mode; auth headers still exercised via proxy secret path).

## Access for Agent 11

- Raw requests: `deploy/staging/evidence/load/load_benchmark_raw_requests.csv`
- Summary + env: `deploy/staging/evidence/load/load_benchmark_summary.json`
- Current local regeneration command: `python3 scripts/load_benchmark.py` runs 11 endpoints × 400 requests at a 16-worker limit (4,400 requests total). It does **not** regenerate the historical 10/50/100-worker, 60-request CI matrix; do not compare its output as if it reproduced those cells.
- CI raw artifacts: workflow artifact `load-benchmark-raw-<sha>`
  (uploaded `if: always()` from the load-test job).
