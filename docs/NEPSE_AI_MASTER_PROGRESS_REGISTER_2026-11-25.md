## December 1, 2026 source-integrity checkpoint (Devin assignment P150)

Master-data `71f459d` on `p150/evidence-integrity-hardening` (draft PR jaljala044/Nepse-master-data#5; follows P149 head):

- **Source references:** empty/malformed/untrusted `source_url_or_document_id` rejected; `official` claims require trusted origins (nepalstock.com[.np], *.gov.np incl. sebon.gov.np, NEPSE/SEBON doc issuers); secondary sources exempt.
- **Declared vs authenticated provenance:** new `authority_basis` manifest field; `authenticated_*` requires official authority + trusted origin; index emits `provenance_status` (AUTHENTICATED_ENDPOINT/DOCUMENT, DECLARED_OFFICIAL_UNVERIFIED, SECONDARY_DECLARED, SYNTHETIC) — declared labels never upgraded.
- **Full manifest preservation:** import index `manifest_record` stores the complete per-capture manifest verbatim; P149-compatible keys retained.
- **Dates/identity:** real Gregorian `effective_date` + PIT (not after `retrieved_at`); `security_id` rejects bool/zero/negative/malformed/>9,999,999,999; strict top-level schema (unknown fields rejected); `parsed_path` traversal blocked.
- **Streaming integrity:** whole-file hashing replaced by 1 MiB-chunk SHA-256 + byte-count verification in validate and post-copy verify.
- **Tests:** 24 adversarial regressions (malformed inputs, 64 MiB artifact, fabricated authority, provenance tampering); full discovery 354 tests OK.
- `admitted_records=0` throughout; no raw evidence modified; P147–P149 guarantees preserved.

