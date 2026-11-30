# First-positive-volume lifecycle candidates

This research-only tool identifies the earliest positive-volume row observed in
each supplied source archive. It does **not** infer a listing date or first
executed trade date and does not write to the lifecycle coverage input.

## Run

From the backend directory:

    python audit_first_trade_candidates.py --input ShareSansar=path/to/share-daily.csv --input SocrateAI=path/to/socrateai-daily.csv --output data/reports/first-trade-candidates.json

Each CSV requires symbol, date and volume. A source_id column is required unless
the input is labelled explicitly as source_id=path. Open/high/low/close are
optional as a complete group; partial OHLC fields are reported as unverified.
Input files are SHA-256 hashed and byte-counted.

## Candidate classifications

- archive_boundary_first_positive_candidate: the first available archive row
  already has positive volume; the archive may start after the actual first trade.
- positive_volume_after_earlier_archive_rows: earlier archive rows exist, but
  the first positive-volume observation occurs later.
- positive_volume_on_invalid_ohlc_bar: volume is positive but the price geometry
  is invalid; it cannot serve as a valid price bar.
- positive_volume_ohlc_unverified: positive volume exists but OHLC is missing.
- duplicate_first_positive_date_rows_review_required: duplicate candidate rows
  exist on the earliest positive-volume date.
- no_positive_volume_observed: no positive-volume row is present in the archive.

Cross-source date agreement is only a research signal. It is not proof that
either archive is complete or that the date is the first exchange execution.
Every output keeps first_trade_verified=false, lifecycle_valid_from_inferred=false
and promotion_allowed=false. Human review and independent evidence remain
required before a lifecycle start can be recorded.
