# MonkeyCode frontend review — verification report (PR #608)

Date: 2026-12-07. Verified head before this commit: `b3931542`
(`recovery/monkeycode-frontend-2026-12-07`, base `agent9/l3-integrated-qualification`).

Scope: all 32 PR #599 review comments in `review-crosswalk.csv`. Corrections already
present in the candidate were verified against source; one residual defect was found
and fixed in this commit. Agent-owned lanes were checked for duplication only — no
Agent 1 (FE lane) or Agent 2 code was modified.

## Candidate-lane corrections verified (route `v2-agent-09`, status CORRECTION_IN_CANDIDATE)

| Review ID | File | Finding | Verified fix |
|---|---|---|---|
| 4817868751 / 4817899561 | app.js | `innerHTML` interpolation of upstream index/mover/sector labels (XSS, CWE-79) | Rows built with `createElement`/`createTextNode`; `textContent` only. No `innerHTML`/`outerHTML`/`insertAdjacentHTML` remains in app.js. |
| 4817868760 / 4817899566 | app.js | Null `change`/`perChange` → `toFixed` crash; sector `value:null` rendered `-100.00%` | `overviewNumber()` returns `Unavailable` for non-finite values; sector change requires finite value and **positive** previous value (see fix below). |
| 4817868765 / 4817899571 | app.js | Health gauge received response object → `[object Object]` label | `renderHealthGauge(score,"Market health")` — string label; test asserts `aria-label="Market health 42.0 of 100"`. |
| 4817868770 / 4817899574 | app.js | Failed `/v1/live/market` left all four cards at `Loading…` | `populateDashboardCards(null)` on rejected/absent result → every card renders `Unavailable`; test covers both paths. |
| 4817886443 / 4817886449 | financial-dashboard.js | Older/superseded symbol requests overwrite newer panel or clear it on failure | Per-call `loadGeneration`; success and catch paths both bail when stale; host cleared at request start. Test: superseded success and failure cannot displace `LATEST`. |

`frontend/public-build/*` copies verified byte-identical to sources (`build.mjs`
copies them verbatim; diff clean).

## Fix added in this commit

- `frontend/app.js` + `frontend/public-build/app.js`: sector percent change now
  requires `previous_value > 0` (was `!== 0`). A negative previous value produced a
  sign-flipped percentage; the review required a positive previous value.
- `frontend/dashboard-contract.test.cjs`: added a `previous_value: -5` sector row
  asserting `Unavailable`.

## Agent-owned lanes — verified, not duplicated

- `VERIFY_ON_CURRENT_SOURCE` ×15 and `VERIFY_CONSUMER_CONTRACT` ×2 and the three
  `portfolio.js` lane items are routed to `v2-agent-01`. Agent 1's lane
  (`agent1/pr610-review-remediation` @ `72cf91f4`, carried into combined qualification
  `agent9/combined-p0-qualification-2026-12-07` @ `06098abf`) contains distinct
  corrected versions of every flagged file (`actual-profile`, `chart`, `phase1-shell`,
  `live`, `broker-context`, `release-status`, `agent6-history`, `agent6-market`,
  `v31-research`, `portfolio`). Those corrections are preserved there; PR #608 does
  not touch them.
- `4817886437` (declared metric-unit contract) is routed `v2-agent-02` and remains
  PENDING. Interim state on this branch: name-guessed unit suffixes were removed;
  declared `kind[name]` units still render when the API supplies them. The explicit
  metric-unit map and `_fundamentals_view()` unit pass-through belong to Agent 2.
- `4817908223` (`evidence/nepse_v31_release_decision.json` stale matrix metadata) is
  outside the frontend scope and is not in the crosswalk; flagged for the evidence
  owner.

## Test evidence (this commit)

Runner: Node v24.22.1 via `ELECTRON_RUN_AS_NODE=1` (no system Node on this host).

- `node --check` on all 20 shell files: PASS.
- `portfolio-format.test.cjs`: 11 cases PASS.
- `portfolio-allocation.test.cjs`: 14 assertions PASS.
- `portfolio.test.cjs`: 2/2 PASS.
- `chart-primary-scope.test.cjs`: PASS.
- `dashboard-contract.test.cjs`: 2/2 PASS (overview failure/null handling,
  financial superseded-request guard, negative-previous-value sector).
- `pwa-contract.test.cjs`: PASS (27 shell assets, 3 icons).

Hosted CI: `frontend-build.yml` (npm run check + isolated build + artifact) runs on
this PR's `frontend/**` paths; result recorded on the pushed head.

## Browser evidence

`public-build/` served statically (`python3 -m http.server 8791`) with all `/v1/*`
endpoints unreachable — exercises the failed-request path end to end.

- Chrome headless (`--headless=new`, desktop 1440px and mobile 390px,
  `--virtual-time-budget=8000`) screenshots:
  `screenshots/dashboard-desktop-unavailable.png`,
  `screenshots/dashboard-mobile-unavailable.png`.
- `--dump-dom` on the same page confirms all four overview cards render
  `Unavailable` (not `Loading…`): `overview-indices`, `overview-breadth`,
  `overview-tops`, `overview-sectors` — the PR #599 stuck-loading defect is closed
  in a real browser at both viewport sizes.

## Remaining blockers

- Playwright suite (`research-workspace.browser.cjs`) requires a Playwright
  Chromium build not installed on this host ($0 budget — no downloads); the
  headless-Chrome checks above cover the corrected failure paths. Hosted/staging
  browser acceptance remains with Agent 9.
- Agent 1 lane items and the Agent 2 unit-contract item remain open on their owners.
