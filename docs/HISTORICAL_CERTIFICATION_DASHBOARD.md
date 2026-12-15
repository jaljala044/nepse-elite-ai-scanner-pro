# Historical certification evidence

The dashboard reads `GET /v1/research/historical-certification` through the existing deployment authentication perimeter. The response is an aggregate snapshot from [master-data PR #106](https://github.com/jaljala044/Nepse-master-data/pull/106), at [commit 446a777](https://github.com/jaljala044/Nepse-master-data/commit/446a7772d231036852cb4bca6d9293038a622f70) and [hosted run 48865074122](https://github.com/jaljala044/Nepse-master-data/actions/runs/48865074122). The provenance includes both the producer PR head and the merge commit that GitHub Actions checked out. Missing or invalid snapshot data results in HTTP 503.

The turnover categories partition ledger records. The other panels describe overlapping evidence layers. An existing OHLC ledger attestation does not confer volume, turnover, adjusted-series or production eligibility. Floorsheet and official corroboration each apply to turnover alone. Exact matches awaiting independent lineage and rounding variances are separate from conflicts. Owner and independent provider verification counts are `null` because the qualified diagnostic does not report them. The separately displayed owner dispositions are review-only: five supplied pending verification, two repeat holds, one conflict hold, and one no-trade assertion hold. These nine dispositions come from the pinned [owner correction revision](https://github.com/jaljala044/Nepse-master-data/pull/108). The KMCDB no-trade assertion is for 2016-09-25. [CYCL issue #113](https://github.com/jaljala044/Nepse-master-data/issues/113) records a separate owner-directed no-trade disposition that is outside this producer artifact. CA, PIT and adjusted-series counts reflect the producer's corresponding per-record unverified blocker. The dashboard cannot authorize or admit records.

## Regenerate the committed snapshot

Download artifact `16563753481`, named `historical-eligibility-diagnostic-2026-12-07`, from the pinned hosted run as its original ZIP. Use the app's Python environment and compare the verified projection with the committed snapshot.

```sh
python backend/tools/export_historical_certification_snapshot.py /path/to/qualification.zip |
  diff -u backend/app/historical_certification_snapshot.json -
```

The exporter checks the hosted ZIP SHA-256, verifies the row CSV against the producer summary, and reconciles row-level value classifications, blocked dispositions, and owner records and counts against that summary. It also verifies the owner input digest from the pinned revision. It writes the aggregate projection to stdout. A future diagnostic requires explicit qualification and a new provenance pin before replacing this snapshot.

## Final T04 physical snapshot

The collection closure panel is administrative evidence. The final physical snapshot remains not reported until a verified record-level producer artifact is available. Refresh certification evidence performs a new no-store request, clears old values and never serves an old success on failure. Static shell cache version v27 is synchronized with the tracked build.
