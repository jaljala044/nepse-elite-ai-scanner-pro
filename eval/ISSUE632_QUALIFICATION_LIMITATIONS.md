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
