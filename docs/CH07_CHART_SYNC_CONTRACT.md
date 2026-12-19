# CH07 chart preference synchronization contract

Owner instruction 2026-12-17: solve CH07 and clear the contract blocker.
Implementation decisions: opt-in explicit pull/push/delete, one current snapshot per
authenticated account, no automatic upload of legacy browser-local data.
Scope: chart display settings and up to 20 named layouts synchronize explicitly
with the account. Drawings remain local. No scanner settings or financial data.

- Existing trusted proxy principal determines the account, never request body.
- GET returns current snapshot and opaque revision (null when absent).
- PUT and DELETE require the exact current revision, including null for initial
  creation. Conflict is HTTP 409; no silent overwrite or retry.
- Each successful replacement uses a new random revision; a deletion/recreation
  cannot reuse the revision of an earlier snapshot.
- Requests and responses are private, no-store. No account names or settings in URLs.
- Strict versioned setting and named-layout fields and finite bounded numbers; reject unknown keys.
- Persist only the latest settings; deletion removes the live row. Existing
  infrastructure backup retention applies; no claim of physical backup erasure.
- Explicit cross-device retrieval only. No automatic merge of local changes.
- Account-switch and stale-response safety must pass frontend acceptance before
  production use. No production activation or scanner changes.
