# Portfolio notification recovery

Private SQLite stores require one filesystem link. Keep the canonical database
path, owner-only file permissions and verified parent directory. SQLite uses
the database pathname to locate journals and WAL sidecars. Separate hard-link
names cannot safely be supported by an inode mutex alone.

Dispatch claims and writes run under the verified inode guard. The initial
phase validates and prepares the schema. Subsequent phases check the same
store and claim token, skip repeated schema setup and close the SQLite
connection before provider I/O. Result counters include only committed claim
updates.

The dispatcher records `provider_pending` before provider I/O. A lost result
afterward is ambiguous. Restore the original verified store and its safe
path. A recovery-capable adapter must expose a stable `recovery_scope`
identifying the provider account and deduplication domain. Its
`recover(notification)` must query or safely replay with the original outbox
`idempotency_key`. Recovery uses the same scope and key after lease expiry.
An inconclusive response remains in recovery, with bounded backoff. Legacy
processing claims or attempts through providers without a verified recovery
contract surface in `recovery_required` for operator reconciliation. Do not
resubmit those notifications through an ordinary send operation.

The shipped SMTP and generic webhook adapters make no provider-deduplication
guarantee. A provider accepting an HTTP idempotency key does not establish
exactly-once delivery. Keep provider receipts and instance details private.

Evidence basis: [CodeRabbit exact-head review](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/pull/615#pullrequestreview-6228265137)
and [independent acceptance review](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/pull/615#issuecomment-7496586546).


## Corrective regression notes — 2026-12-21

- SMTPUTF8 unsupported responses are explicit pre-submission refusals and are
  retryable; a TCP connection refusal on webhook transport is also definite
  non-submission. Timeouts and other ambiguous transport failures remain
  fenced against blind resend.
- If a second dispatcher encounters an expired claim while the original
  provider call is still in flight and no recovery adapter can safely take
  over, it records `recovery_required` and clears the lease while retaining
  the original claim token. The original worker can still persist a definitive
  provider acknowledgement; if it never returns, the row remains held for
  operator reconciliation rather than being resent.
- Regression fixtures pin the portfolio valuation and alert cutoffs and use
  a recent synthetic session for quarantine-registry checks. This avoids
  wall-clock aging of fixed 2026-11-28 fixtures.
- Hosted exact-head qualification must still pass after these corrections;
  no real provider delivery, production activation, or independent acceptance
  is claimed.
