# Portfolio notification recovery

Private SQLite stores require one filesystem link. Keep the canonical database
path, owner-only file permissions and verified parent directory. SQLite uses
the database pathname to locate journals and WAL sidecars. Separate hard-link
names cannot safely be supported by an inode mutex alone.

Dispatch claims and writes run under the verified inode guard. The initial
phase validates and prepares the schema. Subsequent phases check the same
store and claim token, skip repeated schema setup and close the SQLite
connection before provider I/O. Result counters include only committed claim
updates. The worker commits each receipt before it authorizes the next send.

The dispatcher records `provider_pending` before provider I/O. A lost result
afterward is ambiguous. Restore the original verified store and its safe
path. A recovery-capable adapter must expose a stable `recovery_scope`
identifying the provider account and deduplication domain. Its
`recover(notification)` must query or safely replay with the original outbox
`idempotency_key`. Recovery uses the same scope and key after lease expiry.
A first-send failure also goes through recovery unless the adapter explicitly
confirms rejection or that transmission never started. An inconclusive
recovery remains in recovery with bounded backoff. A recovery hold clears
the lease and claim ownership, fencing any late completion. Legacy
processing claims or attempts through providers without a verified recovery
contract surface in `recovery_required` for operator reconciliation. Do not
resubmit those notifications through an ordinary send operation.

The shipped SMTP and generic webhook adapters make no provider-deduplication
guarantee. A provider accepting an HTTP idempotency key does not establish
exactly-once delivery. Keep provider receipts and instance details private.

## Active delivery capacity and recovery holds

The destination-wide 500-row cap applies to queued deliveries, claims and
scheduled provider recovery. Fenced terminal recovery holds with no claim
token or deadline remain in the outbox for reconciliation but do not consume
active delivery capacity. This preserves the global active cap across owners;
it is not a total historical-storage cap. No held row is automatically
deleted, retried or marked delivered. Monitor accumulated recovery holds
and storage usage; a separate audited retention policy is required before
any historical evidence can be purged.

## Upgrade and rollback

Pause dispatch on every worker before the first upgrade. Wait for active
provider calls to finish. Run the corrected dispatcher on the verified
store before restarting workers. Its first outbox access migrates older
`provider_pending` leases and fences the previous claim tokens. The same
transaction creates indexes after the required columns exist and quarantines
unverified legacy in-flight rows and attempted retries. A new retry can be
sent ordinarily only after a definite rejection has been recorded.

Once a send is authorized, `claimed_until` is cleared and only the new
`recovery_due_at` field tracks the lease. Older dispatchers cannot reclaim
those rows even after that lease expires. Before rollback, pause and drain
dispatch workers again. Keep the migrated store. Resolve or isolate all
`provider_pending` and `recovery_required` rows before enabling dispatch on
the older version. Restoring a pre-migration snapshot can discard the
recovery fence, so dispatch must stay disabled on such a snapshot.

Evidence basis: [CodeRabbit exact-head review](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/pull/619#pullrequestreview-6230137533).
