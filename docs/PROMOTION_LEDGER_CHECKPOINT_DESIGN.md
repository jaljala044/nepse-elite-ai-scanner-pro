# Promotion ledger checkpoint and rotation design

**Status: compatibility projection, signed artifact verification, and provider startup checks implemented. Rotation publication and atomic pin updates remain unimplemented.**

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

## Provider startup verification — implemented; exact-head CI and independent review required

The reviewed-risk provider accepts either the unchanged legacy configuration schema or the complete rotation-pin extension. Rotation mode requires `rotation_root`, `rotation_manifest_path`, `rotation_manifest_sha256`, `rotation_generation`, `rotation_previous_manifest_sha256`, and `rotation_signer_keys_b64`. Partial rotation configuration is rejected. The root must be canonical and private; manifest, archive, and checkpoint must be private regular files directly beneath it, with no symlink traversal. The configured `ledger_path` must be the exact checkpoint path named by the signed manifest.

At startup, the provider verifies the manifest digest and HMAC, expected generation and operator-pinned previous-manifest digest, archive/checkpoint byte counts and digests, and deterministic checkpoint reconstruction from the archive. It also requires the configured ledger digest/head to match the signed checkpoint pins before loading the ledger snapshot. Legacy mode remains strict and unchanged. The previous-manifest digest is an operator-supplied chain anchor; this loader does not independently walk and revalidate every historical manifest generation.

The artifact-pair verifier has synthetic tests, but the new provider startup path has not yet had an exact-head test run.

## Required operational rotation protocol — not yet implemented

The projection function deliberately does not write, rename, replace, archive, or
delete files. Before operational use, a separate rotation controller must:

- Quiesce every writer and provider process; old binaries do not share a stable
  cross-version lock protocol, so an online rename is unsafe.
- Read the current ledger through a no-follow regular-file descriptor and verify
  the exact configured digest and head.
- Create a unique, immutable archive object using exclusive creation; write the
  exact original bytes, fsync the file, and fsync the archive directory.
- Re-read and verify the archived bytes and compare their digest with the source.
- Build the checkpoint from the verified archived bytes.
- Write the checkpoint to a unique temporary file in the same filesystem,
  fsync it, and atomically publish it only after the archive is durable.
- Create a signed, versioned archive manifest binding archive object name,
  byte count, SHA-256, original head, checkpoint digest/head, previous manifest
  digest, and checkpoint generation. Pin the manifest digest in trusted
  deployment configuration. The signing key must be deployment-owned and never
  stored in Git or accepted from an HTTP request.
- Atomically update the deployment's existing ledger digest/head pins to the
  checkpoint bytes. If any step fails, keep the old ledger and old pins active.
- Restart/reload the provider and verify the exact checkpoint digest/head before
  enabling reads or writes.
- Keep the original archive immutable and independently restorable. Never use
  truncation, in-place rewrite, or delete-after-rotation.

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
