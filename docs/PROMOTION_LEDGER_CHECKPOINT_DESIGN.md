# Promotion ledger checkpoint and rotation design

**Status: compatibility projection, signed artifact verification, immutable publication, and atomic provider pinning implemented. Crash-boundary and multi-generation tests added; exact-head execution and independent security acceptance remain pending.**

## Problem

The promotion writer and reviewed-capture reader currently enforce a 64 MiB
flat JSONL limit. A valid append can fail at that boundary, while simply
removing the limit would allow the reader to refuse a ledger it cannot safely
load. Truncating the ledger or compacting it without preserving audit history
is prohibited.

There is also a downgrade requirement: the merge-base reader understands
promote and revoke but not reject. A checkpoint must preserve the exact
active-record set when read by that older implementation.

## Implemented compatibility primitive

The new backend/app/promotion_ledger_checkpoint.py module builds a deterministic,
bounded checkpoint projection from one verified source ledger:

1. Verifies the complete source JSONL hash chain and expected head.
2. Refuses invalid chains, malformed legacy decision IDs, empty ledgers, and
   source files above 64 MiB.
3. Retains the latest decision for each record.
4. Writes one checkpoint event per record, plus a recordless checkpoint marker.
5. Maps an active latest promotion to promote/accepted=true and every
   non-active latest state to revoke/accepted=false. The original action,
   accepted flag and source event digest remain in checkpoint metadata.
6. Re-hashes the projection as a valid ordinary JSONL chain.
7. Verifies a checkpoint by deterministic reconstruction from the exact archived
   source bytes and their pinned head/digest.

This makes the checkpoint consumable by the old promote/revoke projection without
asking the old reader to understand a new event type. The regression suite models
the merge-base reader directly and checks active-set equality.

## Signed manifest primitive — implemented, not yet operationally enforced

`backend/app/promotion_ledger_checkpoint.py` now provides
`build_signed_rotation_manifest` and `verify_signed_rotation_manifest`.
The canonical schema binds the archive basename, exact byte count and SHA-256,
source ledger head, checkpoint basename, exact byte count and SHA-256,
checkpoint head, generation number, previous manifest digest, signer ID and
HMAC-SHA256 signature. Verification requires a trusted manifest digest, an
explicit signer-key map, the expected generation and the expected previous
manifest digest. Names are restricted to safe basenames; the filesystem layer
must still enforce directory confinement and no-follow file access.

Synthetic unit tests cover manifest digest binding, HMAC trust, tampering,
safe-name rejection and generation-link rejection. These tests do not prove
filesystem publication, archive immutability, configuration pinning, or crash
recovery. The manifest signing key is a deployment secret and must not be
checked into the repository or supplied by an HTTP request.

## Provider startup verification and rotation publication

The reviewed-risk provider accepts either the unchanged legacy configuration
schema or the complete rotation-pin extension. Rotation mode requires
`rotation_root`, `rotation_manifest_path`, `rotation_manifest_sha256`,
`rotation_generation`, `rotation_previous_manifest_sha256`, and
`rotation_signer_keys_b64`. Partial rotation configuration is rejected.
Startup validates the private canonical root, direct-child artifact paths,
no-follow regular-file reads, HMAC trust, manifest digest, generation link,
archive/checkpoint sizes and digests, deterministic checkpoint reconstruction,
and the configured ledger head/digest pins.

`backend/app/promotion_ledger_rotation.py` now implements immutable
create-only publication for archive, checkpoint, and manifest files. It writes
with exclusive creation, sets artifacts read-only, fsyncs each file, and fsyncs
the artifact directory before changing configuration. The provider config is
written to a private temporary file, fsynced, atomically replaced, and followed
by a parent-directory fsync. A stale-config comparison prevents overwriting a
concurrent operator edit. No existing archive is overwritten or deleted.

A stable sidecar lock coordinates current appenders with rotation, and rotation
also locks the current ledger inode for compatibility with older appenders.
Nevertheless, the caller must explicitly attest that all writer/provider
processes are quiesced and restarted/reloaded after rotation. The API refuses to
run without the writer-quiescence attestation. This is an operational
precondition, not proof that an external process manager actually stopped every
writer. Do not rotate a live production ledger until that maintenance procedure
is independently enforced.

The rotation controller supports subsequent generations: each new generation
archives the currently pinned checkpoint, links to the previous manifest digest,
and reprojects the active set. The provider pins the current generation and
validates its archive/checkpoint pair; the previous manifest digest remains an
operator-supplied chain anchor rather than an automatic full-history traversal.

Synthetic tests now cover artifact tampering, provider startup, create-only
publication, two-generation active-set compatibility, a pre-pin crash, and a
post-replacement crash. The exact-head backend test run for these new tests is
still pending; do not treat implementation or test addition as test acceptance.

## Remaining operational protocol

- **Writer continuation after handoff is not implemented.** A normal append changes the pinned checkpoint bytes and invalidates exact reconstruction from the signed archive. Do not resume writers on a rotated checkpoint; a separately authenticated continuation journal or equivalent generation-advancement protocol must be designed, implemented, and tested before rotation can be operationally enabled.
- Independently verify the process-manager maintenance procedure and writer
  quiescence before any production rotation.
- Complete exact-head test execution and add remaining failure-injection
  coverage for every publication/configuration boundary.
- Test multi-generation transitions for promote, reject, revoke, recordless
  refused decisions, and re-promotion against both legacy and new readers.
- Run integrated evidence audit, Docker persistence, staging, and security
  acceptance at the exact final commit.
- Obtain independent security acceptance before production use.

## Compatibility and rollback

The checkpoint remains ordinary JSONL with the existing event hash algorithm.
Its active-record projection uses only promote and revoke, so the merge-base
reader can reconstruct the same active set. The old application can read the
checkpoint when its deployment digest/head pins are updated to the checkpoint.
It will not validate the new archive manifest; full historical audit remains the
responsibility of the new version and the separately retained archive.

Rollback must restore a matched application/configuration pair. If the old
deployment configuration still pins the pre-checkpoint full-ledger digest, the
provider must fail closed; do not bypass the pin. If an old writer is still
running during rotation, abort rotation rather than risk a split append.

## Admission gates before operational use

- Add and independently review manifest schema, signature verification, archive
  path confinement, archive digest/size checks, generation linking, and crash
  recovery.
- Integrate checkpoint-aware provider startup while retaining strict legacy
  mode for uncheckpointed ledgers.
- Add failure-injection tests for every write/fsync/rename/config-pin boundary.
- Test old-reader and new-reader active-set equality across multiple generations,
  including promote, reject, revoke, refused recordless decisions, and
  re-promotion.
- Run exact-head backend, contract, integrated audit, Docker persistence, and
  staging workflows.
- Obtain independent security acceptance before production use.

No production deployment, data admission, recommendation activation, merge, or
BUY enablement is authorized by this design.
