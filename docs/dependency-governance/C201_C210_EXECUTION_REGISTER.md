# C201–C210 execution register (HOLD)

Baseline implementation branch: `chatgpt2/dependency-release-governance` at `58c4a484058d37dc43a6cfad3a77b046920341ec`. Existing 24/24 hosted workflows and 22/22 governance tests are preserved; they are not being repeated.

| ID | Existing implementation and residual qualification |
|---|---|
| C201 | 48-component application inventory exists. Master Data source tree is pinned at `2cddfcfb3a43c6bc0baaf76f6485fe0bc99d6622`: 226 Python files from 7,133 tree entries; no common dependency/container manifest candidates. New deterministic SHA-256 + AST import inventory and hosted artifact are added; exact-head execution pending. No stdlib-only claim. |
| C202 | `nepse-shared-validation` is pinned in `backend/requirements-lock.txt` to `nepse-smc-data@edbdfcff33afe0b6711639a0a56cbce0d32ea9fb`. Source pyproject identifies version 0.1.0 and `Proprietary project component`; no LICENSE file at that commit. New verifier and exact-source checkout are added; hosted qualification pending. |
| C203 | Native ARM64 runner/image execution passed in workflow run `49786238341`, job `153381940868`, on 2026-12-16 against parent commit `103e007a8334af9ab17dad2115e348960ff80b9f`. This qualifies those pinned Python/Node images on that parent only; the current PR head still requires its own exact-head result. The full application stack remains unqualified and no release approval is implied. |
| C204 | Prior 39-component/39-edge scoped BOM passed official CycloneDX 1.5 schema validation (run 47749966412, artifact 16030071033). This revision adds the pinned VCS component and root edge; the new 40-component output requires exact-head schema qualification. Debian OS dependency edges remain incomplete; BOM composition remains incomplete. |
| C205 | Notices now reconcile the 39 exact Python/npm metadata entries and five pinned Actions license files. DuckDB remains UNKNOWN; VCS component is proprietary metadata with no LICENSE file; Debian image layers, project-level license and PNG icon attribution remain unresolved. No blanket redistribution grant. |
| C206 | Existing market-data usage policy preserved; no new rights asserted. |
| C207 | Existing zero-expenditure controls preserved; no paid service authorized. |
| C208 | Python/npm metadata captured by job `145817070515` from PR #589 merge checkout `ee177c08f633a9514d311eeb46ad6be3d895424b` (`refs/pull/589/merge`); PR head `e5918e18273fc6279444c9521d6b35f3bc117753` is recorded separately. Capture provenance and scoped SBOM bind both identifiers; this is not a current-head installation claim. |
| C209 | Existing supply-chain maintenance policy preserved. |
| C210 | Production HOLD, AI/BUY disabled, admitted_records=0; no merge or deployment authorization. |

Independent scoped review and Agent 7/9 acceptance remain pending. No claim of complete governance closure.
