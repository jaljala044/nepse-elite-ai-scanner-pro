# P0 — Research Generation Readback and Legacy Containment (2026-12-06)

Scope: PR #595, application research warehouse only. **No production admission.**

## Proof boundary

Every newly imported generation writes a `gen_import_verification` row in
the **same DuckDB transaction** as the generation import, typed OHLCV rows,
research-only certification audit and lifecycle registration.

The receipt binds the generation, release, bundle, verified **source dataset
SHA-256**, typed-row **SHA-256**, record count and verification timestamp.
The typed digest is derived from the actual DuckDB-decoded rows in deterministic
security/date order with chunked reads; it is distinct from the source digest.

The API compatibility field `readback_payload_sha256` names the hash-verified
source dataset recorded in per-row provenance; it **does not** mean storage
recomputed a canonical digest of the source payload. Storage also returns
`readback_typed_sha256`, which does authenticate the typed rows.

## Legacy, failed replay and tampered rows

- A generation imported by an older writer without a durable
  `gen_import_verification` receipt is **BLOCKED** from research activation,
  even if historical OHLCV rows and a lifecycle row exist.
- An existing-generation retry with no proof is rejected with
  `legacy_generation_requires_reconciliation`. A changed payload or
  mismatched current readback is likewise rejected. No automatic rewrite,
  deletion, backfill or inference from the old payload is allowed.
- Activation, reactivation and research reads re-evaluate the proof against
  the current typed database rows. A changed row, provenance, row count or
  generation identity is blocked; previously cached research rows are evicted.
- The separate `/v1/research/historical/{symbol}` typed-generation path
  also requires `generation_state.status=activated`, matching release
  binding, a durable `gen_activation_cutoff` receipt, and the same current
  typed-row verification. Its effective calendar bound cannot exceed
  the stored UTC activation cutoff. On missing/tampered proof, it returns
  `UNAVAILABLE` and no bars. The Agent-6 pinned cohort (requested without
  a `generation_id`) follows its *separate* SHA-pinned source contract and
  is not described as typed-generation proof-checked.
- A rollback requested before the first activation does not change an
  imported generation to `rolled_back` without a cutoff receipt.
- When loading a persisted `TIMESTAMPTZ` after cache eviction/restart,
  the UTC date is derived only after converting to `timezone.utc`,
  regardless of the host's DuckDB `TimeZone` setting.
- Rollback preserves legacy and verified audit data; it is not a repair or an
  admission decision.
- The database may have research states from a prior software version.
  They are not self-certified by being present, once active or reactivated.

## Operator reconciliation (manual, independently reviewed)

1. Keep production and recommendations disabled; freeze the current database,
   preserve the original bundle and make an integrity-checked offline backup.
2. Inspect `generation_state`, `generation_imports` and
   `gen_import_verification` for the affected `generation_id`; a missing
   proof row is a **HOLD**, not a request to synthesize the proof.
3. Verify original producer bytes, approval signature, bundle provenance,
   point-in-time cutoff, canonical history consumer response, and source
   evidence independently. Record hashes and reviewer identity.
4. When approved, import the verified source under a **new generation ID**
   using the full current consumer-to-storage gate. Do not mutate the old
   generation to force its digest to match.
5. Run the real readback receipt and isolated research activation tests.
   Preserve the old generation for audit. Agent 11 must independently accept
   the new candidate before any release decision.

### Read-only SQL inventory

Run this **read-only preflight** on the frozen legacy database. Do not open it
through an application routine that automatically creates missing tables:

```sql
SELECT table_name FROM information_schema.tables
WHERE table_name IN ('generation_state', 'gen_import_verification',
                     'gen_activation_cutoff')
ORDER BY table_name;
```

If `gen_import_verification` does **not** exist, do not execute the join
below; use this non-mutating fallback to list every legacy lifecycle record:

```sql
SELECT generation_id, release_id, status, record_count,
       'HOLD_LEGACY_NO_PROOF' AS operator_gate
FROM generation_state ORDER BY created_at DESC;
```

If `generation_state` is also absent, record `HOLD_NO_LIFECYCLE_STATE`
without inventing rows. If the receipt table does exist, run:

```sql
SELECT s.generation_id, s.release_id, s.status, s.record_count,
       CASE WHEN v.generation_id IS NULL
            THEN 'HOLD_LEGACY_NO_PROOF'
            WHEN v.release_id != s.release_id
              OR v.records_count != s.record_count
            THEN 'HOLD_IDENTITY_OR_COUNT'
            ELSE 'PROOF_PRESENT_REVALIDATE_TYPED_ROWS'
       END AS operator_gate
FROM generation_state AS s
LEFT JOIN gen_import_verification AS v
  ON s.generation_id = v.generation_id
ORDER BY s.created_at DESC;
```

A proof-present row is **not** a substitute for runtime typed digest
revalidation or independent release acceptance. For formerly activated
generations, missing `gen_activation_cutoff` or missing per-generation
cutoff receipt is an additional `HOLD_LEGACY_CUTOFF_UNVERIFIED`. Never
assume a null or absent cutoff meant unrestricted history. New activations
write the cutoff receipt in the same transaction as lifecycle activation.

## Scope constraints

No automatic merge, data repair or production activation. Keep
`admitted_records=0`, AI/BUY disabled, research-only semantics, no fabricated
records, original evidence immutable, $0 additional cost.
