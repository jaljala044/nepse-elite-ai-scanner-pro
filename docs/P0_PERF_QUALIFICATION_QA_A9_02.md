# P0 Performance Qualification — QA-A9-02 (`/v1/live/market`)

Branch `agent5/p0-performance-qualification`, base PR #566 head
`770fb311` (verified successor of `263bcf79`; the earlier head has the
unrelated QA-A9-04 `main.py` ImportError — `consume_release_bundle`
was never defined — so the benchmark mounts the production
`live_market` handlers in a minimal ASGI harness, handlers verbatim).

Agent 11's original reproduction (`agent11_perf_benchmark_2026-12-04`,
commit `c878e291`): sequential p50 200ms / p95 356ms / ~4.5 rps;
16-way concurrent p50 3.9s / p95 5.7s / ~3.9 rps, 1 timeout/400.
QA-A9-02: endpoint effectively serialized under concurrent read;
recommendation was caching/batching or documented single-flight.

## Method

`scripts/perf_qualification/` (committed, reproducible):

- `live_market_stub.py` — yonepse-shaped stub provider (healthy /
  slow 1.5s / unavailable / blackhole), per-path request counter.
- `perf_app.py` — FastAPI mount of `live_market.live_market()`,
  `refresh()`, `live_status()` + bench-only cache control endpoints.
- `bench_live_market.py` — orchestrator: concurrency matrix
  1/4/8/16/32/100, warm/cold/concurrent-refresh/provider scenarios,
  per-request latencies, provider-request accounting, ps-based
  server sampling.

Scenarios: warm cache, cold cache (per-cell `reset_cache`),
concurrent forced refresh, healthy / slow(1.5s) / unavailable
provider, stale-cache fallback (cache expired + provider dead).

## Findings (before → after, identical harness)

| Scenario | Metric | Before | After | Note |
|---|---|---|---|---|
| warm c1 | p50 / rps | 23.9ms / 40.5 | 17.5ms / 55.2 | freshness memo |
| warm c16 | p50 / p95 / rps | 364 / 427ms / 43.7 | 270 / 395ms / 53.5 | |
| warm c100 | p50 / p95 / rps | 2401 / 2907ms / 39.7 | 1751 / 2103ms / 54.9 | |
| cold c8 | provider calls | 44 | **7** | stampede eliminated |
| cold c16 | provider calls | 79 | **7** | |
| cold c100 | provider calls | 26 | **7** | |
| slow c8 | provider calls | 56 | **7** | 8× duplication removed |
| unavailable c16 | provider calls | 46 | **7** | neg-cache backoff |
| stale c1 | p50 / rps | 293ms / 3.4 | 21ms / 34.3 | stale served without refetch storm |
| stale c16 | p50 / rps | 1267ms / 12.2 | 462ms / 36.9 | |
| refresh mix c32 | market p50 | 3053ms | 1949ms | |

Provider request totals are exact (stub counter). Cold-cache
high-concurrency latency is comparable within run-to-run noise
(one sample each way; machine-sleep anomaly excluded — see
`before_raw_timings.jsonl` cold c1 cell, wall-clock outlier with
valid per-request latencies).

## Root causes demonstrated

1. **Cache stampede** — `_get` had no single-flight: every concurrent
   caller on an expired path spawned its own `curl`. Cold c16 issued
   79 upstream calls for 7 files; slow provider 56 calls at c8.
2. **Per-request O(n) freshness parse** — `_feed_freshness` ran
   `datetime.fromisoformat` + `_npt_now()` per quote row (~480) on
   EVERY request even though the rows object is identical between
   upstream refreshes. Profile: ~10ms of ~12ms in-process request
   cost; under the GIL this serialized all concurrent workers.
3. **No failure backoff** — provider down ⇒ every request retried
   all 7 fetches (~300ms of curl spawns each) before serving stale.

## Changes (`backend/app/live_market.py` only)

- Per-path `threading.Lock` single-flight in `_get` with
  double-checked cache after lock acquisition.
- `NEG_TTL = 2.0`s negative marker on fetch failure (any fallback
  shape: stale+err or honest None); bypassed by forced refresh
  (`ttl<=0`); cleared on success. Serves identical semantics — the
  same payload/error a fresh failed fetch would return.
- `_feed_freshness` memoized on rows-object identity (strong ref —
  no id-reuse aliasing) + `now` hoisted out of the per-row loop.
  Returns a shallow copy; recomputes when the cached feed object
  changes.

No scoring, broker-runtime, freshness-label, TTL, or endpoint
semantics changed. `test_p346_broker_runtime` 3/3 PASS —
null-score/restriction propagation untouched (different module).
`test_live_market` + `test_market_health_live` PASS.

## Residual (documented, not changed)

- Warm c100 p50 ~1.75s remains: per-request FastAPI serialization +
  GIL-bound Python work (~20ms × concurrency). Next lever would be
  short-TTL assembled-payload caching — deferred to Agent 9
  coordination (changes effective freshness granularity).
- Sequential cold start still pays 7 sequential curl fetches
  (~350ms); parallelizing fetch paths is possible but increases
  provider burst — left as-is (rate-limit conservative).
- QA-A9-04 (`main.py` ImportError, `consume_release_bundle`
  undefined) is an Agent 9 defect, untouched here.

## Reproduce

```
python3 scripts/perf_qualification/bench_live_market.py \
    --out <dir>   # writes summary.json + raw_timings.jsonl
```

Evidence: `evidence/perf_qualification_qa_a9_02/{before,after}_summary.json`
+ `{before,after}_raw_timings.jsonl` (per-request latencies).

admitted_records=0 · research_only · production AI DISABLED · $0.
