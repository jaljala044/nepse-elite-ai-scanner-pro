# Third-party software notices and license register

Scope: software components found in the inspected application manifests/build scripts. This is not a market-data license grant. Data rights are tracked separately in `market-data-usage-policy.csv`.

## Confirmed from repository build contract

### Lightweight Charts 5.0.0
- Ecosystem: npm; direct frontend dependency.
- Upstream package: `lightweight-charts`.
- License: Apache License 2.0, as identified by the existing frontend build script which copies the package's `LICENSE` and `NOTICE` into the public build.
- The build script also has a fallback NOTICE text if the package has no separate NOTICE file.
- Source: `frontend/package.json`, `frontend/build.mjs`.
- Limitation: no npm lockfile or tarball integrity is committed; this identifies the declared package, not a byte-pinned resolved distribution.

## License metadata requiring exact distribution verification

The Python requirements are broad ranges (except OpenTelemetry API). No pip lock, wheelhouse, pip-inspect snapshot or resolved environment export was found. The following are inventoried but their exact distribution license metadata is **UNKNOWN pending locked package metadata**:
- fastapi
- uvicorn[standard]
- pydantic
- python-multipart
- httpx
- duckdb
- huggingface_hub
- pytz
- pypdf
- opentelemetry-api

Do not treat an expected upstream license from memory as verified for an unresolved package version. Obtain package metadata from the exact resolved wheel/source artifact and preserve its license expression and source URL in the SBOM before release.

## Browser testing and CI actions
- `@playwright/test@1.65.1` is installed transiently in staging CI with `npm install --no-save`; it is not declared in `frontend/package.json`, and no package lock records its transitive tree. License metadata is UNKNOWN until the exact CI install artifact is captured.
- GitHub Actions references include `actions/checkout@v4`, `actions/setup-python@v5`, `actions/setup-node@v4`, and `actions/upload-artifact@v4`. These are mutable major-version tags, not immutable commit pins. The license at the exact resolved action commit has not been verified in this pass.
- `ubuntu-latest` runners and `caddy` installed from a moving apt repository are additional CI software inputs; versions and license notices are not frozen in the repository.

## Containers and operating-system components
- `python:3.12-slim` and `node:22-bookworm-slim` are floating OCI tags with no digest pin. The exact Debian package manifests, image digests and transitive notices are unavailable from source manifests alone.
- A complete container SBOM must be generated from the actual built image (e.g. a free local image scanner) and attached to the exact image digest. This repository-level SBOM does not claim container-layer completeness.

## Fonts and icons
- No font package is declared in `frontend/package.json`. Browser/system font fallback is not a bundled font dependency.
- PNG icons exist in the frontend build; source attribution and license metadata were not verified in this dependency-only pass. Marked OWNER_REVIEW_REQUIRED before redistribution outside the project.

## Project-level license
- A root `LICENSE` file was not found at the inspected application branch. The project-wide license is therefore UNKNOWN. Do not infer a blanket license from individual package licenses.

## Redistribution rule
Retain upstream LICENSE/NOTICE files for every vendored library. Do not redistribute third-party software, image assets, or container layers where the applicable license/notice cannot be established. This document does not authorize redistribution of NEPSE market data.
