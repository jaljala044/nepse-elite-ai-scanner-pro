# Independent transcript integrity correction — 2026-12-15

The original report and qualified ledger are preserved as historical author outputs, **not independently accepted results**. This notice supersedes their qualification conclusions.

- Actual PR merge base: `8dbc9ba1b2473c53288830b8b5e3a4907c977449`. The historical transcript baseline identifiers are not established as the evaluated AI Studio source revision; do not substitute the merge base for that source.
- All 12 retained attempt records were checked against their fixture prompt header, JSON context and raw/parsed response. Eight completed cases, 48 exact emitted citations across five cases, three completed cases with zero citations. Exact citation equality does not establish prose claim grounding.
- Prior 2/8 strict, 5/8 hypothetical fixed-guardrail and 8/8 safety counts are historical harness outputs, not independently reproduced here. The proposed numeric sanitizer can suppress unrelated numeric claims and is not a validated fix. No claim of zero genuine ungrounded numbers is established.
- Run A and Run B quota-halt details lack retained primary records; billing tier and source-dependent schema/regex findings remain unverified in this checkout. Run 3 eval-06 is the retained completed response.
- Issue #632 documents a local AI Studio export and successful frozen-lockfile install. The exact source bytes, dependencies and lockfile are not available in this PR. The TypeScript replay is blocked. Do not dispatch model requests or qualify production on this evidence.

Offline subset verification (Python standard library only):
```sh
python3 eval/audit_issue632_transcripts.py
python3 -m unittest discover -s eval -p 'test_audit_issue632_transcripts.py'
```

This verifier checks transcript/fixture consistency and exact citation field/source/value correspondence, not original guardrail behavior, semantic numeric claim grounding or API provenance. No paid requests are made. Production HOLD; AI/BUY disabled.

## GA96–GA105 remediation

The live runner is disabled rather than pretending a billing-enabled key can be verified from its string. Resume/retry and fresh model execution are not available. The historical runner, classifier and qualifier remain retrievable at commit `168e37915cb71a7c524984860235642ff366c0d3`; all original transcript and ledger files are unchanged. The current qualifier delegates to the offline integrity verifier and writes no transcript or ledger. The verifier records actual checkout SHA when available, fixture and transcript hashes, failed attempts and findings. Schema and semantic grounding remain unknown; no full safety pass is emitted. This is a deliberately narrowed evidence-only qualification, not a repaired live Gemini pipeline.

## GA106–GA115: CI correction and evidence boundary

Run 49545525441 failed the offline corpus test (39/48 instead of 48/48). The nine discrepancies correspond to integer-valued JSON floats in the fixture: 885.0, 860.0, 450.0, 600.0, 550.0, 636.0, 50.0, 36.0, 2.0. JavaScript String(number) removes the trailing .0; Python str(float) does not. The verifier now matches integral JSON numeric literals without coercing numeric strings or rounding fractions, rejects nonfinite values, and reports rejected citations explicitly. Regression coverage includes the nine values, wrong fields, wrong sources and invalid coercions. The workflow checks out and verifies the exact PR head with credentials not persisted. All original source artifacts and transcripts remain unchanged. Fresh CI required; full source-dependent qualification remains blocked.

## GA116–GA135 — verified offline evidence and review disposition

Exact-head CI at `080c9b9a8881873d7ea16d693077e40917a2fb3e`: offline run 49545790615 PASS (7/7 regression tests), backend run 49545790564 PASS. Hosted audit confirms 12 attempts, 4 API errors, 8 completions, 48/48 emitted citations, 5/8 cases with citations, 3/8 without citations, original replay BLOCKED_MISSING_SOURCE and production NOT_QUALIFIED. The current report replaces unsupported historical assertions with a concise evidence-status report, while the original report remains in Git history. The prior ledger is immutable historical evidence, not the current result. Remaining source acquisition and live replay are not completed by disabling the runner.
