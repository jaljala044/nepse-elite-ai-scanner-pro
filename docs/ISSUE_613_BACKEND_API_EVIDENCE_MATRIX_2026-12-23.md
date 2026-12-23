# Issue #613 — backend API contract and evidence availability matrix

**As of:** 2026-12-23  
**Repository baseline:** `main` at `d39b18fa540da68b7bfe194a1367b528bac26e3d`  
**Disposition:** code-level contracts are present for several successor research APIs; the original BE16–BE25 branch is closed unmerged and must not be revived. External staging and several source/data qualifications remain **NOT EXECUTED / NOT QUALIFIED**. This matrix is a read-only reconciliation, not a certification or deployment approval.

## Scope and evidence rules

This document maps the original Agent 2 BE16–BE25 scope to the current `main` implementation. It does not copy code from closed PR #614, alter frontend/browser ownership, probe any external service, read secrets, change raw data, or promote evidence. Synthetic tests establish code contracts only; they do not establish live source availability, source rights, exchange completeness, or deployed behavior.

## BE16–BE25 evidence matrix

| ID | Contract / question | Current-main implementation and regression evidence | Status | Remaining qualification |
|---|---|---|---|---|
| BE16 | NABIL candidate-history HTTP 401 root cause | Historical issue evidence records unauthenticated requests returning 401 with `WWW-Authenticate: Basic realm="restricted"` and authenticated trusted-proxy requests returning 200 JSON with `Cache-Control: private, no-store` (Issue #613 comments [7486136479](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/issues/613#issuecomment-7486136479), [7486475534](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/issues/613#issuecomment-7486475534)). | **Packaged proxy behavior explained; external origin NOT EXECUTED.** The 401 is expected when the Basic-auth boundary is not satisfied; it is not evidence to weaken route authentication. | The connected Render workspace was inspected on 2026-12-22 and exposed zero services; no deployed staging origin was available. An authorized origin and credentials must be supplied by the deployment owner before an external probe can run. |
| BE17 | History/chart auth, identity propagation, expiry/revocation, no-store | Current-main authenticated research boundaries: `backend/app/horizon_research_api.py` and `backend/app/scoped_history_api.py`; route protection: `backend/app/broker_research_security.py`, `backend/app/private_accounts.py`, `deploy/staging/Caddyfile.example`. Tests: `backend/tests/test_horizon_research_api.py`, `backend/tests/test_scoped_history_api.py`, `backend/tests/test_broker_research_security.py`, `backend/tests/test_staging_proxy_contract.py`. | **Current successor API security contract covered in code/tests.** | The old candidate-history/daily/intraday routes from the 7-Dec branch are not the current route contract. No external deployed-origin/browser session evidence is available. Keep the old Basic-auth and server-owned identity boundary intact. |
| BE18 | Six equity-tab backend contracts | Agent 1 PR #855 defines exactly six UI tabs and their renderer destinations: Overview (`#stock-overview-title`, values populated by the shared selected-symbol shell), Chart (`#price-chart`), AI Scanner (`#scanner`), Financials (explicit UNKNOWN; no financial feed), Broker Activity (`#broker`), and Floorsheet (`#actual-profile`). Its patch changes `frontend/index.html` and `frontend/stock-detail-tabs.js`; exact head `c9f3430d660de62270f914d0fd870d2335591372`. | **UI TAB CONTRACT IDENTIFIED; PR #855 OPEN/UNMERGED. BACKEND ROUTE MAPPING PARTIAL.** | The tab renderer navigates to existing DOM targets; it does not define a one-to-one versioned API contract. Backend producer routes still require per-view request/response tracing and exact endpoint verification. Do not treat the UI patch as proof of data availability. |
| BE19 | Four horizons: T+2, swing, positional, investment | `backend/app/horizon_research_api.py` restricts horizon to `t_plus_2`, `swing`, `positional`, `investment`, rejects extra/caller evidence fields, returns `NO_TRADE`, `research_only=true`, `production_eligible=false`, `buy_authorized=false`. Test: `backend/tests/test_horizon_research_api.py`. | **CODE CONTRACT PRESENT; research-only.** | Deployment-owned reviewed-risk provider is not provisioned. No action field may be inferred or enabled from this API's synthetic tests. |
| BE20 | Freshness and upstream failure propagation | `GET /v1/market-health` in `backend/app/main.py` explicitly returns `insufficient_evidence`, null decision session/score, 0% coverage and all five components missing when trusted persistent evidence is not connected. | **FAIL-CLOSED AVAILABILITY SIGNAL PRESENT; LIVE FRESHNESS NOT QUALIFIED.** | No current-main source-adapter-to-live-route timestamp/fallback trace proves live upstream freshness. Do not label a missing or stale feed as fresh. |
| BE21 | Forming vs final sector-index records | Current sector evidence code: `backend/app/sector_evidence_reconciliation.py`, `backend/app/sector_membership_manifest.py`, `backend/app/verified_sector_rotation.py`. Tests: `backend/tests/test_sector_evidence_reconciliation.py`, `backend/tests/test_sector_membership_manifest.py`, `backend/tests/test_verified_sector_rotation.py`. | **VALIDATION LOGIC PRESENT; live source reconciliation NOT QUALIFIED.** | No new raw capture or official finality evidence was collected for this task. Each record still needs source identity, capture/availability timestamp, session/date, duplicate/partial/finality classification and exact canonical mapping. |
| BE22 | Financial units, currency, scale, reporting period, provenance | `backend/app/financial_report_evidence.py` validates secure source URL, payload SHA-256, acquisition/publication timestamps, reporting period and numeric metrics; `backend/app/fundamental_evidence.py` applies the consumer validation contract. Test: `backend/tests/test_financial_evidence_security.py`. | **PROVENANCE CONTRACT PRESENT; METRIC UNIT/SCALE NOT QUALIFIED.** | A source-declared statement label is not a metric-level unit/scale map. Missing mappings remain unavailable; do not infer currency, scale or period from field names or a table-wide label. |
| BE23 | Floorsheet discovery, date/session coverage, symbol matching, completeness, zero activity vs missing, pagination, duplicates, hash and rights | `backend/app/floorsheet_contract.py` validates typed contract rows, exact dates/identifiers, decimal values, amount reconciliation and duplicate/conflict classification. Test: `backend/tests/test_floorsheet_contract.py`. Source/coverage helpers include `floorsheet_coverage.py`, `floorsheet_source_capture.py`, `floorsheet_source_profiles.py`; corresponding tests are present. | **ROW CONTRACT PRESENT; END-TO-END DISCOVERY/RIGHTS/COMPLETENESS NOT QUALIFIED.** | Row parsing tests do not prove pagination exhaustion, complete session coverage, zero-activity vs missing, or upstream rights. Require source hash, page counts/tokens, exact session coverage and permission evidence before any availability claim. |
| BE24 | Dashboard as-of/freshness vs raw source timestamps and loaded-generation manifests | `/v1/market-health` currently returns no decision session and explicitly identifies disconnected verified sources. | **SAFE WITHHOLDING; TIMESTAMP RECONCILIATION NOT EXECUTED.** | No raw source timestamp plus loaded-generation manifest pair was available to resolve the November 20 vs December 3 discrepancy. Do not choose either date without exact source evidence. |
| BE25 | Contract fixtures and regression tests for auth, missing/stale/partial/malformed/upstream failure | The current-main tests listed above cover successor horizon/history/security, financial evidence, sector evidence, market-health and floorsheet contracts. | **CODE REGRESSION COVERAGE PRESENT FOR LISTED CONTRACTS; NOT A LIVE DATA ACCEPTANCE.** | Current-main `backend-tests` run on exact SHA `d39b18fa540da68b7bfe194a1367b528bac26e3d` succeeded: [run 51317611656](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/51317611656). This is one backend workflow, not proof of the unavailable external-origin or live-source gates. |

## Current API surface and important route distinction

Current `backend/app/main.py` registers `/v1/research/horizon-screen` and `/v1/research/scoped-history` through routers, and exposes `/v1/data/{symbol}`, `/v1/volume-profile/{symbol}`, `/v1/broker/summary/{symbol}`, scanner and research endpoints. The old `/v1/research/candidate-history/{symbol}` and old chart probe paths from the original BE16 branch are not the current-main route contract. Do not revive those paths as a fix; qualify the current endpoint mapping with Agent 1 before adding any new backend route.

## Agent 1 six-tab UI mapping (PR #855, inspected 2026-12-23)

The current Agent 1 patch replaces the prior seven-tab shell with six tabs. This closes the *tab naming/navigation identification* part of BE18, but does not by itself close backend API contract qualification:

| UI tab | Current UI target / behavior in PR #855 | Backend qualification |
|---|---|---|
| Overview | Reads the selected-symbol shell's populated overview date, OHLC and observed 52-week range fields; links to `#stock-overview-title`. | The source request and producer route that populate these fields are not established by the tab renderer. Trace the shell's symbol-history load before asserting a route. |
| Chart | Links to `#price-chart`; history chart remains a separate view. | Current-main historical data route is `GET /v1/data/{symbol}`; verify caller, authentication and actual payload use in the shell before treating it as the chart's confirmed producer. |
| AI Scanner | Links to `#scanner`; explicitly states production recommendations are disabled. | Scanner route(s) exist in `backend/app/main.py`; no BUY/SELL action or production authorization is implied. |
| Financials | Renders explicit UNKNOWN until point-in-time issuer evidence with reporting period, publication time, provenance, units and numeric inputs is available. | No connected verified issuer financial feed is established. Keep fields unavailable; do not infer values or units. |
| Broker Activity | Reads broker status/context status and links to `#broker`. | Existing routes include `GET /v1/broker/summary/{symbol}`; confirm the frontend request parameters and source evidence before claiming this is the exact producer. |
| Floorsheet | Reads reviewed-profile status, distinguishes partial/unavailable from zero trades, links to `#actual-profile`. | Existing route includes `GET /v1/volume-profile/{symbol}?start=...&end=...`; row contract exists, but source rights, complete pagination/session coverage and zero-activity semantics remain unqualified. |

PR #855 exact head `c9f3430d660de62270f914d0fd870d2335591372` was inspected read-only and remains open/unmerged. Its UI changes are not copied into this backend evidence PR. The chart, scanner, broker and floorsheet route associations above are candidate existing routes to verify against actual frontend callers; they are not asserted as fully proven request/response bindings.

## Superseded work and preservation

- PR #614 (`agent2/be16-be25-api-evidence-contracts`) was closed **unmerged** on 2026-12-23. It contains historical work and test evidence, but its base/route assumptions are not the current `main` contract. Do not reopen or cherry-pick the branch wholesale.
- PR #670's browser-side credentialed same-origin behavior and 401/403 presentation belongs to Agent 1; no frontend files are changed here.
- No raw NEPSE data, certification ledger, source registry, deployment configuration, admission state or production service is modified by this matrix.
- Production remains research-only / HOLD; AI/BUY disabled; canonical admissions remain zero; no additional spend or deployment is authorized.

## Concrete external closure inputs

1. Deployment owner supplies an existing authorized HTTPS staging origin and test credentials through the approved secret channel. Do not place credentials in issue comments, source, or this document.
2. Run the already existing sanitized probe against that origin with real `release_id` and `generation_id`; classify authenticated/unauthenticated status, identity, route response, exact `Cache-Control` directives and returned chart data separately.
3. Agent 1 supplies the current six-tab endpoint mapping; backend owners then mark each producer contract against its actual route and test.
4. Source owners supply raw, hash-bound sector/floorsheet/financial/dashboard evidence including availability/publication timestamps, source rights, finality and completeness metadata. Missing unit mappings remain unavailable.
5. Reconcile the market dashboard as-of discrepancy only from the exact raw source timestamps and loaded-generation manifest.

**Closure rule:** keep Issue #613 open until the external staging probe and remaining endpoint/source evidence are supplied and independently reviewed, or the owner records a deliberate scope disposition. CI success and synthetic fixtures alone do not satisfy those gates.


- PR #614 (`agent2/be16-be25-api-evidence-contracts`) was closed **unmerged** on 2026-12-23. It contains historical work and test evidence, but its base/route assumptions are not the current `main` contract. Do not reopen or cherry-pick the branch wholesale.
- PR #670's browser-side credentialed same-origin behavior and 401/403 presentation belongs to Agent 1; no frontend files are changed here.
- No raw NEPSE data, certification ledger, source registry, deployment configuration, admission state or production service is modified by this matrix.
- Production remains research-only / HOLD; AI/BUY disabled; canonical admissions remain zero; no additional spend or deployment is authorized.

## Concrete external closure inputs

1. Deployment owner supplies an existing authorized HTTPS staging origin and test credentials through the approved secret channel. Do not place credentials in issue comments, source, or this document.
2. Run the already existing sanitized probe against that origin with real `release_id` and `generation_id`; classify authenticated/unauthenticated status, identity, route response, exact `Cache-Control` directives and returned chart data separately.
3. Agent 1 supplies the current six-tab endpoint mapping; backend owners then mark each producer contract against its actual route and test.
4. Source owners supply raw, hash-bound sector/floorsheet/financial/dashboard evidence including availability/publication timestamps, source rights, finality and completeness metadata. Missing unit mappings remain unavailable.
5. Reconcile the market dashboard as-of discrepancy only from the exact raw source timestamps and loaded-generation manifest.

**Closure rule:** keep Issue #613 open until the external staging probe and remaining endpoint/source evidence are supplied and independently reviewed, or the owner records a deliberate scope disposition. CI success and synthetic fixtures alone do not satisfy those gates.
