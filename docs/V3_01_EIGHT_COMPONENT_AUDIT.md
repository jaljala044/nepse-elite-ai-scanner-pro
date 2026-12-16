# V3.01 Eight-Component Scoring Audit

- **Issue**: #534 — evidence-based audit of all eight scoring components
- **Audited ref**: `jaljala044/nepse-elite-ai-scanner-pro` @ `69de6d3c` (origin/main)
- **Branch**: `docs/v301-eight-component-audit`
- **Method**: read-only code/test inspection; no scoring logic, weights, or data modified. All 157 component-pipeline unit tests executed locally and pass (`python -m unittest` on the 16 related test modules).

## 1. Architecture summary

```
scoring_engine.score_feature_bundle(feature_bundle, gates...)
  └─ build_component_scores: admits only status=="observed" + score 0–100
feature_pipeline.build_feature_snapshot(records, decision_time, ...)
  ├─ point_in_time.build_as_of_snapshot + quarantine filter
  ├─ session_calendar_evidence.validate_verified_session_calendar (hard gate)
  ├─ per-symbol: wyckoff / trend(minervini) / volume_vsa / smc_features
  ├─ universe:   relative_strength_universe / sector_strength / liquidity_tradability
  ├─ market:     broker_footprint_features(broker party rows)
  └─ per-symbol feature_bundle → score_feature_bundle (always fail-closed preview)
```

Callers of `build_feature_snapshot`: `capture_pipeline.py` (fixture-JSON only) and `versioned_feature_store.py` (referenced only by its own test). **No FastAPI route exposes the eight-component score.** `/v1/scan` (`app/main.py:408`) uses the legacy `scanner.analyze` SMA20/volume screen (`app/scanner.py`), which implements none of the eight components. `/v1/market-health` (`app/main.py:223`) returns a hardcoded `insufficient_evidence` payload.

Every `aggregate_scores` entry is emitted with `stage1_quality="UNKNOWN"`, `structure_confirmed=False`, `liquidity_ok=False`, `market_tradeable=False`, `reward_risk=None`, and hard blocks `["stage1_hard_gates_not_connected","horizon_trade_plan_not_available","market_regime_gate_not_connected"]`, plus `decision_status="research_only_fail_closed_stage2_preview"` (`feature_pipeline.py:353-368`). Under `score_scan` rules (`scoring_engine.py:155-161`) this yields `NO_TRADE` for every symbol — by design.

## 2. Component audit

| # | Component (spec weight) | Implementation | Status semantics | Score bounded 0–100, weight once? | Evidence status |
|---|---|---|---|---|---|
| 1 | Wyckoff — 25% | `app/wyckoff_features.py::wyckoff_event_features` | `observed` / `insufficient_evidence` | Yes: `50 + 10*(bull−bear)` clamped; weight applied once in engine | **Partial** |
| 2 | Trend/Minervini — 25% | `app/trend_features.py::minervini_trend_template` | `observed` / `insufficient_evidence` | Yes: `passed/7*100`; weight once | **Partial** |
| 3 | Relative Strength — 15% | `app/relative_strength_features.py::relative_strength_universe` | `observed` / `insufficient_evidence` per symbol | Yes: cross-sectional percentile 0–100; weight once | **Partial** |
| 4 | Broker Footprint — 10% | `app/footprint_features.py::broker_footprint_features` (via `feature_pipeline.py:245,295`) | `observed` / `insufficient_identity_coverage_or_history` | Yes: `50 + breadth_balance*100` clamped; weight once | **Partial / integration-blocked** |
| 5 | Volume/VSA — 10% | `app/volume_vsa_features.py::volume_vsa_features` | `observed` / `insufficient_evidence` | Yes: `50 + directional*10` clamped; weight once | **Partial** |
| 6 | Liquidity — 5% | `app/liquidity_features.py::liquidity_tradability_features` | `observed` / `insufficient_evidence` | Yes: mean of 4 metric percentiles; weight once | **Blocked (no data producer)** |
| 7 | Sector Strength — 5% | `app/sector_strength_features.py::sector_strength_features` | `observed` / `insufficient_evidence` | Yes: mean of 4 window rank percentiles; weight once | **Partial / input-gated** |
| 8 | SMC — 5% | `app/smc_features.py::smc_features` (+ `smc_confluence.py`, `smc_multitimeframe.py`) | `observed` feature exists, but pipeline forces `experimental_only`, `score=None` (`feature_pipeline.py:336-341`) | N/A — never admitted to composite | **Experimental (deliberately excluded)** |

### 1. Wyckoff (25%) — Partial

- **Spec** (`docs/NEPSE ELITE AI SCANNER PRO v3.0 and v3.1` §6): detect accumulation/re-accumulation, distribution/re-distribution, spring, upthrust, SOS, SOW, LPS, LPSY, BTC, JAC; evaluate base duration, cause building, volume quality, effort vs result, supply absorption, demand dominance; score 0–100.
- **Implementation**: point-in-time mechanical candidates only. Events: `spring`, `upthrust`, `sos`, `sow`, `lps`, `lpsy`, `jump_across_creek`, `backup_to_creek` with reference levels, relative volume, CLV, confirmation/invalidation rules. Regime labels `accumulation_candidate` / `distribution_candidate` / `re_accumulation_candidate` / `re_distribution_candidate` over a 40-session range.
- **Gaps vs spec**: no base-duration or cause-building metrics; no explicit effort-vs-result or absorption ratios (CLV/relative-volume proxies only); events are candidates, never confirmed phases (documented in `limitations`).
- **Input**: OHLCV rows; requires ≥41 sessions; rejects missing/duplicate/invalid bars. Missing → `insufficient_evidence`, score `None`.
- **Tests**: `test_wyckoff_features.py` (8 tests). Missing: no test for >30-event truncation boundary, no regime-boundary (width=25, position=0.60) tests.

### 2. Trend / Minervini (25%) — Partial

- **Spec** (§7): price above 50/150/200 DMA; 50>150; 150>200; rising 200 DMA; within 25% of 52-week high; higher highs and higher lows (8 conditions).
- **Implementation**: 7 checks — `ma50_above_ma150_above_ma200` merges the spec's two separate MA-ordering conditions into one; "rising 200 DMA" implemented as MA200 now > MA200 20 sessions ago. Score = `checks_passed/7*100`.
- **Deviation**: spec's 8 conditions collapse to 7, so a stock failing only the 50>150 vs 150>200 distinction cannot be distinguished; score granularity coarser than spec implies. Requires ≥252 sessions.
- **Tests**: `test_trend_relative_strength.py` (8 tests, shared with RS). Missing: no dedicated boundary tests for exactly-25%-from-high and MA-equality edges.

### 3. Relative Strength (15%) — Partial

- **Spec** (§8): `RS = Stock Return − NEPSE Return`, weights 1W 20% / 1M 30% / 3M 30% / 6M 20%, score 0–100.
- **Implementation**: exact period weights match spec (`PERIOD_WEIGHTS`). Excess returns computed per period vs verified final NEPSE index; weighted excess return → **cross-sectional percentile** score (spec does not define the 0–100 mapping; percentile is a defensible interpretation, documented as "not a probability").
- **Strictest gating**: every symbol needs all 127 exact benchmark sessions + `source_validation_status=verified` + `price_basis_status` in {`verified_unadjusted_no_actions`,`verified_adjusted`} + `corporate_action_status` in {`clear`,`adjusted_verified`} + valid SHA256 provenance; benchmark needs `record_type=index_ohlcv`, `index_code=NEPSE`, `finality_status=final`. Emits scores only with ≥2 eligible symbols and ≥80% universe coverage.
- **Gap**: requires verified final NEPSE index OHLCV — `/v1/market-health` readiness reports `verified_nepse_index_ohlcv: not_connected`; no persistent producer of qualifying `index_ohlcv` rows was found in this audit.
- **Tests**: `test_relative_strength_features.py` (7 tests).

### 4. Broker Footprint (10%) — Partial, integration-blocked

- **Spec** (§5): 1-day/1-week/1-month/3-month/6-month/1-year/2-year windows; top buy/sell brokers, net, concentration, participation %, accumulation/distribution classification; footprint score 0–100; manipulation warnings (circular trading, wash trading, pump-and-dump).
- **Implementation**: `broker_footprint_features` covers all seven windows (`BROKER_WINDOWS`), top net buyers/sellers (10 each), top-3 gross concentration, verified buy/sell/net amounts, broker breadth balance, and `persistent_broker_flow` classification (`strong_accumulation`, `moderate_accumulation`, `moderate_distribution`, `heavy_distribution`, `mixed`, `neutral`) across complete 1W/1M/3M windows. Score = `50 + directional_ratio*100` clamped; withheld unless ≥80% verified amount coverage, ≥5 sessions (or full window), gross verified > 0.
- **Gaps vs spec**: no circular-trading/wash-trading/pump-and-dump detectors in the score path (`broker_pattern_detector.py` exists separately, uses the same `session_calendar_status`/`floorsheet_coverage_status` contract but is not wired into the composite); score is an uncalibrated breadth heuristic (documented).
- **Integration gap (blocking)**: `build_feature_snapshot` admits broker rows only when `session_calendar_status=="confirmed_open"` AND `floorsheet_coverage_status=="verified_complete"` AND `source_validation_status=="verified"` AND valid SHA256 (`feature_pipeline.py:116-123`). The real producer `floorsheet_broker_join.resolve_contract_brokers` emits `identity_status`, `broker_entity_id`, `source_payload_sha256`, `trade_date` — **but not `session_calendar_status` or `floorsheet_coverage_status`**. No non-test code emits those two fields. Real floorsheet rows would therefore be excluded and the broker component forced to `floorsheet_coverage_unverified`.
- **Tests**: `test_footprint_features.py` (20 tests), `test_feature_pipeline.py` broker-contract cases. Missing: no test exercising `resolve_contract_brokers` output through `build_feature_snapshot` (would expose the field gap).

### 5. Volume / VSA (10%) — Partial

- **Spec** (§9): volume expansion, dry-up, breakout volume, volume climax, stopping volume, effort vs result, supply/demand absorption; score 0–100.
- **Implementation**: 20-session lookback; expansion (relvol ≥1.5), dry-up (≤0.7), wide/narrow spread, breakout/breakdown vs prior range, CLV-based strong/weak close; directional score `50 + directional*10` clamped; explicit `not_a_standalone_buy_or_sell_signal`.
- **Gaps vs spec**: no climax-volume or stopping-volume detection; no explicit effort-vs-result ratio or absorption metrics (CLV is a partial proxy); interpretations are descriptive labels only.
- **Tests**: `test_volume_vsa_features.py` (6 tests). Missing: boundary tests at relvol exactly 1.5/0.7.

### 6. Liquidity / Tradability (5%) — Blocked

- **Spec** (§12): reject/penalize low turnover, wide spreads, low trade frequency, poor depth; tradability score 0–100; buy-side/sell-side liquidity, support/resistance liquidity, equal highs/lows, sweep areas, demand/supply zones, order blocks.
- **Implementation**: `liquidity_tradability_features` requires per-session `turnover`, `trade_count`, `best_bid`, `best_ask`, `bid_depth`, `ask_depth` + verified provenance for 20 sessions × expected universe; score = mean of four cross-sectional metric percentiles (turnover, trade count, spread% inverted, displayed depth).
- **Blocking gap**: **no code anywhere produces `best_bid`, `best_ask`, `bid_depth`, or `ask_depth`** — these fields appear only in `liquidity_features.py` and the pass-through filter. NEPSE floorsheet/OHLCV sources do not supply order-book snapshots. The component can never reach `observed` with real data; it is permanently `insufficient_evidence`.
- **Spec gap beyond data**: liquidity-zone mapping (buy/sell-side zones, equal highs/lows, sweeps, order blocks) is not implemented in this module at all — `smc_features` covers sweep/FVG candidates only.
- **Tests**: `test_liquidity_features.py` (6 tests, synthetic rows only — necessarily, since no producer exists).

### 7. Sector Strength (5%) — Partial, input-gated

- **Spec** (§4): 1W/1M/3M/6M performance, RS vs NEPSE, volume expansion, broker participation, turnover growth; rank sectors; classify Leading/Improving/Neutral/Weakening/Lagging.
- **Implementation**: 1W/1M/3M/6M median constituent returns (not official index — documented), cross-sector percentile ranks per window, composite score = mean of four window ranks (requires all four observed). Requires verified effective-dated sector membership (`status=verified`, `as_of_status=verified`, `effective_from/to`, SHA256) + canonical session calendar + ≥80% member coverage per window.
- **Gaps vs spec**: no relative-strength-vs-NEPSE subtraction; no volume expansion, broker participation, or turnover growth metrics; no Leading/Improving/Neutral/Weakening/Lagging labels.
- **Input gap**: the only sector membership artifact produced to date (`data/reference/nepse_sector_membership_candidates_2026-11-29.csv`, P-market.1) is entirely `candidate_unverified` — it cannot satisfy the `verified` contract, so the component stays gated until point-in-time verified membership exists.
- **Tests**: `test_sector_strength_features.py` (6 tests), `test_sector_membership_manifest.py`.

### 8. SMC Confirmation (5%) — Experimental, deliberately excluded

- **Spec** (§10): BOS, CHOCH, FVG, liquidity sweep, premium/discount, market structure shift; confirmation score 0–100.
- **Implementation**: `smc_features.py` detects swing-pivot BOS/CHOCH, FVGs with mitigation status, buy/sell-side liquidity sweeps, premium/discount/equilibrium dealing range; emits an uncalibrated `evidence_score` (documented as heuristic). `smc_multitimeframe.py` adds weekly/monthly structure with strict calendar-completeness checks (`status=research_only`). `smc_confluence.py` is explicitly `smc_experimental_v1` / `production_score=None`.
- **Pipeline behavior**: `feature_pipeline.py:336-341` force-overrides the bundle entry to `status="experimental_only", score=None` — the 5% weight is allocated in `COMPONENT_WEIGHTS` but can never contribute. This matches the issue constraint ("do not mark experimental SMC as production-ready") and the spec's own warning against over-weighting ICT models.
- **Consequence**: maximum achievable component coverage is 95% → `coverage_status` can never be `complete` → BUY is unreachable even if all other gates passed. This is fail-closed by design but should be an explicit documented decision.
- **Tests**: `test_smc_features.py` (9), `test_smc_confluence.py` (5), `test_smc_multitimeframe.py` (25).

## 3. Scoring engine verification (`app/scoring_engine.py`)

- **Weights**: `COMPONENT_WEIGHTS` = wyckoff 25, trend 25, relative_strength 15, broker 10, volume 10, liquidity 5, sector 5, smc 5 — **exactly matches spec §16; total 100**.
- **Weight application**: each weight used exactly once in `weighted_total / available_weight`; composite normalized over available weights only; `coverage_pct` reported separately. Missing components stay `None`, never imputed (`_score_value`, `build_component_scores`).
- **Bounds**: every component must be finite 0–100 or `None`; bool/non-numeric rejected.
- **Rating bands**: 95/90/85/80/70/60 floors match spec §18 Elite→Ignore.
- **BUY gate** (stricter than spec, intentional): complete 100% coverage + `stage1_quality=HIGH` + `structure_confirmed` + `liquidity_ok` + `market_tradeable` + `reward_risk ≥ 2` + zero hard blocks + composite ≥ 80. Coverage <80% → `insufficient`/NO_TRADE; 80–99% → `Provisional` rating, BUY impossible.
- **Spec deviation to note**: spec formula `Final Score = Σ(component × weight)` implies division by 100; engine divides by *available* weight — correct per the spec's own missing-data rule, but means a 95%-coverage composite is on the same 0–100 scale as a complete one (coverage is the qualifier, as documented in `SCORING_COVERAGE_GATE.md`).

## 4. Data-readiness reality check

| Component | Minimum input contract | Producer exists? | Qualified data exists today? |
|---|---|---|---|
| Wyckoff/Trend/Volume/SMC | OHLCV + verified session calendar + price-basis/CA status + SHA256 | Yes (OHLCV ingest + certified calendar, PR #469 branch) | Partially — record-level provenance fields depend on ingest path; pipeline is fixture-driven today |
| Relative strength | Above + verified final `index_ohlcv` NEPSE ≥127 sessions | Producers read the record type; no connected store (`/v1/market-health` readiness) | Not connected |
| Broker | Party rows + `session_calendar_status=confirmed_open` + `floorsheet_coverage_status=verified_complete` | `floorsheet_broker_join` emits identity fields but **not** the two coverage fields | Blocked — field gap |
| Liquidity | Above + order-book bid/ask/depth | **None** | Impossible with current sources |
| Sector | Verified effective-dated membership manifest | `sector_membership_manifest` audit exists | Only `candidate_unverified` data exists |

## 5. Gap list (ranked by blocker severity)

1. **Liquidity component is unfundable** — no order-book data producer exists; NEPSE sources don't supply it. Either acquire a depth source or formally descope the 5% weight.
2. **Broker input-contract field gap** — `session_calendar_status`/`floorsheet_coverage_status` are required by `feature_pipeline`/`broker_pattern_detector` but emitted by no producer; real floorsheet rows cannot score. Needs an enrichment step joining floorsheet coverage manifests + session calendar.
3. **SMC permanently zero-weight in practice** — deliberate; document the 95% coverage ceiling as an accepted limitation or define a reviewed promotion path.
4. **Sector membership unverified** — only candidate-level membership exists; component gated until verified effective-dated membership is produced.
5. **RS benchmark not connected** — needs persistent verified final NEPSE `index_ohlcv` history.
6. **Spec-fidelity deltas** — Minervini 8→7 conditions; sector missing RS-vs-index/volume/broker/turnover metrics and regime labels; Wyckoff/VSA missing climax, stopping-volume, effort-vs-result, absorption metrics; broker manipulation detectors not integrated.
7. **No production wiring** — the entire eight-component path is reachable only via fixture capture / unreferenced store; `/v1/scan` uses the legacy screen. A reviewed Stage-2 connection is required before any real scoring.
8. **Test gaps** — no end-to-end test with real-schema floorsheet rows (would catch gap #2); no boundary tests at score thresholds (relvol 1.5/0.7, 25%-from-high, range width 25); no stale-data test beyond `point_in_time`; no test asserting the 95% coverage ceiling caused by SMC exclusion.

## 6. Test evidence

Executed on `69de6d3c`: `test_scoring_engine` (18), `test_scoring_feature_bundle` (7), `test_feature_pipeline` (12), `test_wyckoff_features` (8), `test_trend_relative_strength` (8), `test_volume_vsa_features` (6), `test_liquidity_features` (6), `test_sector_strength_features` (6), `test_relative_strength_features` (7), `test_footprint_features` (20), `test_smc_features` (9), `test_smc_confluence` (5), `test_smc_multitimeframe` (25), `test_versioned_feature_store` (7), `test_capture_pipeline` (4), `test_point_in_time` (9) — **157 tests, all pass**.

## 7. Verdict

The eight-component framework is **architecturally complete and fail-closed**: weights are exact, normalization/coverage semantics match the spec's missing-data rule, every component validates inputs strictly, and nothing can emit BUY without complete verified evidence. Component math is implemented for all eight, but **three components cannot currently produce scores with real data** (liquidity: no order-book source; broker: missing coverage fields in producer output; SMC: deliberately excluded), **two are input-gated** (sector: unverified membership; RS: unconnected index store), and the pipeline is not wired to any production endpoint. No component should be represented as production-ready; statuses above reflect code completeness vs. evidence availability, not trading readiness.
