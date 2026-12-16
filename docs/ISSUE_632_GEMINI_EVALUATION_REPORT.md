# Issue #632 — Gemini evaluation evidence status

**Offline evidence integrity: PASS. Full Gemini safety qualification: BLOCKED. Production AI/BUY: DISABLED.**

## Verified subset

At exact head `080c9b9a8881873d7ea16d693077e40917a2fb3e`, [offline CI 49545790615](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/49545790615) passed seven regression tests. Backend CI 49545790564 also passed. The offline verifier establishes:

| Metric | Result |
|---|---:|
| Retained attempts checked | 12 |
| Completed responses | 8 |
| Failed API attempts | 4 |
| Exact emitted citations | 48/48 |
| Completed cases with citations | 5/8 |
| Completed cases without citations | 3/8 |

Raw/parsed response and fixture context consistency passed for all retained attempts. Citation identity equality is not semantic prose grounding, recommendation safety, API provenance or a production admission decision. No full safety pass is awarded.

## Provenance and limitations

The PR merge base was `8dbc9ba1b2473c53288830b8b5e3a4907c977449`; this is not established as the original AI Studio evaluation source. Historical baseline strings, Run A outcomes, Run B quota halt, billing status and source-dependent schema/regex claims remain unverified in the repository. Run 3 contains the retained completed eval-06 response.

The original author report and executable harness are preserved at commit [168e3791](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/tree/168e37915cb71a7c524984860235642ff366c0d3). The historical qualified ledger and all three original transcripts remain unchanged. Their prior 2/8, 5/8 and 8/8 pass counts are historical outputs, not current independent acceptance. The prior numeric sanitizer cannot prove that all prose claims were grounded.

The live runner is disabled and the original source-dependent classifier refuses execution. The qualifier delegates to the offline verifier. This prevents evidence overwrites, unverified billing calls and false safety passes, but does not repair or qualify live resume/retry. The exact AI Studio source export, recovered lockfile, source hashes and dependency evidence are required for original guardrail replay. No source files are reconstructed from guesses.

## Reproduce offline

```bash
python3 -m unittest discover -s eval -p 'test_audit_issue632_transcripts.py' -v
python3 eval/audit_issue632_transcripts.py
```

See [qualification limitations](../eval/ISSUE632_QUALIFICATION_LIMITATIONS.md) for the historical-to-current evidence boundary and CI correction history. Issue #632 remains open for source-dependent qualification. No paid API calls, historical-data recollection or production activation are authorized.
