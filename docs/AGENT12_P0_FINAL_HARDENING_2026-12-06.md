# Agent 12 — P0 final application security hardening

Date: 2026-12-06. Branch `agent12/p0-independent-application-testing`, series
`7633e98` plus `7a56970`, `f57595c`, `074c217` and this document. Production
remains HOLD, AI recommendations and BUY signals remain disabled,
`admitted_records=0`. No paid service, credential, deployment, merge or
self-approval is claimed; every check below ran on this workstation.

## 1. Authentication contract

`_deployment_mode_requires_auth()` is true unless **both** conditions hold:

1. `NEPSE_DEPLOYMENT_MODE` names a development environment
   (`development`, `dev`, `local`, `test`); an unset or empty value is not a
   development declaration; and
2. `NEPSE_ALLOW_UNAUTHENTICATED_DEVELOPMENT` is `1`/`true`/`yes`/`on`.

A staging or production declaration forces authentication whatever the mode and
whatever the opt-in: the `NEPSE_PRODUCTION` flag, or `NEPSE_ENVIRONMENT` /
`NEPSE_ENV` / `APP_ENV` / `ENVIRONMENT` set to `production`, `prod`, `live`,
`staging`, `stage`, `preprod`, `pre-production`, `qa` or `uat`.

| Configuration | `/health` | every other route |
| --- | --- | --- |
| mode unset, any opt-in | 200 | authenticated, else 401 |
| development mode, no opt-in | 200 | authenticated, else 401 |
| development mode + opt-in, no secured environment | 200 | local contract (no perimeter) |
| development mode + opt-in, staging/production signal | 200 | authenticated, else 401 |
| `private`, `production`, `staging`, typo | 200 | authenticated, else 401 |

`/health` stays public. Everything else, including `/v1/ingest/csv`,
`/v1/imports`, `/v1/scan`, `/v1/symbols` and every `/v1/portfolios*` route, is
behind the perimeter when it applies. Regression suite:
`tests/test_auth_gate_opt_in.py` (6 tests) plus the updated
`tests/test_deployment_mode_gate.py`.

## 2. Defect register

Each defect was confirmed by independent probing on `7633e98` before the fix.

| # | Confirmed defect | Fix | Regression test |
| --- | --- | --- | --- |
| 1 | `secure_sidecars` used `os.chmod`, which followed a `-wal`/`-journal`/`-shm` symlink; an unrelated 0644 file became 0600 | sidecars are opened with `O_NOFOLLOW`, must be regular files owned by the service account, and are hardened through the descriptor | `test_symlinked_sidecar_is_rejected_without_following` |
| 2 | a symlinked parent directory was accepted, hardening was skipped and the database was created inside a directory left 0755 | any symbolic link in the database path is rejected before the store is created | `test_symlinked_parent_directory_is_rejected`, `test_symlinked_ancestor_above_the_store_directory_is_rejected` |
| 3 | a service-owned 0755 directory was silently tightened to 0700, breaking group access for other workflows | only directories the service creates are set to 0700; a pre-existing shared directory is refused unless `NEPSE_PRIVATE_DB_ALLOW_SHARED_PARENT=1` accepts its mode unchanged | `test_shared_owned_directory_is_not_silently_tightened`, `test_explicit_opt_in_accepts_a_shared_directory_unchanged` |
| 4 | an oversized CSV was fully spooled by the multipart parser before the endpoint returned 413 | a transport guard rejects a declared `Content-Length` above the cap without reading the body and aborts a chunked body at the cap | `tests/test_csv_upload_transport_limit.py` (4 tests) |
| 5 | an unset `NEPSE_DEPLOYMENT_MODE` skipped the perimeter in any non-production process | unauthenticated development requires an explicit development mode **and** an explicit opt-in | `test_unset_mode_requires_authentication_by_default`, `test_development_modes_require_the_explicit_opt_in` |
| 6 | `ENVIRONMENT=staging` was not a secured environment, so development + staging served anonymous responses | the staging/pre-production/QA family always forces authentication | `test_opt_in_cannot_enable_anonymous_staging`, `test_authenticated_operator_still_reaches_staging` |
| 7 | an unowned shared parent (`/tmp`) was accepted with no acknowledgement | the same explicit opt-in governs foreign shared parents; the file is 0600 either way | `test_unowned_shared_parent_requires_explicit_opt_in` |

## 3. Private store path contract

`prepare_private_sqlite()` applies, in order:

1. reject any symbolic link among the path's ancestors;
2. create missing directory levels with 0700 (the umask is corrected
   explicitly, because `mkdir` mode is filtered);
3. validate the parent: it must be a real directory; an existing directory with
   any group/world bit is refused unless `NEPSE_PRIVATE_DB_ALLOW_SHARED_PARENT`
   explicitly accepts it, and its mode is never rewritten;
4. open the database with `O_NOFOLLOW`, require a regular file owned by the
   service account and force 0600 through the descriptor;
5. harden any existing SQLite sidecar with the same ownership and no-follow
   rules, before and after the connection.

`PrivatePathError` (a `ValueError`) names the offending path and, for shared
directories, the opt-in variable. A symlinked database file still fails with
`ELOOP`, preserving the existing contract.

## 4. Upload cap

Two independent layers:

* **Transport guard** (`CsvUploadGuardMiddleware`): for `/v1/ingest/csv`, a
  declared `Content-Length` above 15 MiB + 64 KiB multipart envelope returns
  413 without reading the body; a chunked body is counted as it arrives and
  parsing aborts at the cap.
* **Endpoint reader** (`_read_csv_upload`): unchanged 64 KiB streaming check as
  defense in depth.

The guard is registered before the authentication gate, so the gate stays
outermost: an unauthenticated caller is rejected on headers alone, and an
authenticated oversized body is refused before it is spooled.

## 5. Agent 9 / PR #599 compatibility

Source: `refs/remotes/origin/agent9-l3` head
`aa5e079e892bf38ae0b05c7a2841c3ac804490e7` — *perf(storage): fingerprint-gated
typed verification + symbol-scoped reads*. This is the only Agent 9 head
available in this clone; no later Agent 9 runtime correction is present, so the
compatibility statement below is scoped to that commit.

Composition performed in an isolated worktree:

1. the four existing patches applied with `git am -3`; two adjacent-insertion
   conflicts resolved by keeping PR #599's `_is_public_shell_asset()` next to
   the Agent 12 helpers;
2. the three new patches applied; one constant-block conflict resolved to the
   new opt-in constants;
3. the gated line composed once:

```python
if _deployment_mode_requires_auth() and request.url.path != "/health" \
        and not _is_public_shell_asset(request):
```

Results on the composed tree:

* full suite: **3219 tests, OK (3 skipped)**;
* targeted gate/private-store/upload suites: **67 tests, OK**;
* behavioural probe, 8/8 as expected:

| Probe | Result |
| --- | --- |
| production `/health` | 200 |
| production `/v1/symbols` | 401 |
| production public PWA shell (PR #599) | 200 |
| production `/terminal/../app/main.py` | 401 |
| opted-in development `/v1/symbols` | 200 |
| opted-in development public shell | 200 |
| staging ignores the development opt-in | 401 |
| unset mode requires authentication | 401 |

Agent 9's change surface is `database.py`, `storage.py`, the historical reader
and new portfolio analytics modules. It does not touch the private-store path
contract, the CSV ingest path or the gate predicate, so there is no behavioural
overlap. Their new `/v1/*` routes inherit the perimeter because the gate is not
path-specific. Merge order is either direction; only the gate predicate line
needs resolving, to the composed form above.

## 6. Verification

| Check | Command | Result |
| --- | --- | --- |
| backend full | `PYTHONPATH=.:tests python -m unittest discover -s tests -t .` | 1970 tests, OK |
| P0 suites | `python -m unittest tests.test_auth_gate_opt_in tests.test_private_path_hardening tests.test_private_database_permissions tests.test_csv_upload_transport_limit tests.test_csv_upload_limit tests.test_deployment_mode_gate` | 33 tests, OK |
| frontend | `npm run check` | syntax + 11 formatter cases + 14 allocation assertions, OK |
| browser | `node ui-regression.mjs` | 5/5 cases passed |
| Agent 9 composition | full suite in the composed worktree | 3219 tests, OK (3 skipped) |
| Agent 9 gate probe | `agent9_compat_probe.py` | 8/8, no failures |

`PYTHONPATH=.:tests` is required because three legacy test modules import
sibling modules by bare name.

The browser suite ran against Chromium's headless-shell build with a local
library prefix; the default full Chromium build needs `libcairo`, `libpango`
and `libcups`, which are not installed here. That workaround is
environment-only and not part of the repository.

## 7. Limitations

* No GitHub credentials exist in this environment: nothing was pushed, no PR
  was opened, no merge was performed and no review is self-approved. The series
  is delivered as ordered patches.
* Tests run as a non-root account; the ownership-rejection branches for a
  database file or sidecar owned by another account are implemented but not
  exercised.
* The browser suite intercepts `/v1/*`, so it verifies rendering and state
  handling, not live backend behaviour end to end.
* The clone is depth-limited; compatibility is verified against `aa5e079` only.

## 8. Commit map

| Commit | Scope |
| --- | --- |
| `7633e98` | preserved: phase 2 authentication gate and PR #599 composition record |
| `7a56970` | symlink and shared-directory refusal for private stores |
| `f57595c` | upload cap before multipart spooling |
| `074c217` | explicit opt-in for anonymous development; staging/production enforcement |
| this document | contract, defect register, compatibility and verification record |
