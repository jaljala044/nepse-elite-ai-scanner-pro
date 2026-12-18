# Reviewed-risk provider deployment configuration

**Status: implementation contract only. Not a source approval, certification, or production activation.**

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

## Required deployment artifacts

A production operator must supply and independently approve:

- a complete effective-dated canonical-security manifest supported by credible, independently assessed sources (official NEPSE/original upstream evidence is not mandatory under the owner decision in Issue #635); preserve ambiguity, point-in-time availability, source lineage, digests, trust and authorization checks;
- a source trust registry with record-type-specific policy and rights evidence;
- the immutable raw captures and normalized records referenced by the attestations;
- an append-only promotion ledger with a pinned hash and head;
- signed per-record reviewer attestations binding the raw-payload and normalized-record digests, security identity, horizon, decision cutoff, policy and named gate slot;
- reviewer HMAC keys delivered through the approved secret-management channel.

**Current identity-loader limitation:** The owner-approved source-discovery policy above permits credible, independently assessed alternatives, but the current canonical identity manifest loader still requires every active manifest row to have independently supported `primary`-tier identity evidence and a source record ID. Until the deferred identity-policy change is implemented and independently reviewed, a secondary-tier manifest may pass file and digest checks but will fail request-time canonical identity validation. Do not relabel secondary evidence as primary to bypass this restriction; keep the affected reviewed evaluation unavailable / `NO_TRADE` until the policy and loader are brought into alignment.

The generic bronze evidence store must retain records as `review_required` / `provisional`; these labels alone do not qualify a row. A row may be read for research only after the exact raw capture, normalized record, reviewer signature and pinned promotion-ledger event independently verify. Do not rewrite bronze labels to `verified` / `final`: the readback contract rejects those altered states. A digest pin, caller-supplied trust label, or synthetic test fixture does not independently qualify a source.

## Operational acceptance

- Provision the artifacts and keys outside Git, using approved storage and access controls.
- Generate all SHA-256 pins from the exact deployed bytes; do not copy hashes from examples.
- Set the config file mode to `0600` and verify the application process can read it.
- Restart the service and confirm the provider loads without exposing paths, keys or attestation contents in logs.
- Exercise the authenticated route with approved, point-in-time test evidence and negative replay/tamper cases.
- Keep the endpoint `NO_TRADE`, production eligibility false, and BUY disabled until independent security/source acceptance and all production gate mappings are approved.

No canonical admission, recommendation activation, merge, deployment or additional expenditure is authorized by this document.
