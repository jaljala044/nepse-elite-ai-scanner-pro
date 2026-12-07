# Zero-cost supply-chain maintenance runbook

This is a manual/PR-driven design, not an activated schedule.

## Monthly or before a release

1. Capture environment facts in a disposable CI job: Python and pip versions; `pip inspect --local`; `pip freeze --all`; Node/npm versions; `npm ls --all --json`; Playwright version and browser revision; Docker image digests and OS package inventory.
2. Compare direct and transitive components with upstream security advisories (PyPI/GitHub Security Advisories/OSV). Record advisory IDs and fixed-version evidence; do not auto-upgrade.
3. Check Python, Node, browser, Docker base and OS support/EOL dates.
4. Regenerate CycloneDX from the exact resolved environment and compare component/version/license/dependency graph diffs.
5. Recheck license metadata from the exact distribution artifacts and container layers; route unknown or changed terms to owner review.
6. Re-run deterministic build and test matrix; record source SHA, lock digests, image digest, SBOM digest and CI run IDs.
7. Review any cost/quota implications before adding scanners, hosted services, extra runners or data sources.

## Controls

- PR-only checks; no cron or recurring automation enabled.
- No automatic dependency upgrades.
- No unreviewed major-version changes.
- No floating image/action references in a release candidate; require OCI digest and full 40-character action commit pin before production qualification.
- No secrets or paid-service activation by a dependency bot.
- A vulnerability alert is a triage signal, not automatic permission to change versions.
