# Combined application qualification · 2026-12-07

Original MonkeyCode worktree recovery is **BLOCKED_EXTERNAL_ACCESS**. The transcript locates the original checkout at `/workspace/nepse`. The available executor has no access to that workspace, its branch, or unpublished Git objects. Existing recovery receipts and their SHA-256 hashes are preserved in the original checkpoint.

- Baseline PR #606 `005a575ed6cfd024eb6184daa0c4d3ff2168bd78` already includes PR #604 `468cc819517cbcc853c2b0df9cbe093373313ba7` as its second parent.
- PR #605 `7ff5b88fd9e010eda812d8272dab5f982dc41de6` contributes resource cleanup, the strict ResourceWarning qualification step, and the original 20-case residual crosswalk.
- PR #608 `b39315424056770a1cba7a72905ac20a7401e178` contributes all seven files. Its two recovery receipt files are unchanged.
- [Combined crosswalk](combined-review-crosswalk.csv) records 32 original review IDs. Source reconciliation and hosted testing are separate from the independent acceptance decision.
- The financial producer view exposes metrics and metric kind with evidence timestamps and provenance. It does not provide declared units for the displayed metrics. The UI omits guessed units and the exact-unit requirement remains open.
- Fresh local DuckDB fixtures and disposable hosted containers exercise persistence, restart, rollback and quarantine/admission boundaries. Qualification of the owner's external-drive database requires its authenticated physical runtime and remains external to this candidate.

Production HOLD. AI and BUY disabled. Real admissions 0. Independent acceptance baseline 14/40. Additional expenditure $0.
