# Dependency lifecycle and reproducible build governance

**Scope:** C201–C210. Inspected application source: `agent9/l3-final-application-qualification` @ `3dc44a1f07f29b0bb41e60096097daf748dce9a2`. Master-data source: `agent8/l4-canonical-release-integration` @ `2cddfcfb3a43c6bc0baaf76f6485fe0bc99d6622`. Work is isolated on `chatgpt2/dependency-release-governance`.

## Prior completed work — COMPLETED_PREVIOUSLY / SKIPPED

- Agent 9 release inventory, repository size, duplicate-artifact and credential audit: excluded as directed.
- Agent 10 runtime security work: excluded as directed.
- ChatGPT Agent 1 API regressions: excluded as directed.
- **PR #576 dependency recovery:** already adds exact `opentelemetry-api==1.45.3` after a hosted runtime incompatibility. Reused; not duplicated. PR #576 head `bc7441fa31ec7c487e1ea30581bb592c773537cc`; its five reported workflows all passed (backend contract, integrated evidence audit, backend tests, Docker persistence, staging acceptance). This is an exact declared pin, not a complete resolved dependency lock.

## C201 — Inventory

- Ten direct Python runtime dependencies are declared in `backend/requirements.txt`.
- One direct frontend runtime dependency is declared in `frontend/package.json`: `lightweight-charts=5.0.0`.
- Browser CI installs `@playwright/test@1.65.1` transiently with `npm --no-save`; it is absent from the app package manifest.
- Python dev dependencies are not separated into a dev manifest.
- Master-data repo has no root requirements/pyproject/package/Docker manifest at inspected paths. Do not infer that every script is stdlib-only; full script-level import inventory remains a qualification gap.
- Docker bases: `python:3.12-slim`, `node:22-bookworm-slim`; tags float and no OCI digest is pinned.
- CI uses `ubuntu-latest`, `actions/checkout@v4`, `actions/setup-python@v5`, `actions/setup-node@v4`, `actions/upload-artifact@v4`. Major tags are mutable.
- Runtime versions are declarations only; resolved Python/npm/browser/container inventories were not available.

## C202 — Resolution reproducibility

**Not reproducible from current manifests.** No Python lock/constraints file or npm lockfile is present. Python ranges can resolve differently at different install times. npm direct chart version is exact but its transitive dependency graph is not locked. Playwright is an exact one-off install but no package lock captures its tree or browser binary digest. Docker base tags and GitHub Action tags float. CI uses `npm install`, not `npm ci`.

No active dependency versions were changed. The OpenTelemetry correction from PR #576 was reused. Creating a fabricated lockfile or pinning transitive versions without an actual resolved environment was deliberately avoided. Follow-up: capture `pip inspect`, `pip freeze --all`, `npm ls --all --json`, Playwright version/browser revision and OCI image digests from a successful exact-head build; review and commit lock/constraints only after that evidence exists.

## C203 — Compatibility matrix

See `runtime-compatibility-matrix.csv`. For the owner's Intel macOS 12.7.6:
- Python 3.12 upstream universal2 installer supports Intel and Monterey-era OS baseline; project dependency wheel smoke test on the owner's machine is not captured.
- Node 22's release-line platform matrix supports macOS x64 from 11.0; Node 22 is the declared CI build runtime. Avoid moving to Node 24+ on macOS 12: Node's current migration guidance raises prebuilt macOS minimum to 13.5.
- DuckDB upstream lists macOS 12+ x86_64 support, but the exact resolved DuckDB 1.x wheel is unknown.
- Current Playwright system requirements say macOS 14+; run browser tests in hosted Linux CI, not on Monterey.
- Current Docker Desktop policy is current macOS plus two previous major releases; Monterey is outside the supported window. Docker is not a required local workflow for this owner. No OS/hardware upgrade is prescribed.

## C204 — SBOM

`tools/dependency_governance/generate_sbom.py` emits deterministic CycloneDX JSON from the declared inventory. It includes only declared/direct components and explicit known relationships. Unresolved versions, license metadata, and transitive coverage are represented as unknown/incomplete, never guessed. Container-layer completeness is explicitly false.

## C205 — License and notices

See `THIRD_PARTY_NOTICES.md`. Lightweight Charts is identified as Apache-2.0 by the existing build script that copies upstream LICENSE/NOTICE. Exact licenses for Python and Playwright distributions remain UNKNOWN pending exact resolved artifacts. Root project license is not present in the inspected tree. Fonts/icons and image asset provenance require owner review. Software licenses do not grant market-data rights.

## C206 — Market-data usage

See `market-data-usage-policy.csv`. Public accessibility, factual authority, automated collection permission, storage permission, redistribution and commercial publication are distinct fields. Unresolved terms are UNKNOWN/OWNER_REVIEW_REQUIRED. No additional market data was collected.

## C207 — Cost controls

See `external-service-cost-register.csv` and `zero-expenditure-policy.json`. GitHub Actions usage may consume plan quota; no claim of free CI is made. ShareHub licensing, Chukul subscriptions, hosting, storage and third-party services remain cost-unknown until owner-reviewed. No credentials were read, paid service enabled, or data collected.

## C208 — Read-only verification utility

`tools/dependency_governance/verify_build.py` checks manifests, Python/npm lockfile presence/consistency, declared runtime contract, mutable image/action references, SBOM completeness flags and caller-supplied expected artifact SHA-256 digests. It never writes or modifies repository files. Warnings are distinct from hard digest/manifest errors.

## C209 — Supply-chain maintenance

No scheduled job or auto-upgrade was added. Recommended monthly/manual review:
1. Read upstream advisories for declared direct and resolved transitive packages.
2. Compare runtime EOL dates with project-supported runtimes.
3. Re-resolve in a disposable environment; capture pip/npm/Playwright/browser/image digests.
4. Run SBOM and license diff; review newly added or changed license metadata.
5. Run backend, frontend, browser, Docker and reproducibility gates.
6. Review lockfile diffs and cost impact; require human approval before merging or deploying.

The new CI workflow is pull-request-only and runs local deterministic tests; it does not schedule recurring jobs or upgrade dependencies.

## C210 — Release boundary

Draft PR only; no merge. `admitted_records=0`, production AI disabled, production BUY disabled, production release HOLD, additional expenditure $0. No dependency resolution, lock generation, paid scan, container pull, market-data acquisition or credentials were performed as part of this task.


## Level 2 superseding checkpoint

Baseline PR #589, affb91555772527531a5f61e4f7fcbd6fdc91383, 23/23 hosted workflows successful. Earlier missing-lock and mutable-reference descriptions above are historical, not current.
C208 COMPLETED_PREVIOUSLY — SKIPPED; existing repeat-build CI retained unchanged except metadata capture.
Master-data PR #95 implements tracked AST inventory and verified immutable Actions pins.
C201/C202/C204/C205: new metadata capture records locked npm graph, installed Python distribution metadata and installed Debian package inventory inside disposable images. Full CycloneDX integration and official schema validation remain outstanding.
C203: Linux baseline verified; Intel Monterey exact runtime remains unverified.
C206: provider rights remain BLOCKED_EXTERNAL; existing permissions register unchanged.
C207: synthetic policy checks are not actual runtime enforcement or billing evidence. Remains partial.
C209: offline exact-version advisory/exception evaluator with synthetic regression tests; no live advisory completeness claim, no schedule or upgrades.
C210: current implementation awaiting exact-head hosted test results. Production HOLD, admitted_records=0; no additional paid infrastructure authorized.
