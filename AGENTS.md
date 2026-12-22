# Repository agent instructions

Before making any repository change, read and follow
[Evidence acceptance and source-discovery policy](docs/EVIDENCE_ACCEPTANCE_POLICY.md).

For all new market-data collection and source qualification, also read
[Third-party provider qualification and owner source directive](docs/THIRD_PARTY_PROVIDER_QUALIFICATION_2026-12-21.md).
That owner directive supersedes older instructions to query official NEPSE endpoints as a reference source: do not make direct official NEPSE requests or run direct official collectors unless the project owner explicitly reverses the directive.

Mandatory rule: **NO EVIDENCE — NO CHANGE.** Evidence discovery is open-ended; the
listed providers are examples, not an allowlist. Accept owner-designated supplied data for validation without repeated upstream-file requests; official NEPSE identity documents are optional and credible alternatives are allowed. Record owner designation separately from independent verification. Assess source provenance, timing,
lineage, completeness, claim-specific authority, validation and rights. Preserve
conflicts and uncertainty. Do not fabricate data, tests, approvals or status. If
evidence is insufficient, stop the affected change and report the blocker.

Do not promote unverified data into canonical records, scanner scores, rankings,
signals, backtests or production use. Apply stricter domain-specific evidence
thresholds where defined. Passing tests does not replace independent review.
