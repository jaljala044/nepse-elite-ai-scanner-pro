# Scoped historical eligibility review CLI

This operator command connects the existing rolling 3-year / 5-year / 2015-onward scope audit to a reproducible, per-symbol review artifact. It is read-only and does not promote data or authorize a backtest.

## Inputs

- The canonical project calendar CSV at data/reference/nepse_session_calendar.csv.
- A JSON record bundle with schema_version 1, the requested symbol, and a records array.
- A JSON effective-dated lifecycle bundle with schema_version 1, the same symbol, and a lifecycle object.

The record rows must use the schema expected by app.scoped_historical_eligibility.review_scoped_history. Every record retains its own evidence ID, source SHA-256, availability timestamp, rights status, adjustment basis and explicit traded/no-trade status. This command does not infer missing fields.

## Example

Run from the backend/ directory:

    python review_scoped_historical_history.py --calendar ../data/reference/nepse_session_calendar.csv --records /path/to/CFCL-records.json --lifecycle /path/to/CFCL-lifecycle.json --symbol CFCL --as-of 2026-11-30T12:00:00Z --years 3 --required-warmup-sessions 200 --minimum-sessions 120 --output /path/to/new/CFCL-scope-review.json

Use --years 5 for the preferred research window or --years extended for the 2015-onward extended audit. Supply --warmup-start YYYY-MM-DD only when the causal pre-window boundary is explicitly selected.

## Output and exit status

The JSON report binds the exact calendar, record-bundle and lifecycle-bundle bytes by byte count and SHA-256. The output is created exclusively; an existing report is never overwritten. The input files are read-only.

- Exit 0: the segment is a candidate for independent review only.
- Exit 2: blockers exist or the command cannot produce a valid report. A blocked review report is still written when the inputs were valid and the review completed.

A project-accepted calendar date is not silently upgraded to an exchange-verified open session. Missing schedule evidence, lifecycle gaps, insufficient warmup, incomplete continuity, future observations, source-rights gaps and other blockers remain visible.

The output always sets exploratory replay, approved backtest, canonical promotion, training and production recommendations to false. A clean review is not independent approval.
