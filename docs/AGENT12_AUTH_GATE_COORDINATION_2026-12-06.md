# Agent 12 — authentication gate coordination and independent-testing record

Date: 2026-12-06. Scope: P0 independent application testing (phase 2).
Production remains HOLD, AI recommendations and BUY signals remain disabled,
`admitted_records=0`. No merge, approval or deployment is claimed here.

## 1. Authentication gate contract

> Superseded for the development rows by the P0 final hardening (`074c217`): an
> unset mode no longer keeps the local contract, and a development mode also
> requires `NEPSE_ALLOW_UNAUTHENTICATED_DEVELOPMENT=1`. Staging is now a
> secured environment. See `AGENT12_P0_FINAL_HARDENING_2026-12-06.md`.

`backend/app/main.py` decides per request whether the authentication perimeter
applies:

```python
if (
    _deployment_mode_requires_auth()
    and request.url.path != "/health"
    and not _is_public_shell_asset(request)   # contributed by PR #599
):
```

`_deployment_mode_requires_auth()` returns true when either:

- `NEPSE_DEPLOYMENT_MODE` is not an explicit development value
  (`""`, `development`, `dev`, `local`, `test`); or
- the process declares a production environment through `NEPSE_PRODUCTION`
  (`1/true/yes/on`) or `NEPSE_ENVIRONMENT` / `NEPSE_ENV` / `APP_ENV` /
  `ENVIRONMENT` set to `production`, `prod` or `live`.

Consequences, each covered by regression tests:

| Configuration | `/health` | every other route |
| --- | --- | --- |
| mode unset, no production signal | 200 | development contract (no perimeter) |
| mode unset or empty, production signal | 200 | authenticated, else 401 |
| mode `development`, production signal | 200 | authenticated, else 401 |
| mode `private`, `production`, `staging`, typo | 200 | authenticated, else 401 |

An unset or empty mode therefore cannot bypass authentication in a production
process, and an unknown mode value fails closed rather than disabling the
perimeter.

## 2. Coordination with Agent 9 / PR #599 (head `aa5e079e`)

PR #599 adds `_is_public_shell_asset()` and exempts static PWA shell assets
under `/terminal/` from the perimeter while it keeps the previous condition
`NEPSE_DEPLOYMENT_MODE == "private"`. The two changes occupy the same line, so
the intended merged form is the single predicate shown in section 1.

- The public shell exemption is owned by PR #599 and is not duplicated here.
  `_is_public_shell_asset` only ever returns true for `GET`/`HEAD` requests that
  resolve inside `NEPSE_PUBLIC_FRONTEND`; `/v1/*`, non-GET methods and path
  traversal remain gated, which was re-verified in the merged tree.
- Merge order is either direction; only one line needs resolving. Resolve it to
  the predicate above, keeping both helper functions.

### Compatibility verification at `aa5e079e`

An isolated worktree was created at `aa5e079e892bf38ae0b05c7a2841c3ac804490e7`
(PR #599 head), the Agent 12 series was applied with a three-way merge
(`git apply -3`), and the two adjacent-insertion conflicts were composed as in
section 1. Results in that tree:

- `python -m unittest discover -s tests`: **3202 tests, OK (3 skipped)**.
- Agent 12 suites (deployment gate, scan selection, private permissions, upload
  limit, connection lifecycle, ingest contract, no-BUY guard): **30 tests, OK**.
- Behavioural probe: production environment with unset mode → `401` for
  `/v1/ingest/csv` and `/v1/symbols`, `200` for `/health`; PR #599's public
  shell asset path is exempted; `/terminal/../app/main.py` remains `401`.

On `main` (base `d4e7f46`) the same suites run against the standalone changes:
**1953 tests, OK**, and the browser suite passes 5/5.

## 3. Phase 2 defect register

| # | Defect | Evidence | Fix |
| --- | --- | --- | --- |
| 1 | `POST /v1/scan` with `symbols: []` expanded to a full-universe scan | 281 results returned for an explicit empty selection | Empty list returns no results; `null`/omitted keeps whole-universe behavior |
| 2 | Portfolio store chmod'ed its parent directory unconditionally | `PermissionError` for a database under a root-owned directory | Directory tightening is best effort and only when the service owns it; file stays 0600 |
| 3 | `POST /v1/ingest/csv` buffered the whole upload before the 15 MiB check | unbounded memory per request | streamed 64 KiB reads, rejected as soon as the limit is crossed |
| 4 | Watchlist database had no private-file contract | default-umask file, no sidecar hardening | shared helper: `O_NOFOLLOW`, 0600 file, 0700 directory when owned, `-journal`/`-wal`/`-shm` hardened |
| 5 | Unset mode bypassed auth even in a declared production process | unauthenticated ingest with `NEPSE_ENVIRONMENT=production` | production signals force the perimeter |

Every fix has a regression test that fails on the pre-fix tree; the pre-fix
runs are recorded in the commit history (`failures=5, errors=3` for phase 2).

## 4. Verification limitations

- No GitHub credentials exist in the execution environment, so the series is
  exported as ordered patches instead of being pushed; no PR is opened and no
  review is self-approved.
- The browser suite requires Chromium plus system libraries (libglib, libnss,
  libX11 family, fonts). Where those are absent the run was made possible by
  extracting the Ubuntu packages into a local prefix and pointing
  `LD_LIBRARY_PATH`/`FONTCONFIG_FILE` at it; this workaround is environment-only
  and not part of the repository.
- The UI suite intercepts `/v1/*`, so it verifies rendering and state handling,
  not backend behaviour end to end. Backend behaviour is covered by unittest.
