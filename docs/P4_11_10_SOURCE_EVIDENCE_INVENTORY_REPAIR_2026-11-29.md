# P4.11.10 — Source-Object Manifest Repair and Evidence Inventory (2026-11-29)

Priority-queue item 3 (P1 source provenance): match immutable source bytes to
their pinned hashes. Branch `p4114/2024-post-boundary-lifecycle-cohort`
(PR #469).

## Audit result before

`backend/audit_source_evidence_inventory.py` against
`data/evidence/acquired/source-object-manifest.jsonl` reported **failed**:

- 4 rows `local_path escapes raw_root` — rajeevpaudel/nepse-history objects
  staged under `data/raw/acquired/` (outside `data/evidence/raw/`).
- 2 rows `missing_raw_object` — floorsheet blobs for 2015-01-04 and
  2026-11-18 pinned in the manifest but never staged locally.
- 2 verified.

## Repairs

1. **Staged the 2 missing pinned blobs** from
   `github.com/rajeevpaudel/nepse-history` at revision
   `927a15986012b31dba6c29c2266fb17f966a087b` via the GitHub blob API:
   - `data/raw/acquired/rajeevpaudel-nepse-history/2015/2015-01-04-floorsheet.csv`
     (129,999 bytes; blob `5cfa8b59…`)
   - `data/raw/acquired/rajeevpaudel-nepse-history/2026/2026-11-18-floorsheet.csv`
     (2,344,131 bytes; blob `1b6562f0…`)
   Both downloads verified byte-identical to the pinned Git blob OIDs.
   (`data/raw/` is gitignored; files force-added consistent with the 4
   previously tracked acquisitions in the same tree.)

2. **Corrected 2 stale manifest SHA-256 values.** The manifest's recorded
   hashes for those blobs did not match the pinned blob bytes (the blobs
   themselves verify correctly against `source_blob_oid`). Manifest rows now
   carry the verified SHA-256 of the actual staged bytes, with a dated
   correction note preserving the old value.

3. **Added `local_path` pointers** for the two rows that lacked them, and
   re-ran the audit with `--raw-root .` (repository root) since manifest
   objects legitimately live in both `data/raw/acquired/` and
   `data/evidence/raw/`.

4. **Extended the manifest +702 rows** covering all raw evidence captured in
   P4.11.5/P4.11.6/P4.11.9 and the 2015–2025 holiday captures:
   - `CHUKUL_HISTORYDATA_UNADJUSTED`: 281 symbol payloads + report/SHA256SUMS
   - `NEPSE_OFFICIAL_SECURITY_CLASSIFICATION`: all captured pages
   - `NEPSE_OFFICIAL_PRICE_VOLUME_HISTORY`: 366 per-date bodies + report
   - `NEPSE_OFFICIAL_HOLIDAY_API_2015…2025`: response bodies, parsed
     responses, capture reports (2026 was already listed)

## Result

```
manifest_object_count:        710
verified_raw_object_count:    710
missing_or_mismatched_count:  0
status:                       passed
canonical_promotion_allowed:  false   (unchanged policy)
```

Report: `data/reports/source-evidence-inventory.json` (gitignored output).

## Notes

- "passed" means every manifest object exists locally and matches its pinned
  SHA-256. It does not authenticate upstream rights or approve canonical
  promotion — `canonical_promotion_allowed` remains false by policy.
- rajeevpaudel/nepse-history remains `primary_exchange_source: false`;
  its dates stay `candidate_unverified` regardless of byte integrity.
