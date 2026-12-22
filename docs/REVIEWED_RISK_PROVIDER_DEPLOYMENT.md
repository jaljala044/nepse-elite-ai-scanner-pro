# Reviewed-risk provider deployment configuration

**Status: implementation contract only. Not a source approval, certification, or production activation.**

## Current deployment state (2026-12-18)

The repository's deployment record currently says that external staging has
**not been deployed**: no owner-provisioned host, persistent volume, domain/TLS
configuration or deployment secrets are recorded. The staging deployment
guide likewise labels the staging URL as not deployed and describes the host
setup as a future owner action. CI staging acceptance validates the deployment
package and its test environment; it does not establish that a live hosted
backend or Reviewed Risk Provider exists.

Accordingly, for this repository's current acceptance gate, the Reviewed Risk
Provider and its deployed manifest must be treated as **NOT PROVISIONED /
NOT VERIFIED**. There is no basis to recover or migrate a live manifest from
the available repository artifacts. Do not create a synthetic manifest or
configuration to satisfy this gate. If an operator later provisions a real
provider, they must supply the exact immutable manifest bytes, trusted digest,
deployment identifier and associated evidence through the documented
independent review and staging acceptance process. This status may be changed
only on verifiable operator deployment evidence, not on CI success alone.


The authenticated `POST /v1/research/horizon-screen` route is fail-closed. It returns `NO_TRADE` when `NEPSE_REVIEWED_RISK_CONFIG` is unset or the deployment configuration cannot be verified. Do not install a placeholder, synthetic, empty, or caller-supplied configuration to make the route appear available.

## Server startup

Set `NEPSE_REVIEWED_RISK_CONFIG` in the process environment to an **absolute path** to an operator-managed JSON file. The file must:

- be a regular file, not a symlink;
- be no larger than 1 MiB;
- have mode `0600` (no group/other permissions);
- contain no duplicate JSON object keys or non-finite numbers;
- be readable by the application process.

The application loads the provider once during process initialization. Missing or invalid configuration leaves `app.state.reviewed_risk_provider = None`; the endpoint remains authenticated and research-only.

## Configuration schema

All paths must be absolute. The file has exactly these keys:

```json
{
  "schema_version": 1,
  "manifest_path": "/secure/evidence/canonical-security-manifest.json",
  "manifest_sha256": "<64 lowercase hex characters>",
  "database_path": "/secure/evidence/evidence.duckdb",
  "capture_root": "/secure/evidence/captures",
  "registry_path": "/secure/evidence/source-trust-registry.json",
  "registry_file_sha256": "<SHA-256 of exact registry file bytes>",
  "registry_sha256": "<canonical registry digest embedded in the registry>",
  "ledger_path": "/secure/evidence/promotion-ledger.jsonl",
  "ledger_head": "<64 lowercase hex characters>",
  "ledger_sha256": "<64 lowercase hex characters>",
  "reviewer_keys_b64": {
    "<reviewer-id>": "<base64-encoded reviewer HMAC key, at least 32 bytes>"
  },
  "attestations_path": "/secure/evidence/review-attestations.json",
  "attestations_sha256": "<64 lowercase hex characters>",
  "session_calendar_path": "/secure/evidence/session-calendar.csv",
  "session_calendar_sha256": "<SHA-256 of exact calendar file bytes>"
}
```

The angle-bracket values above are schema placeholders, not usable values. Never commit real reviewer keys or a production configuration to Git.

## Startup verification

Before the provider is installed, the loader:

1. Reads the configuration without following a final symlink and enforces its file mode and size.
2. Requires the exact schema and version; rejects duplicate keys, non-finite numbers, relative paths and invalid file types.
3. Verifies the canonical-security manifest SHA-256.
4. Verifies the exact source-registry file SHA-256 separately from its embedded canonical registry digest.
5. Verifies the promotion ledger SHA-256, hash chain and exact pinned head.
6. Verifies the attestation catalog SHA-256 and each record/decision/validation shape.
7. Strictly decodes reviewer keys and requires at least 32 bytes per key.
8. Verifies and loads the exact pinned session calendar; only exchange-verified open dates can satisfy price-history freshness.
9. Installs a provider holding a private copy of the verified deployment configuration.

Each request still revalidates the decision-date identity snapshot, evidence rows, exact raw capture bytes, normalized-row digest, reviewer signature, promotion ledger state, symbol/security ID, horizon, cutoff, policy version and evidence freshness. Startup verification is not a substitute for per-request verification.

## Identity-source compatibility note

The identity manifest accepts only the explicitly approved source tiers
`primary`, `owner_provided`, and `credible_alternative`. Unknown tiers,
including generic `secondary`, fail validation. A successful identity lookup
is not a promotion authorization: each lookup result explicitly reports
`promotion_allowed: false`. Data admission still requires the separate
raw-capture, normalized-record, reviewer-attestation, and promotion-ledger
checks described below.

## Required deployment artifacts

A production operator must supply and independently approve:

- a complete effective-dated canonical-security manifest supported by credible, independently assessed sources (official NEPSE/original upstream evidence is not mandatory under the owner decision in Issue #635); preserve ambiguity, point-in-time availability, source lineage, digests, trust and authorization checks;
- a source trust registry with record-type-specific policy and rights evidence;
- the immutable raw captures and normalized records referenced by the attestations;
- an append-only promotion ledger with a pinned hash and head;
- signed per-record reviewer attestations binding the raw-payload and normalized-record digests, security identity, horizon, decision cutoff, policy and named gate slot;
- reviewer HMAC keys delivered through the approved secret-management channel.

**Identity-loader contract implemented by this PR (not yet merged):** The loader now accepts `primary`, `owner_provided`, and `credible_alternative` source tiers for identity resolution; generic `secondary` and unknown tiers are rejected. Every lifecycle row must still include nonempty `source_tier`, `source_record_id`, `evidence_id`, `source_id`, and valid effective dates. The lookup returns `identity_lookup_allowed: true` and `promotion_allowed: false` for each resolved identity. Owner-provided or credible-alternative identity evidence therefore resolves a symbol/security ID only; it does not admit market data or authorize a BUY decision. The optional primary-only validation mode remains available when explicitly requested.

This code path is implemented in this PR and covered by regression tests; it is not yet merged into `main`. It does **not** supply or certify the real 281-equity / 47-mutual-fund manifest, create reviewer attestations, provision a Reviewed Risk Provider, or authorize production activation. Until a complete, exact, pinned, independently assessed manifest and the remaining evidence artifacts are actually provisioned, the endpoint must remain fail-closed / `NO_TRADE`.

The generic bronze evidence store must retain records as `review_required` / `provisional`; these labels alone do not qualify a row. A row may be read for research only after the exact raw capture, normalized record, reviewer signature and pinned promotion-ledger event independently verify. Do not rewrite bronze labels to `verified` / `final`: the readback contract rejects those altered states. A digest pin, caller-supplied trust label, or synthetic test fixture does not independently qualify a source.

## Existing-manifest compatibility and migration preflight

The current manifest loader requires every lifecycle row (including expired and
delisted rows retained for point-in-time identity history) to contain nonempty
`source_tier` and `source_record_id` values. A previously pinned schema-v1
manifest created before those fields were required may therefore fail the new
loader even when its active instruments are unchanged. A matching SHA-256 pin
proves byte identity only; it does not prove compatibility with the current
row contract.
The candidate validator also rejects generic `secondary` and unknown source
tiers; do not infer or synthesize a tier during migration.

**Do not switch a configured Reviewed Risk Provider to this loader until the
exact deployed manifest has passed a preflight using the exact candidate
application revision.** The preflight must:

1. Read the currently deployed manifest read-only and record its exact SHA-256,
   schema version, row count, and deployment identifier. Do not edit the
   deployed file in place.
2. Run the candidate revision's `validate_instrument_manifest` against every
   lifecycle row using the manifest's declared `as_of` date. The check must
   include inactive, expired, suspended and delisted rows, not only the active
   328-instrument subset.
3. If any row lacks `source_tier` or `source_record_id`, produce a separate
   migration candidate. Populate `source_tier` only from verifiable source
   evidence. Populate `source_record_id` only with the exact source-system
   record locator; never invent an ID, copy an evidence label into that field,
   or infer a primary tier from an old configuration.
4. Revalidate the complete candidate for 281 active equities, 47 active mutual
   funds, unique security IDs and symbols, non-overlapping effective dates,
   valid source tiers, and nonempty traceable evidence locators. Preserve all
   historical lifecycle rows and their effective dates.
5. Have an independent reviewer compare the old and candidate manifests,
   confirm every changed row against its cited source record, and sign off on
   the candidate SHA-256. Keep the old manifest and its hash available for
   rollback; publish the candidate as a new immutable version.
6. Test the exact candidate bytes and hash in staging with the exact candidate
   application revision. Only after successful provider startup and the
   authenticated negative/positive acceptance suite may the operator update
   the deployment pin. If preflight or staging fails, retain the existing
   deployment unchanged and keep the route fail-closed.

This procedure is a deployment gate, not an automatic migration and not an
approval of any source. No production manifest, source record, identity, or
review key is synthesized by this repository change. If the existing deployed
manifest is unavailable to the reviewer, compatibility remains unverified and
the provider must not be switched over.

## Operational acceptance

- Provision the artifacts and keys outside Git, using approved storage and access controls.
- Generate all SHA-256 pins from the exact deployed bytes; do not copy hashes from examples.
- Set the config file mode to `0600` and verify the application process can read it.
- Restart the service and confirm the provider loads without exposing paths, keys or attestation contents in logs.
- Exercise the authenticated route with approved, point-in-time test evidence and negative replay/tamper cases.
- Keep the endpoint `NO_TRADE`, production eligibility false, and BUY disabled until independent security/source acceptance and all production gate mappings are approved.

No canonical admission, recommendation activation, merge, deployment or additional expenditure is authorized by this document.
