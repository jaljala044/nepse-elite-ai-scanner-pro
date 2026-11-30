# Training scope proposal and approval

The readiness gate now requires a cryptographically approved scope manifest. A
plain JSON field such as `reviewed: true` is not an approval.

## Workflow

1. Generate a proposal from the exact upstream verified session report and
   provenance report inventory with
   `app.training_scope_manifest.build_training_scope_proposal`.
2. Review the session list, source-record inventory, as-of cutoff, and upstream
   evidence independently. The proposal remains `review_required`; it cannot
   pass the training gate.
3. An authorized reviewer signs the proposal with
   `approve_training_scope`, using a reviewer-controlled secret of at least
   32 bytes. The signature binds the reviewer ID, review timestamp, decision,
   scope SHA-256, and SHA-256 fingerprints of the complete session and
   provenance report inventories.
4. Store the approved manifest as a controlled evidence artifact. Supply the
   same protected key to the read-only readiness CLI through
   `NEPSE_TRAINING_SCOPE_REVIEWER_KEYS_JSON`, a protected JSON object mapping each authorized reviewer ID to that reviewer’s unique secret.
5. Every upstream report must echo the scope SHA-256 and cover the exact
   session/source inventory required by the validator.

## Security boundaries

- HMAC establishes integrity and possession of the configured reviewer secret. The verifier only accepts reviewer IDs present in the trusted reviewer-key mapping. This is an operational allowlist, not independent proof of legal identity. Protect and rotate each key through the deployment secret manager.
- Never commit the HMAC key or place it in a manifest, report, log, or CLI
  argument.
- A generated proposal is never auto-approved. A missing key, invalid
  signature, altered scope, or missing attestation blocks readiness.
- The scope cutoff controls evidence availability; a review may occur later
  than the data cutoff. No post-cutoff evidence may be included in the scope.
- A valid scope signature does not establish source rights, exchange-primary
  authenticity, OHLCV integrity, broker beneficial ownership, corporate-action
  correctness, model quality, or production readiness. Those remain separate
  gates.
- This is a read-only readiness control. It does not start training, backtests,
  scanner recommendations, canonical promotion, or release.

## CLI

Generate a proposal (this never approves it):

```bash
cd backend
python build_training_scope_proposal.py \\
  --scope-id nepse-history-2015-onward \\
  --as-of 2026-11-30T15:00:00+05:45 \\
  --session-reports path/to/verified-sessions.json \\
  --provenance-reports path/to/reviewed-provenance.json \\
  --output artifacts/training-scope-proposal.json
```

After independent human review, approve explicitly in a protected environment:

```bash
export NEPSE_TRAINING_SCOPE_REVIEW_HMAC_KEY=\"<secret from secret manager>\"
python approve_training_scope.py \\
  --proposal artifacts/training-scope-proposal.json \\
  --reviewer-id authorized-reviewer-id \\
  --reviewed-at 2026-11-30T16:00:00+05:45 \\
  --output artifacts/training-scope-approved.json
```

The approval CLI never accepts a key on the command line. It uses the reviewer-specific secret from the protected environment. The readiness CLI receives a reviewer allowlist mapping through `NEPSE_TRAINING_SCOPE_REVIEWER_KEYS_JSON`; a valid signature from an unlisted reviewer is rejected.

## Python API

```python
from app.training_scope_manifest import (
    build_training_scope_proposal,
    approve_training_scope,
)

proposal = build_training_scope_proposal(
    scope_id="nepse-history-2015-onward",
    as_of="2026-11-30T15:00:00+05:45",
    session_reports=verified_session_reports,
    provenance_reports=reviewed_provenance_reports,
)
approved = approve_training_scope(
    proposal,
    reviewer_id="authorized-reviewer-id",
    reviewed_at="2026-11-30T16:00:00+05:45",
    hmac_key=review_secret,
)
```

The API returns deterministic, sorted inventories. It rejects duplicate IDs,
unverified session rows, malformed dates, missing availability timestamps,
and evidence available after the declared cutoff.
