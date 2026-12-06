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


## Hosted resolved metadata supplement

Source: run 47565770961, commit ac7b11a35a29987ca61251d365b9619cea183282; see resolved-metadata-ci.json for job IDs, logged source digests and metadata file hashes. This is a projected log record, not an independently byte-authenticated copy of the original metadata file. Declared metadata is not a legal determination or a complete redistribution notice.

| Distribution | Version | License metadata |
|---|---|---|
| annotated-doc | 0.0.7 | MIT |
| annotated-types | 0.8.0 | MIT |
| anyio | 4.16.0 | MIT |
| certifi | 2026.11.20 | MPL-2.0 |
| click | 8.5.1 | BSD-3-Clause |
| duckdb | 1.5.6 | UNKNOWN |
| fastapi | 0.165.0 | MIT |
| filelock | 4.3.2 | MIT |
| fsspec | 2026.9.0 | BSD-3-Clause |
| h11 | 0.16.0 | MIT |
| hf-xet | 1.8.0 | Apache-2.0 |
| httpcore | 1.0.9 | BSD-3-Clause |
| httptools | 0.9.0 | MIT |
| httpx | 0.29.0 | BSD-3-Clause |
| huggingface_hub | 1.33.0 | Apache-2.0 |
| idna | 3.20 | BSD-3-Clause |
| opentelemetry-api | 1.45.3 | Apache-2.0 |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause |
| pip | 25.0.1 | MIT |
| pydantic | 2.14.4 | MIT |
| pydantic_core | 2.50.5 | MIT |
| pypdf | 6.21.4 | BSD-3-Clause |
| python-dotenv | 1.2.4 | BSD-3-Clause |
| python-multipart | 0.0.34 | Apache-2.0 |
| pytz | 2026.6 | MIT |
| PyYAML | 6.0.4 | MIT |
| starlette | 1.10.0 | BSD-3-Clause |
| tqdm | 4.70.1 | MPL-2.0 AND MIT |
| typing-inspection | 0.4.5 | MIT |
| typing_extensions | 4.16.0 | PSF-2.0 |
| uvicorn | 0.55.0 | BSD-3-Clause |
| uvloop | 0.23.0 | MIT License |
| watchfiles | 1.3.0 | MIT |
| websockets | 17.4 | BSD-3-Clause |

Five npm lock entries: fancy-canvas 2.1.0 (MIT), lightweight-charts 5.0.0 and three Playwright packages 1.65.1 (Apache-2.0). These are lock declarations, not independently verified installed notices. DuckDB license field unresolved; Debian package licenses and full notice text remain outstanding. All three final images report 87 installed Debian packages and 34 Python distributions including pip. Browser binaries/build layers not inventoried.
