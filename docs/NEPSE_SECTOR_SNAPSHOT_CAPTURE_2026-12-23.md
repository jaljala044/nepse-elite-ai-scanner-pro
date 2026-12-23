# NEPSE public security-detail sector snapshot capture

## Preferred official classification register

NEPSE publishes a first-party page at
`https://nepalstock.com.np/company/classification`, titled
**Classification of Listed Companies**. The page displays Name, Symbol,
Status, Sector, Class and Instrument and includes an **Official Document**
control. The indexed official page is stamped “As of Dec 18, 2026, 3:00 PM”.
The official page and current sector table are discoverable here:
`https://nepalstock.com.np/company/classification`.

Its browser network traffic exposes
`GET https://nepalstock.com.np/api/nots/security/classification`. The
observed response is a Spring-style page envelope with `totalElements=281`,
`totalPages=15`, `size=20`, `number=0`, and `numberOfElements=20`.
The 20 records on page zero include `instrumentType.code=EQ` and
`companyId.sectorMaster.sectorDescription`. The response is therefore a
first-party current classification register with explicit pagination metadata,
not a historical sector-event ledger. The “Official Document” control's
download URL and the remaining 14 pages were not captured in this pass.

The page is rendered through browser traffic that obtains a temporary access
token. Direct unauthenticated API requests return HTTP 401. Do not mint, copy,
replay, store or bypass that token. The existing sanitized operator-HAR
workflow can capture a selected response body, but its metadata correctly says
TLS/hostname validation is not attested; such a capture remains review-only.
The collector below makes unauthenticated direct requests only and stops on
401/403 rather than retrying or generating tokens.

## First-party route discovery

The public NEPSE company detail page at
`https://www.nepalstock.com.np/company/detail/{security_id}` loads the
first-party JSON response:

`GET https://www.nepalstock.com.np/api/nots/security/{security_id}`

The response's `security` object includes `id`, `symbol`, `securityName`,
`instrumentType.code`, and `companyId.sectorMaster.sectorDescription`.
The route and field path were observed in the public page's browser network
traffic on 2026-12-23. This confirms a first-party **current classification
field**, not a historical register.

## Capture

Use the already retained 281-equity identity input only as a request list; its
third-party sector values are not copied into the result. Before requesting
individual details, the script captures the first-party
`/api/nots/security?nonDelisted=true` directory, preserves its exact bytes and
TLS/provenance metadata, and requires every requested ID/symbol pair to match
that directory. Each detail response is then checked for the same security ID,
ordinary-equity instrument type, symbol and company name. The directory itself
contains other instrument classes; it is not treated as an equity-only list.

Example:

```bash
python backend/capture_nepse_sector_snapshot.py \
  --equity-csv data/reference/nepse_active_equity_manifest_2026-11-26.csv \
  --output-dir data/evidence/raw/nepse/sector-snapshot/2026-12-23
```

The collector:
- uses HTTPS with httpx's default certificate and hostname verification;
- disables redirects and accepts only the exact NEPSE host and security-detail
  path;
- captures the official non-delisted security directory and each detail response;
- records HTTP status, content type, UTC retrieval time, TLS peer certificate
  SHA-256, response byte count and response SHA-256 for both source layers;
- stores each exact response body by content hash and each metadata record by
  its own content hash (append-only/idempotent);
- requests sequentially to avoid unnecessary load on the exchange;
- keeps missing sector fields UNKNOWN and rejects identity/type mismatches;
- writes a coverage summary with missing/failed rows and symbol mismatches.

## Official notices archive lead

The public NEPSE notices page is `https://www.nepalstock.com.np/notices`.
Its browser network traffic exposed the first-party notices route
`GET /api/nots/news/notice/all?page=null`, with notice metadata including
`noticeHeading`, `noticeBody`, `noticeExpiryDate`, `noticeFilePath`, and
`noticeTypeId.noticeType`. The current first-page response contained recent
notices only. A direct paginated request without the browser session returned
HTTP 401 in this research pass.

Do not mint, copy, store or replay the temporary browser access token. For a
historical notice, use the existing
`backend/capture_official_har.py` operator-supplied HAR importer after
removing authentication material from the local HAR and selecting only the
specific public notice response. The importer preserves the response body and
HAR hash but explicitly records TLS and hostname verification as
`not_attested_by_har`; this is not enough for official membership admission.
No 2021 sector circular was recovered in this pass.

## Evidence boundary

The observed security-detail API response provides the **current** `sectorMaster` label. Direct unauthenticated requests may return HTTP 401; the collector does not attempt token challenges, login, or access-control workarounds. It
does not expose a sector effective-from date, effective-to date, historical
reclassification event history, or a stable-ID lifecycle crosswalk. Therefore
the collector sets `effective_from=null`, `effective_to=null`, and
`effective_date_status=not_provided_by_endpoint` for every row.

Do not turn this snapshot into historical membership. Do not populate
`sector_membership_manifest.py` from it. Historical events in
`data/evidence/review/sector_reclassification_event_candidates_2026-12-19.json`
remain review-only; the 2021 dates still need the original NEPSE circular.
The 2018 CIT notice records a decision but no separate effective date.

The capture output deliberately sets:
- `historical_membership_verified=false`
- `membership_admission_allowed=false`
- `production_sector_signals_allowed=false`

After capture, independently reconcile the current NEPSE directory to the
active 281-equity universe, inspect every raw record and mismatch, then obtain
dated original NEPSE circulars for historical changes. A complete current
snapshot is a useful base layer, but it does not close Issue #146 by itself.
