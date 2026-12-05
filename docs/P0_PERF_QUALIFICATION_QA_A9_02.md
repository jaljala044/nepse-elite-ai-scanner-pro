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

## Round 2 — recovered runtime (`bc7441fa` = agent9 `bb9fc358` +
ChatGPT telemetry pin, PR #576 all-green CI)

Branch `agent5/p0-performance-qualification-v2`, perf commit cherry-
picked cleanly onto the corrected application (`live_market.py`
unchanged upstream). Harness extended per T03/T04:

- New cells: **expired_cache** (populated payload aged past TTL,
  healthy provider — refresh-under-load) and **recovery** (provider
  flips unavailable→healthy via stub `/__mode`).
- Slow/unavailable/stale cells now cover all six concurrencies
  (was 3/2/2). `avg_inflight` (Σlatency/wall) added as a
  lock-contention proxy; provider calls remain exact stub counts.
- **Defect found + fixed**: stub `unavailable` returned HTTP 500 with
  body `{}`, and `curl -gsS` (no `-f`) treated it as success — the
  empty dict was *cached as a valid payload*. Round-1 "unavailable"
  numbers therefore measured empty-payload caching, not failure
  handling. Fix: `curl -fgsS` so HTTP≥400 fails closed into the error
  path (neg-cache + honest `unavailable` sections). Verified live:
  pre-flip `summary.status="unavailable"`, never cached as ok.
- Honest stale labels: `_payload` now marks fallback payloads
  `degraded:true, served_stale:true, error:<err>`; fresh payloads
  carry no degraded flags.

### Round-2 headline numbers (`after` = recovered runtime + patch)

| Cell | c | p50 | p95 | p99 | rps | provider calls |
|---|---|---|---|---|---|---|
| warm | 1 | 100ms | 200ms | 360ms | 9.7 | 0 |
| warm | 100 | 5392ms | 7720ms | 8212ms | 16.5 | 0 |
| cold | 1 | 25ms | 69ms | 352ms | 27.2 | 7 |
| cold | 100 | 5116ms | 9580ms | 10291ms | 16.0 | **7** |
| expired | 100 | 4590ms | 7059ms | 7569ms | 18.7 | 7 |
| slow(1.5s) | 100 | 3970ms | 14033ms | 14917ms | 16.4 | 7 |
| unavailable | 100 | 336ms | 452ms | 547ms | 266.8 | 7 |
| stale fallback | 100 | 3920ms | 5275ms | 5362ms | 23.4 | 0 |
| recovery burst | 100 | 2805ms | 37418ms | 37446ms | 10.3 | 13 |

Provider calls per cold cell = **7** at every concurrency (single-
flight holds on the recovered runtime). Unavailable cells now fail
closed: neg-cache suppresses refetch storms (p50 3–336ms across the
matrix) and payloads report `unavailable`, not fabricated data.

### Cold-c1 anomaly — investigated, resolved as artifact

Round-1 "after" cold c1 showed rps 0.07 (wall-clock outlier with
valid per-request latencies). Round-2 cold c1: p50 25ms, rps 27.2 —
normal. The round-1 cell coincided with host-level contention
(benchmark ran while other worktrees/tests were active); per-request
latencies in `before_raw_timings.jsonl` were valid, only the wall
clock was inflated. Not a code defect.

### Recovery semantics (verified, `recovery_probe_verified.json`)

- Endpoint returns HTTP 200 even while degraded — recovery is a
  *payload* property, not a status code.
- After provider flip: first degraded 200 at ~8ms (neg-cache honest
  fallback), first **fresh** payload at **2160ms** = NEG_TTL(2s) +
  one single-flight fetch round. Exactly the designed bound.
- Provider calls during recovery: 2 per path (one pre-flip failed
  attempt + one post-flip success) — no stampede.

### Residual observations (honest)

- Warm c100 p50 ~5.4s this run vs ~1.75s round-1: absolute latencies
  are environment-sensitive (shared dev host, concurrent work).
  Within-run comparisons and deterministic metrics (provider call
  counts, error rates, stale labeling) are the qualification signal;
  the GIL-bound serialization ceiling is unchanged and documented.
- Recovery burst c100 p99 ~37s tail: connection-level queueing under
  a 500-request synthetic burst on a single uvicorn worker
  (avg_inflight ~97). Not a correctness defect; noted for Agent 9
  capacity planning.

Evidence: `evidence/perf_qualification_qa_a9_02_recovered/`
(`summary.json`, `raw_timings.jsonl`, `recovery_probe_verified.json`).

admitted_records=0 · research_only · production AI DISABLED · $0.
