# Historical certification evidence

The dashboard reads `GET /v1/research/historical-certification` through the existing deployment authentication perimeter. The response is an aggregate snapshot from [master-data PR #106](https://github.com/jaljala044/Nepse-master-data/pull/106), at [commit 829afe8](https://github.com/jaljala044/Nepse-master-data/commit/829afe8ed17e3c5d512bf5b09341bdb0459ec64e) and [hosted run 48861708936](https://github.com/jaljala044/Nepse-master-data/actions/runs/48861708936). The provenance includes both the producer PR head and the merge commit that GitHub Actions checked out. Missing or invalid snapshot data results in HTTP 503.

The turnover categories partition ledger records. The other panels describe overlapping evidence layers. An existing OHLC ledger attestation does not confer volume, turnover, adjusted-series or production eligibility. Floorsheet and official corroboration each apply to turnover alone. Exact matches awaiting independent lineage and rounding variances are separate from conflicts. Owner and independent provider verification counts are `null` because the qualified diagnostic does not report them. CA, PIT and adjusted-series counts reflect the producer's corresponding per-record unverified blocker. The dashboard cannot authorize or admit records.

## Regenerate the committed snapshot

Download artifact `16561859873`, named `historical-eligibility-diagnostic-2026-12-07`, from the pinned hosted run as its original ZIP. Use the app's Python environment and compare the verified projection with the committed snapshot.

```sh
python backend/tools/export_historical_certification_snapshot.py /path/to/qualification.zip |
  diff -u backend/app/historical_certification_snapshot.json -
```

The exporter checks the hosted ZIP SHA-256, verifies the row CSV against the producer summary, and reconciles row-level value classifications and blocked dispositions against that summary. It writes the aggregate projection to stdout. A future diagnostic requires explicit qualification and a new provenance pin before replacing this snapshot.
