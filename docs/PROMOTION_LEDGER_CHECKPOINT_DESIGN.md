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
by a parent-directory fsync. A stale-config comparison detects an operator edit that completes before the
final comparison; it cannot close the compare-to-rename race against an editor
that ignores the lock. Operator config edits must either stop all continuation writers for the full edit, or acquire the stable sidecar lock corresponding to the currently configured `ledger_path`. For the lock-based procedure: read the config only to identify the candidate ledger path; acquire that path's `<ledger_path>.rotation.lock`; re-read the config while holding the lock; verify that its current `ledger_path` still identifies the ledger whose sidecar lock is held. If it differs, release the lock and restart using the newly configured path. Keep the verified lock held through the complete config edit and durable save. Never write back bytes read before acquiring and validating the lock. No existing archive is overwritten or deleted.

The stable config-sidecar lock coordinates current appenders with rotation,
and rotation also locks the current ledger inode for compatibility with older
appenders. The first successful handoff pins the original legacy-ledger path
and exact SHA-256 in `rotation_initial_ledger_path` and
`rotation_initial_ledger_sha256`. A retry through that original path is
accepted only while its bytes still match the pinned digest; it is a retry
alias, never a write target. For the initial handoff from a legacy ledger, the caller must explicitly attest
that all writer/provider processes are quiesced and restarted/reloaded. The API
refuses a maintenance rotation without that attestation. This remains an
operational precondition, not proof that an external process manager stopped
every process. After handoff, supported writers can continue through
`append_promotion_event` by supplying the deployment-owned rotation config,
private rotation root, signer ID, and signing key. That path takes the stable
sidecar lock, appends in memory, publishes a new immutable archive/checkpoint/
manifest generation, and atomically advances the provider pin. It never writes
into the prior checkpoint inode. Older writers that omit this context continue
to fail closed on checkpoint files.

The rotation controller supports subsequent generations: each new generation
archives the currently pinned checkpoint, links to the previous manifest digest,
and reprojects the active set. Manifest discovery is content-digest based and
does not filter by filename suffix; a valid direct-child manifest may use names
such as `manifest.saved.rotation.lock`. Only the actual config-sidecar lock is
coordination metadata, and the config is required to remain outside the root. The provider pins the current generation and
validates its archive/checkpoint pair. Idempotent decision lookup verifies the
entire signed predecessor chain, including archives and checkpoints, using the
configured signer-key history. New rotations continue to emit format-1 checkpoints with the original
source-byte SHA-256 marker so the previously deployed provider can verify the
signed archive and continue writing. Format 2 remains accepted by this version
but is not emitted until a separately versioned rollback-compatibility contract
is deployed across all supported writers and readers.

Rotation artifacts are written and synced in the private `.rotation-tmp` staging
directory, then hard-linked into their deterministic final names. The history
scanner and retained-history budget ignore this staging directory, so a hard
process interruption cannot consume the signed-history file-count budget or
occupy a final artifact name. Read-only legacy flat files may remain in the
rotation root; they are not treated as manifests unless their parsed schema
matches, while every manifest and every referenced archive/checkpoint still
requires private permissions. The continuation wrapper obtains the rotation
root from the pinned provider config, so callers retrying with an older
checkpoint-generation path do not need to duplicate that deployment path.
Callers should reload the current configured ledger path after handoff; the
original pre-rotation source path is not a durable write target.

Synthetic tests cover artifact tampering, provider startup, create-only
publication, multi-generation active-set compatibility, signed continuation
appends, idempotent retries from stale checkpoint paths and superseded decisions
in prior generations, capacity-triggered two-generation revocation, pre-pin
continuation crashes, and post-replacement crashes. The history verifier is
bounded to 1,024 generations and 512 MiB of cumulative manifest/archive/
checkpoint reads per retry; the publisher rejects a continuation that would
exceed either the generation or retained-byte budget before publishing or
pinning any new generation. These are hard admission ceilings, not automatic
rollover targets: the implementation deliberately does not prune or rewrite
signed history. At either ceiling, continuation fails closed with the prior
config pin and all existing artifacts preserved. Raising capacity or moving
history requires a separately provisioned, independently reviewed archival
trust anchor; operators must not delete artifacts or reset the counter to
bypass the limit.

Exact-head validation for PR #735 commit
`2f47e5f6aa23fd46ceccf53437ab5d8ad30c12be` completed on 2026-12-19:
all nine required workflow groups passed, including backend tests, backend
contract tests, OHLCV exception-ledger validation, repeated-adjacent candidate
audit, archive-row audit, integrated evidence audit, Docker persistence,
dependency governance, and staging deployment acceptance. The backend suite
reported 2,583 passing tests. This records CI evidence only; it does not replace
independent security acceptance or operational rollout gates.

## Remaining operational protocol

- The signed continuation-generation path is implemented. Every configured
  post-handoff append publishes a new immutable generation and atomically
  advances the provider pin. If the source plus the next event would exceed the
  reader limit, the controller first publishes a compact generation and then
  commits the event in a second linked generation; this preserves a revocation
  that would otherwise be blocked by the size ceiling.
- Production integration must configure every promotion writer to pass the
  rotation context. Writers without that context remain fail-closed on a
  checkpoint. Verify process-manager quiescence and restart/reload during the
  initial legacy-to-checkpoint handoff. Because providers load configuration
  once at process startup, after every continuation all serving workers must
  reload the new generation and confirm its manifest/ledger pins before traffic
  resumes; otherwise stop serving until that acknowledgement is complete.
- Exact-head CI must execute the continuation, capacity-boundary, idempotent
  retry, crash-injection, and multi-generation regression tests.
- Test promote, reject, revoke, recordless refused decisions, and re-promotion
  against both legacy and new readers across multiple generations.
- Run integrated evidence audit, Docker persistence, staging, and security
  acceptance at the exact final commit.
- Obtain independent human security acceptance before production use.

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
