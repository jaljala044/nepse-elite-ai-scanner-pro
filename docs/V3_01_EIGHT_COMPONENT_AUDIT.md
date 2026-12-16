# V3.01 Eight-Component Scoring Audit

- Audit type: read-only implementation and test-source review; no scoring logic, weights, upstream features, or approved data changed.
- Repository: `jaljala044/nepse-elite-ai-scanner-pro`
- Branch audited: `main`
- Exact commit audited: `c7102be4dfe281088b2623c3fdbe89af73f3fa6a`
- Audit date: 2026-12-12
- Report branch base: `c7102be4dfe281088b2623c3fdbe89af73f3fa6a`
- Scope limitation: source and existing test files were inspected through GitHub. The test suite was **not executed** during this read-only audit. Synthetic tests are not evidence of historical NEPSE performance.

## Executive result

The repository contains an implemented eight-weight composite scoring engine and separate descriptive feature producers. The weights sum to 100 and the composite applies each configured weight once. Missing/non-observed component values remain null; the engine normalizes the composite over available weights while separately reporting coverage. The BUY gate requires 100% component coverage, HIGH Stage-1 quality, confirmed structure, verified liquidity, a tradeable market, reward/risk >=2R, no hard blocks, and composite >=80.

The current feature pipeline is deliberately a research-only, fail-closed preview. It calls the scoring adapter with Stage-1 quality `UNKNOWN`, structure false, liquidity false, market-tradeable false, reward/risk unavailable, and explicit hard blocks. It labels the result `research_only_fail_closed_stage2_preview`. Therefore this pipeline cannot currently authorize BUY. This is a safety restriction, not a test pass for a production recommendation path.

### Component status summary

| Component | Weight | Implementation status | Production score status in current pipeline |
|---|---:|---|---|
| Wyckoff | 25% | Partial: candidate-event heuristics and bounded evidence balance | Conditionally scoreable only after complete OHLCV input-contract gate |
| Minervini trend | 25% | Partial: seven-condition trend template | Conditionally scoreable only after complete OHLCV input-contract gate |
| Relative strength | 15% | Implemented calculation; source/universe dependent | Conditional; requires verified final NEPSE benchmark, verified stock prices and >=80% universe coverage |
| Broker footprint | 10% | Partial: identity-gated broker breadth score | Conditional; requires complete admitted floorsheet rows and sufficient verified amount coverage/history |
| Volume/VSA | 10% | Partial: descriptive OHLCV heuristics | Conditionally scoreable only after complete OHLCV input-contract gate |
| Liquidity/tradability | 5% | Feature exists; pipeline input integration unproven / likely incomplete | Withheld unless 20 sessions of verified quote/depth fields reach the feature |
| Sector strength | 5% | Partial: constituent-return percentile, not full rotation specification | Conditional on verified effective-dated membership, exact calendar and price coverage |
| SMC | 5% | Experimental descriptive structure; no reviewed production score | Explicitly withheld (`experimental_only`, score null) |

## Composite scoring contract

**Source:** `backend/app/scoring_engine.py`

- `COMPONENT_WEIGHTS`: Wyckoff 25, trend 25, relative strength 15, broker 10, volume 10, liquidity 5, sector 5, SMC 5; `TOTAL_WEIGHT` is 100.
- `_score_value()` rejects booleans, non-finite values and values outside 0..100.
- `build_component_scores()` admits only a feature object whose status is exactly `observed`; all other statuses, missing features and null scores remain null.
- `score_scan()` applies each component weight once, divides by the sum of available weights, and reports coverage separately. It does not impute missing components.
- Coverage below 80% is insufficient and forces `NO_TRADE`; 80% to below 100% is provisional and cannot BUY; 100% is complete.
- BUY additionally requires HIGH Stage-1 quality, confirmed structure, liquidity, tradeable market, >=2R reward/risk, no hard blocks, and composite >=80.
- Ratings use the specified bands (95, 90, 85, 80, 70, 60, below 60). Probability is explicitly null; scores are not represented as probabilities.
- **Weight application:** correctly occurs once in `score_scan()`. Upstream feature functions emit their own 0..100 descriptors; no pre-weighting is visible in the inspected feature pipeline.
- **Trust boundary:** `score_scan()` accepts caller-supplied gate booleans and Stage-1 quality; it does not independently verify their provenance. The caller must bind these flags to independently verified evidence. The current `build_feature_snapshot()` avoids relying on them by hardcoding fail-closed values.

- **Trust-boundary test gap:** `backend/tests/test_scoring_engine.py::test_complete_high_quality_confirmed_setup_can_buy` supplies `HIGH`, `True` gate flags and `2.5R` directly, then confirms the pure scoring function can return `BUY`. This verifies gate evaluation, not evidence provenance. The inspected tests do not prove that untrusted/request-supplied flags are unable to authorize BUY or that only a server-created, evidence-bound qualification can satisfy the gates. Before production integration, add boundary tests for untrusted flags and missing, stale, mismatched-cutoff or unverifiable evidence; also prove the research-only preview cannot issue BUY. This is a future integration blocker, not evidence that the current hardcoded preview path issues BUY.

**Relevant tests:** `backend/tests/test_scoring_engine.py`, `backend/tests/test_scoring_feature_bundle.py`.

## Eight-component evidence table

### 1. Wyckoff — 25%

- **Specification:** `docs/WYCKOFF_CANDIDATE_EVENTS.md`; broader v3.1 prompt at `docs/NEPSE ELITE AI SCANNER PRO v3.0 and v3.1`.
- **Implementation:** `backend/app/wyckoff_features.py::wyckoff_event_features`; called by `backend/app/feature_pipeline.py::build_feature_snapshot`.
- **Inputs:** session_date, open, high, low, close, volume. Minimum 41 valid sessions. Uses prior 20-session support/resistance and volume baseline, prior 40-session range, relative volume and close-location value. The event rules identify Spring, Upthrust, SOS, JAC, SOW, LPS, Backup to Creek and LPSY candidates.
- **Provenance/time:** feature function itself validates dates and OHLCV shape but does not verify source IDs, payload hashes, corporate-action state or availability timestamps. The pipeline builds an as-of snapshot, checks a reviewed primary-exchange calendar, source/hash/price-basis/corporate-action fields, quarantine and per-symbol all-rows score eligibility before marking this feature scoreable.
- **Missing/coverage:** fewer than 41 sessions or missing required fields returns `insufficient_evidence` and null score; invalid/duplicate dates and invalid OHLCV raise errors. Pipeline contract failure changes status to `input_contract_unverified` and score null.
- **Score:** clipped `50 + 10 × (bullish candidate-event count − bearish candidate-event count)`; bounded 0..100. Not calibrated, not probability.
- **Observed status:** event/regime labels are explicitly candidate observations, not confirmed Wyckoff campaigns. Base/cause building, supply absorption, demand dominance, market regime and higher-timeframe confirmation are not fully represented by this event-count score.
- **Known limitation:** one breakout can add both SOS and JAC counts; one retest can add both LPS and Backup-to-Creek counts. The specification doc explicitly warns that related labels can increase the event-count balance. This may amplify one underlying event.
- **Existing tests:** `backend/tests/test_wyckoff_features.py` covers 40-session insufficiency, Spring, Upthrust, SOS/JAC, LPS/Backup, SOW/LPSY, duplicate dates and invalid OHLC.
- **Test gaps:** future-bar append invariance at each historical as-of date; corporate-action/availability gate integration; exact threshold boundaries (1.2x/1.5x volume and CLV); repeated-event weighting; stale source and missing-session/calendar cases.
- **Status:** PARTIAL.
- **Next action:** retain candidate-only status; test as-of invariance and event-count multiplicity before any calibration. Do not relabel candidate events as confirmed phases.

### 2. Minervini trend template — 25%

- **Specification:** `docs/TREND_AND_RELATIVE_STRENGTH.md` and v3.1 prompt.
- **Implementation:** `backend/app/trend_features.py::minervini_trend_template`; integrated in `build_feature_snapshot()`.
- **Inputs:** session_date, close, high, low; 252 distinct sessions required. Calculates 50/150/200 simple moving averages, 200-DMA slope versus 20 sessions earlier, 52-week high distance, and higher-high/higher-low versus the preceding 20-session window.
- **Provenance/time:** function validates date uniqueness and finite positive price values but does not independently check source lineage, corporate actions or availability. Pipeline provides the point-in-time/source/corporate-action gates and withholds the component if any OHLCV row for the symbol fails its contract.
- **Missing/coverage:** below 252 sessions returns null score; invalid/duplicate data raises. Seven boolean checks are equally weighted.
- **Score:** passed checks / 7 × 100, rounded to two decimals; bounded 0..100. The 25% composite weight is applied later exactly once by `score_scan()`.
- **Observed status:** deterministic trend-template observation, not a BUY signal. It does not estimate predictive probability.
- **Existing tests:** `backend/tests/test_trend_relative_strength.py::MinerviniTrendTests` covers <252 sessions, a rising series passing all checks, duplicate dates and invalid price.
- **Test gaps:** boundary fixtures for each of seven conditions; flat/sideways and declining series; point-in-time append invariance; corporate-action and stale-source gate integration.
- **Status:** PARTIAL (calculation implemented; production data eligibility remains upstream-dependent).
- **Next action:** add boundary/as-of tests only after review; preserve seven-condition definition and equal weighting.

### 3. Relative strength — 15%

- **Specification:** `docs/RELATIVE_STRENGTH_FEATURE_CONTRACT.md`, `docs/TREND_AND_RELATIVE_STRENGTH.md`.
- **Implementation:** `backend/app/relative_strength_features.py::relative_strength_universe`; integrated in `build_feature_snapshot()`.
- **Inputs:** stock close rows and NEPSE index close rows on exact common sessions. Horizons: 5, 21, 63 and 126 prior exchange-session intervals plus current session. Stock rows require verified source status, accepted price-basis and corporate-action statuses, source ID and 64-character payload digest. Benchmark requires `record_type=index_ohlcv`, `index_code=NEPSE`, verified source and finality status, source ID and digest.
- **Calculation:** excess return = stock return − NEPSE return. Horizon weights: 1W 20%, 1M 30%, 3M 30%, 6M 20%. Weighted excess return is converted to an average-tie cross-sectional percentile among eligible symbols.
- **Provenance/time:** adapter verifies the stated row fields and exact dates. The pipeline uses as-of snapshot records and canonical session evidence. The adapter does not itself check `available_at`; that is an upstream pipeline responsibility.
- **Missing/coverage:** requires at least 127 verified final benchmark sessions, every exact benchmark session for each stock, at least two eligible symbols and >=80% of expected universe coverage. No fill/interpolation/session substitution. Otherwise scores are null with explicit exclusion reasons.
- **Score:** 0..100 cross-sectional percentile, not probability. 15% weight applied once by composite.
- **Observed status:** calculation is implemented, but actual availability depends on a verified final NEPSE index series and complete verified adjusted/unadjusted stock prices. Issue #134 (official index endpoint evidence) and #6 (active universe) remain open in the audited repository issue list; this audit does not claim those source gates are satisfied.
- **Existing tests:** `backend/tests/test_relative_strength_features.py` and `backend/tests/test_trend_relative_strength.py::RelativeStrengthTests` cover weighted excess return/rank, unverified benchmark, price basis, missing exact session, universe coverage, duplicate benchmark date and invalid digest.
- **Test gaps:** exact 80% boundary and tie-percentile boundary; explicit availability-time boundary in adapter; corporate-action effective-time mismatch and stale benchmark snapshot tests.
- **Status:** PARTIAL — calculation complete; canonical source/universe availability not certified by this audit.
- **Next action:** verify the exact pinned official index and security-universe inputs before promoting any live RS score.

### 4. Broker footprint — 10%

- **Specification:** `docs/BROKER_FOOTPRINT_ENGINE.md`.
- **Implementation:** `backend/app/footprint_features.py::broker_footprint_features`, with upstream normalized broker party aggregation and `backend/app/feature_pipeline.py::build_feature_snapshot`. Rolling-profile context is separately bridged by `backend/app/broker_profile_scanner_bridge.py::build_broker_profile_scanner_context`.
- **Inputs:** trade_date, symbol, side, amount, quantity, identity_status, broker_entity_id, source_broker_code. Verified canonical broker IDs enter ranked broker tables; unmapped/ambiguous/rejected rows remain in gross-amount, quantity and observation coverage denominators.
- **Provenance/time:** footprint function expects normalized party rows. Pipeline admits only as-of rows with confirmed-open calendar status, verified-complete floorsheet coverage, verified source, source ID and payload digest. Effective-dated broker identity must already have been resolved upstream. The rolling-profile bridge requires timezone-aware decision/as-of timestamps and rejects snapshots after decision time, but it intentionally exposes descriptive context only.
- **Windows/coverage:** 1D, 1W, 1M, 3M, 6M, 1Y and 2Y. Score requires >=80% verified gross-amount coverage, nonzero verified gross and at least the configured minimum observed sessions (default 5, capped by window size). The pipeline uses the per-security 1W feature for the 10% component.
- **Score:** clipped directional broker breadth: 50 + 100 × (net buyer broker count − net seller broker count) / verified broker count. It is uncalibrated and not ownership/manipulation evidence. Weight applied once by composite.
- **Missing/coverage:** schema absence, no rows, insufficient identity amount coverage or inadequate history yields null score. Unresolved identities are not guessed or merged.
- **Observed status:** verified execution-channel activity only; broker flow does not prove beneficial ownership, operator activity or manipulation. Rolling-profile bridge is explicitly `descriptive_only`, `score_eligible=false`, with score null; do not confuse it with the separate footprint score producer.
- **Existing tests:** `backend/tests/test_footprint_features.py` covers verified/unresolved identity accounting, exact decimals, broker ranking and persistence; `backend/tests/test_broker_profile_scanner_bridge.py` covers descriptive-only behavior, future snapshot, policy, minimum broker count, incomplete coverage, duplicates and timezone; `backend/tests/test_broker_rolling_profiles.py` covers complete/incomplete sessions, late rows and duplicate natural keys; `backend/tests/test_feature_pipeline.py` covers broker integration.
- **Test gaps:** per-security 1W score exact 80% amount boundary; broker ID effective-date conflict at the feature boundary; duplicate party lineage and source-session reconciliation through the complete scoring path; source freshness and stale profile tests across every window.
- **Status:** PARTIAL — scoring producer exists, but only on verified normalized source rows; separate rolling-profile bridge is not a score.
- **Next action:** retain identity/coverage gates; test the exact per-symbol score handoff and stale/effective-dated identity boundary.

### 5. Volume/VSA — 10%

- **Specification:** `docs/VOLUME_VSA_FEATURES.md`.
- **Implementation:** `backend/app/volume_vsa_features.py::volume_vsa_features`; integrated in `build_feature_snapshot()`.
- **Inputs:** session_date, OHLC, volume; default 20-session prior baseline and minimum 21 valid sessions. Computes relative volume/spread, close-location value, price change and prior-range breakout/breakdown.
- **Rules:** volume expansion >=1.5x, dry-up <=0.7x, wide spread >=1.5x, narrow spread <=0.7x, CLV >=0.70 near high and <=0.30 near low.
- **Provenance/time:** feature validates OHLCV/date consistency but relies on pipeline for as-of snapshot, verified source/hash, corporate-action and calendar gates.
- **Score:** clipped 50 plus 10 per bullish evidence condition minus 10 per bearish condition. Bounded 0..100; descriptive balance, not probability. Weight applied once by composite.
- **Missing/coverage:** missing required fields or <21 sessions returns null; duplicate dates, non-finite and impossible OHLCV rejected.
- **Observed status:** volume response descriptor only. It does not establish operator intent; full VSA effort-versus-result, absorption and climax interpretation is not calibrated in this score.
- **Existing tests:** `backend/tests/test_volume_vsa_features.py` covers short history, expansion/strong close, dry-up/narrow spread, missing OHLC, duplicate dates and non-finite volume.
- **Test gaps:** exact threshold boundaries; zero prior average volume/spread; future append invariance; stale-source and corporate-action integration; whether multiple correlated conditions overweight one bar.
- **Status:** PARTIAL.
- **Next action:** retain descriptive-only language and add boundary/as-of tests before any calibration.

### 6. Liquidity/tradability — 5%

- **Specification:** v3.1 prompt and docstring in `backend/app/liquidity_features.py`. The function explicitly states that its score is not execution approval.
- **Implementation:** `backend/app/liquidity_features.py::liquidity_tradability_features`; called by `backend/app/feature_pipeline.py::build_feature_snapshot`.
- **Inputs:** 20 exact canonical sessions for each symbol; turnover, trade_count, best_bid, best_ask, bid_depth, ask_depth, verified source status, source ID and payload SHA-256. It computes median turnover, trade count, quoted spread and displayed depth, then equal-weight cross-sectional percentiles.
- **Coverage/missing:** >=2 observed symbols and >=80% expected-universe coverage required; every one of the last 20 sessions must have all required fields for each scored symbol. Missing/unverified rows or sessions withhold the score. Crossed books and duplicate symbol/session keys are rejected.
- **Score:** average of four metric percentiles, bounded 0..100. No absolute tradability threshold is inferred; no market-impact/fill simulation. `execution_approval` is always false. Composite weight applied once.
- **Integration finding:** `build_feature_snapshot()` calls `liquidity_tradability_features(prices, ...)`, where `prices` is assembled from `record_type=ohlcv` observations. The liquidity function requires quote/depth fields (`best_bid`, `best_ask`, `bid_depth`, `ask_depth`) in addition to turnover/trade_count. No explicit order-book/quote-record join is present in the inspected pipeline. Unless those quote fields are embedded in the OHLCV rows, the adapter will skip them and return insufficient evidence. This is a code-path integration gap requiring confirmation against the actual canonical row schema, not proof that quote data does not exist elsewhere.
- **Existing tests:** `backend/tests/test_liquidity_features.py` covers complete verified universe, unverified rows, missing session, duplicate symbol/session, crossed book and short calendar.
- **Test gaps:** pipeline-level test proving quote/depth rows are supplied; exact 80% universe boundary; stale quote timestamp/freshness; zero turnover/trade count and spread/depth boundaries; execution/fill-risk remains separate.
- **Status:** PARTIAL / INTEGRATION BLOCKED pending source-schema and quote-join evidence.
- **Next action:** inspect canonical quote/order-book schema and add an explicit timestamped adapter/join only if supported by approved evidence. Do not synthesize order-book depth from OHLCV.

### 7. Sector strength — 5%

- **Specification:** v3.1 prompt; implementation contract in `backend/app/sector_strength_features.py` docstring and `build_feature_snapshot()` membership gate.
- **Implementation:** `backend/app/sector_strength_features.py::sector_strength_features`.
- **Inputs:** price rows; verified symbol-to-sector mapping; complete expected point-in-time sector member universe; canonical session dates. Horizons 5/21/63/126 intervals. Computes median constituent return per sector and cross-sector percentile rank.
- **Provenance/time:** feature function checks membership status, source ID and 64-character digest, but does not independently validate effective dates or availability timestamps. Pipeline checks `status=verified`, `as_of_status=verified`, effective_from/effective_to against the latest canonical session, source ID and digest. The separately supplied membership object is not visibly checked for an `available_at <= decision_time` timestamp in this code path; that is a point-in-time evidence gap to close before production use.
- **Coverage/missing:** requires >=127 canonical sessions and >=80% constituent coverage for each horizon. Missing member/session data is not imputed. The sector score is withheld unless all four horizon ranks exist.
- **Score:** average of four cross-sector percentile ranks, bounded 0..100. This is a constituent-return descriptor, not an official sector-index return. Weight applied once by composite.
- **Specification gap:** v3.1 sector rotation also asks for volume expansion, broker participation, turnover growth and momentum. This feature currently scores median constituent returns/relative ranks only; it does not incorporate those additional dimensions.
- **Existing tests:** `backend/tests/test_sector_strength_features.py` covers observed ranks, unverified membership, missing intermediate session, duplicate symbol/session, missing verified universe and short calendar.
- **Test gaps:** effective-date and membership-availability boundary tests through the pipeline; exact 80% member-coverage boundary; stale/future membership; sector turnover/volume/broker dimensions are not implemented in this score.
- **Status:** PARTIAL; source membership and point-in-time availability still need qualification.
- **Next action:** obtain approved effective-dated membership and explicit availability evidence; decide whether the 5% component specification remains return-only or requires separately evidenced additional features. Do not infer official sector-index performance.

### 8. SMC confirmation — 5%

- **Specification:** `docs/SMC_STRUCTURE_MULTITIMEFRAME.md`; v3.1 prompt.
- **Implementation:** `backend/app/smc_features.py::smc_features`, `backend/app/smc_confluence.py::evaluate_confluence`, integrated in `build_feature_snapshot()`.
- **Inputs:** validated OHLC bars. Minimum 10 sessions. Two-bar left/right pivot confirmation; BOS/CHoCH, FVG formation/mitigation, liquidity-sweep candidates and premium/discount context. Weekly/monthly aggregations exclude the latest potentially incomplete calendar bucket.
- **Provenance/time:** `smc_features` validates dates and OHLC values but relies on feature pipeline for Stage-1/as-of/source/calendar gates. Pivot event timestamps use the bar on which the two right-hand confirmation bars are available.
- **Score:** descriptive feature currently calculates an uncalibrated directional heuristic; `smc_confluence.py` is explicitly experimental. The feature pipeline forcibly rewrites SMC status to `experimental_only` and score to null before the production scoring adapter. `build_component_scores()` accepts only `status=observed`, so SMC contributes no production weight.
- **Missing/coverage:** <10 sessions returns null; invalid/duplicate OHLC rejected. Confluence requires explicit eligibility/research-only inputs and remains no-trade / no production score.
- **Observed status:** structure events are mechanical chart candidates, not proof of institutional orders or verified order-book liquidity. SMC production scoring is deliberately unavailable.
- **Existing tests:** `backend/tests/test_smc_features.py` covers minimum history, FVG, mitigation, pivot confirmation, partial weekly/monthly buckets, BOS/CHoCH, sweeps, duplicate and invalid OHLC. `backend/tests/test_smc_confluence.py` covers experimental-only output, missing evidence, invalidated zone and eligibility/direction gates. `backend/tests/test_scoring_feature_bundle.py` verifies experimental SMC is withheld.
- **Test gaps:** no reviewed/calibrated production SMC mapping; no walk-forward validation; explicit as-of append-invariance and market-session boundary tests; no verified order-book evidence linkage.
- **Status:** BLOCKED for production scoring; descriptive/experimental only.
- **Next action:** keep 5% null and preserve the production gate until a separate reviewed methodology, calibration evidence and independent acceptance exist.

## Cross-cutting feature-pipeline findings

**Source:** `backend/app/feature_pipeline.py::build_feature_snapshot`.

1. Point-in-time snapshot and quarantine filtering are present. The pipeline validates a reviewed primary-exchange session calendar and applies date/availability, source ID, SHA-256, price-basis and corporate-action checks to OHLCV. Broker rows require confirmed-open sessions, verified-complete floorsheet coverage, source validation and digest.
2. OHLCV score eligibility is all-or-nothing per symbol: every raw OHLCV input row for that symbol must pass the contract. This is conservative and avoids scoring a partially unverified symbol history.
3. Sector membership is supplied separately and is checked for effective interval, status, source ID and digest, but the inspected membership gate does not require/check an availability timestamp against decision_time.
4. Liquidity quote/depth input handoff is not demonstrated: the pipeline passes the OHLCV `prices` list to a feature requiring best bid/ask and displayed depth.
5. SMC is always forced to experimental/null before component scoring.
6. The aggregate call always supplies UNKNOWN Stage-1 quality, false structure/liquidity/market flags, no reward/risk and hard blocks. It labels outputs research-only. Therefore this path is not a live recommendation path and must not be represented as one.
7. No complete canonical production dataset was supplied or executed in this audit; no real-stock component scores, coverage, BUY/SELL/HOLD performance or backtest metrics are claimed.

## Existing test inventory inspected (not rerun)

- Composite: `backend/tests/test_scoring_engine.py`, `backend/tests/test_scoring_feature_bundle.py`.
- Pipeline: `backend/tests/test_feature_pipeline.py`.
- Wyckoff: `backend/tests/test_wyckoff_features.py`.
- Trend/RS: `backend/tests/test_trend_relative_strength.py`, `backend/tests/test_relative_strength_features.py`.
- Broker: `backend/tests/test_footprint_features.py`, `backend/tests/test_broker_profile_scanner_bridge.py`, `backend/tests/test_broker_rolling_profiles.py`, `backend/tests/test_broker_aggregation.py`.
- Volume: `backend/tests/test_volume_vsa_features.py`.
- Liquidity: `backend/tests/test_liquidity_features.py`.
- Sector: `backend/tests/test_sector_strength_features.py`.
- SMC: `backend/tests/test_smc_features.py`, `backend/tests/test_smc_confluence.py`.

Existing synthetic tests cover many normal, missing, invalid and duplicate-input cases. Gaps identified above remain untested or are explicitly unimplemented. No test result is asserted by this report because the tests were not executed during this audit.

## Ranked gap register

| Rank | Gap | Impact | Required evidence/action |
|---:|---|---|---|
| 1 | Scoring API accepts caller-supplied Stage-1/gate flags without binding them to evidence provenance | A future caller could satisfy the pure BUY gate with untrusted booleans; current pipeline itself remains hardcoded fail-closed | Add a server-created evidence-bound qualification boundary and tests for untrusted, stale, mismatched-cutoff and unverifiable evidence before production integration |
| 2 | Current feature pipeline hardcodes Stage-1 UNKNOWN, structure/liquidity/market false, RR unavailable and hard blocks | Prevents all BUY decisions in this path; correctly fail-closed | Separate reviewed integration of real Stage-1, structure, market and trade-plan gates; preserve no-BUY until qualified |
| 3 | SMC is always experimental/null in production bundle | 5% permanently missing; full 100% coverage and BUY impossible through this pipeline | Separate methodology review, calibration/walk-forward and independent approval before changing status |
| 4 | Liquidity feature requires quote/depth fields but pipeline passes OHLCV price rows without visible quote join | Likely liquidity component unavailable | Verify canonical quote schema and add timestamped evidence-backed join, or retain null |
| 5 | Sector membership availability timestamp is not checked against decision_time in the inspected supplied-object gate | Point-in-time membership may be stale/late despite effective-date check | Bind source availability timestamp and review status to decision_time |
| 6 | RS depends on verified final benchmark and complete eligible universe; official index/universe issues remain open | RS score may be null across the universe | Verify pinned official benchmark and active universe evidence |
| 7 | Wyckoff score counts related candidate labels separately | Potential event-count amplification; not calibrated | Add event-family weighting/append-invariance research before calibration; no logic change in this audit |
| 8 | Sector score omits v3.1 volume expansion, broker participation and turnover growth | Partial implementation of requested sector rotation score | Specify and evidence each additional input before adding it |
| 9 | Broker/VSA scores are uncalibrated descriptive heuristics | Not predictive probabilities or standalone signals | Walk-forward calibration on eligible point-in-time history; keep current descriptive labels |
| 10 | Unit tests are synthetic and were not run in this audit | No live historical performance or exact-head execution proof | Run exact-head tests in CI; separately qualify historical data before backtest claims |

## Acceptance disposition

- **Composite weights and missing-data/coverage logic:** IMPLEMENTED in inspected source.
- **BUY safety gate:** IMPLEMENTED in composite function; current pipeline intentionally hardcodes blockers and remains research-only.
- **Wyckoff, trend, RS, broker, volume, liquidity, sector:** PARTIAL / conditional as detailed above.
- **SMC production component:** BLOCKED / experimental-only.
- **Production recommendations and historical backtest performance:** NOT ESTABLISHED by this audit.
- **Code changes:** none.
- **Scoring/weights/data changes:** none.
- **BUY/SELL/HOLD activation:** none.
- **Test execution:** not performed in this read-only audit.
- **Required next step:** review this audit report before any IDPAT implementation or scoring logic changes.
