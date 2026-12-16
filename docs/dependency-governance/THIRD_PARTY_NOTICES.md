# Third-party software notices and license register

Scope: exact locked Python/npm package metadata from the PR #589 qualification evidence, the pinned GitHub Actions license files listed below, and the CI-only VCS package source metadata. This is not a market-data license grant.

## Resolved Python and npm distributions

Source: `docs/dependency-governance/c208-python-npm-metadata.json`. The metadata records PR #589 head `e5918e18273fc6279444c9521d6b35f3bc117753`; the capture job log records the actual checkout as merge commit `ee177c08f633a9514d311eeb46ad6be3d895424b` from `refs/pull/589/merge`. Both identities and the capture job are preserved in `c208-metadata-capture-provenance.json`; the PR head is not misrepresented as the checked-out tree. The 39-component scoped SBOM was generated and passed official CycloneDX 1.5 schema validation in workflow run `47749966412`, artifact `16030071033`. License values below are the recorded distribution metadata, not an independent legal opinion.

| Component | Version | Recorded license | Scope |
|---|---:|---|---|
| `@playwright/test` | `1.65.1` | `Apache-2.0` | npm-lock |
| `annotated-doc` | `0.0.7` | `MIT` | python-environment |
| `annotated-types` | `0.8.0` | `MIT` | python-environment |
| `anyio` | `4.16.0` | `MIT` | python-environment |
| `certifi` | `2026.11.20` | `MPL-2.0` | python-environment |
| `click` | `8.5.1` | `BSD-3-Clause` | python-environment |
| `duckdb` | `1.5.6` | `UNKNOWN` | python-environment |
| `fancy-canvas` | `2.1.0` | `MIT` | npm-lock |
| `fastapi` | `0.165.0` | `MIT` | python-environment |
| `filelock` | `4.3.2` | `MIT` | python-environment |
| `fsspec` | `2026.9.0` | `BSD-3-Clause` | python-environment |
| `h11` | `0.16.0` | `MIT` | python-environment |
| `hf-xet` | `1.8.0` | `Apache-2.0` | python-environment |
| `httpcore` | `1.0.9` | `BSD-3-Clause` | python-environment |
| `httptools` | `0.9.0` | `MIT` | python-environment |
| `httpx` | `0.29.0` | `BSD-3-Clause` | python-environment |
| `huggingface-hub` | `1.33.0` | `Apache-2.0` | python-environment |
| `idna` | `3.20` | `BSD-3-Clause` | python-environment |
| `lightweight-charts` | `5.0.0` | `Apache-2.0` | npm-lock |
| `opentelemetry-api` | `1.45.3` | `Apache-2.0` | python-environment |
| `packaging` | `26.4` | `Apache-2.0 OR BSD-2-Clause` | python-environment |
| `pip` | `25.0.1` | `MIT` | build-tooling |
| `playwright` | `1.65.1` | `Apache-2.0` | npm-lock |
| `playwright-core` | `1.65.1` | `Apache-2.0` | npm-lock |
| `pydantic` | `2.14.4` | `MIT` | python-environment |
| `pydantic-core` | `2.50.5` | `MIT` | python-environment |
| `pypdf` | `6.21.4` | `BSD-3-Clause` | python-environment |
| `python-dotenv` | `1.2.4` | `BSD-3-Clause` | python-environment |
| `python-multipart` | `0.0.34` | `Apache-2.0` | python-environment |
| `pytz` | `2026.6` | `MIT` | python-environment |
| `pyyaml` | `6.0.4` | `MIT` | python-environment |
| `starlette` | `1.10.0` | `BSD-3-Clause` | python-environment |
| `tqdm` | `4.70.1` | `MPL-2.0 AND MIT` | python-environment |
| `typing-extensions` | `4.16.0` | `PSF-2.0` | python-environment |
| `typing-inspection` | `0.4.5` | `MIT` | python-environment |
| `uvicorn` | `0.55.0` | `BSD-3-Clause` | python-environment |
| `uvloop` | `0.23.0` | `MIT License` | python-environment |
| `watchfiles` | `1.3.0` | `MIT` | python-environment |
| `websockets` | `17.4` | `BSD-3-Clause` | python-environment |

**Unresolved distribution:** `duckdb==1.5.6` reports license `UNKNOWN` in the exact environment metadata. Do not infer a license. Resolve from the exact wheel/source distribution before redistribution.

## Pinned GitHub Actions

The following immutable action commits were inspected at their exact source revisions. Their upstream `LICENSE` files are MIT; the listed values are Git blob SHA-1 identifiers for those license files.

| Action | Commit pin | LICENSE blob | License |
|---|---|---|---|
| `actions/checkout` | `11d5960a326750d5838078e36cf38b85af677262` | `a67dca8b4f65d6bd351f6b1e333ce2cd84d843a5` | MIT |
| `actions/setup-python` | `a26af69be951a213d495a4c3e4e4022e16d87065` | `a426ef259d6c5d705e9c1405075c3b318093c65e` | MIT |
| `actions/setup-node` | `49933ea5288caeca8642d1e84afbd3f7d6820020` | `a426ef259d6c5d705e9c1405075c3b318093c65e` | MIT |
| `actions/upload-artifact` | `ea165f8d65b6e75b540449e92b4886f43607fa02` | `a67dca8b4f65d6bd351f6b1e333ce2cd84d843a5` | MIT |
| `actions/download-artifact` | `d3f86a106a0bac45b974a628896c90dbdf5c8093` | `a67dca8b4f65d6bd351f6b1e333ce2cd84d843a5` | MIT |

## CI-only VCS package

- Package: `nepse-shared-validation==0.1.0`
- Repository: `jaljala044/nepse-smc-data`
- Immutable source commit: `edbdfcff33afe0b6711639a0a56cbce0d32ea9fb`
- Source `pyproject.toml` blob: `c08d35c2037fd6c987adcc7b9e6eeb58016a068b`
- Declared license metadata: **Proprietary project component**.
- No root LICENSE/COPYING file was present at that pinned source commit.
- This is not an open-source license grant. Redistribution is not authorized by this metadata. CI provenance validation is added under C202.

## Runtime and container operating-system layers

- Python 3.12 runtime distribution: PSF-2.0; exact base-image package-layer inventory is not yet attached.
- Node.js 22 runtime: MIT; exact base-image package-layer inventory is not yet attached.
- Pinned base images include `python:3.12-slim` and `node:22-bookworm-slim`; Debian package versions and per-package copyright/license texts have not yet been extracted from the exact image digests.
- Container/OS transitive licenses remain **UNKNOWN** until a package manifest and corresponding `/usr/share/doc/*/copyright` evidence are generated from each exact built image.

## Project assets and project-level license

- No root project LICENSE was found in the inspected application branch; project-wide license remains **UNKNOWN**.
- Frontend PNG icon source attribution and license remain OWNER_REVIEW_REQUIRED.
- No bundled font package was declared in the inspected frontend package manifest.

## Redistribution and data-rights boundary

Retain upstream LICENSE/NOTICE files for every redistributed dependency. Do not redistribute components whose applicable license cannot be established. This document does not authorize redistribution of NEPSE market data or the proprietary shared-validation component.


## Separate package-index release metadata (not installed-distribution metadata)

A separate PyPI release-page cross-check for `duckdb==1.5.6` reports **MIT** for the release and records the source-distribution SHA-256 as:

`166a91dbfacfc0c9f08cc76c0243cb6d3d4296bfab5bad72a3cfb63140a5b7c8`

Reference: [PyPI duckdb 1.5.6 release metadata](https://pypi.org/project/duckdb/1.5.6/).

This is a distinct evidence layer. The captured installed-distribution metadata in `c208-python-npm-metadata.json` still reports `UNKNOWN`; the inventory and SBOM must preserve that original value until the exact installed wheel `METADATA` and license files are independently read back and hash-bound. The PyPI page value is not substituted into the captured environment, and it is not by itself a redistribution/legal approval.
