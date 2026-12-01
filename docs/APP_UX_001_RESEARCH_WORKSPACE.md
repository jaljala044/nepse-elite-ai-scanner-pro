# APP-UX-001 Research workspace

The responsive overview adds shortcuts to the scanner and chart, separates connection state from readiness counts, and keeps evidence and production controls visible. The scanner adds evidence-cohort counts, a filtered result table, keyboard submission and focus on selected evidence details. Request generations prevent edited inputs from displaying stale results.

**COMPLETED_PREVIOUSLY — SKIPPED:** The existing research endpoints, historical chart, broker modules and read-only portfolio remain in service. Portfolio write controls are tracked separately in [PR #522](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/pull/522).

## Verification

```sh
npm --prefix frontend install --no-package-lock --ignore-scripts
npm --prefix frontend run check
npm --prefix frontend run build
node frontend/research-workspace.browser.cjs
```

The optional browser smoke test requires Playwright and Chromium. Set `NEPSE_TEST_CHROMIUM` to use an installed Chromium binary. It serves the built interface locally and uses intercepted research API responses, so it exercises interaction, request shape, filtering, stale responses, empty results and errors without a live data provider. Fixtures do not ship in the frontend build.

Release still requires a staging check against the deployed research API, authenticated portfolio gateway, and project approval. The interface continues to show the existing research-only policy and gated data states.
