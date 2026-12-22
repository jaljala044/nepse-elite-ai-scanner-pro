# Third-party provider qualification and owner source directive

**Effective:** 2026-12-21  
**Authority:** explicit project-owner instruction in the active project conversation.  
**Scope:** all new NEPSE market-data collection, refresh, reconciliation and downstream research inputs.

## Owner directive

Do not make further requests to official NEPSE websites or APIs for any data required by this project. Do not schedule, dispatch or otherwise run direct official NEPSE collectors. Use third-party providers such as Chukul, ShareSansar, MeroLagani, Punji and other data providers, subject to their terms and source-rights requirements.

This directive does not authorize scraping, copying, storing, redistributing or automating access to a third-party provider where its terms prohibit that activity or where the required permission is unknown. Publicly reachable endpoints are not, by themselves, permission to retain or reuse the data.

## Existing project pipeline

Reuse the existing source registry, `backend/app/source_collector.py`, provider URL-template support, raw capture manifests, source-specific normalizers and two-lineage evidence policy. Do not create a parallel ingestion pipeline.

The collector is designed to preserve raw bytes, retrieval timestamps, source URLs, content types and SHA-256 hashes. It does not grant provider rights. All configured providers remain blocked until their access method, rights, schema and retention terms are documented. The removal of owner-supplied ShareSansar environment attestations in PR #848 does not authorize collection while rights are unknown: ShareSansar entry points must return `BLOCKED_RIGHTS` before network access until written source-use permission is verified.

## Provider rights audit — 2026-12-21

| Provider | Publicly observed access | Rights / limitation | Current decision |
|---|---|---|---|
| Chukul | Research/analytics platform with paid plans; broker desk, charts and signals. | No public developer API or raw-data reuse/redistribution permission was verified. | Request no-cost research API/export permission; do not automate the logged-in interface or use paid plans under the $0 constraint. |
| ShareSansar | Public pages and third-party chart/history mirrors exist. | ShareSansar-derived archive code may be MIT, but the archive maintainer explicitly says the market data is not covered by MIT and grants no data rights. ShareSansar terms disclaim accuracy but do not clearly grant automated collection/storage rights. | Obtain written permission from ShareSansar/upstream data owner before automated capture or raw retention. |
| MeroLagani | Public market pages and datewise displays. | Published terms prohibit automated collection (scripts, APIs, screen scraping, data mining, robots) and storage/reproduction without prior written permission. | Excluded from automated ingestion unless written permission is obtained. |
| Punji | Free consumer web/app; market data is displayed from NEPSE-published data. | Terms prohibit systematic extraction for redistribution. User has also instructed that official NEPSE-origin data is not to be used as a project input. | Excluded unless provider can offer a separately sourced third-party feed and grants written research/retention permission. |
| Nepalytix | Advertises no-key JSON APIs for prices, indices, floorsheets and broker analytics. | Terms prohibit automated bots/scripts without prior written consent and copying/redistribution without written permission; API personal/research use is stated separately. | Request written consent covering automation, raw retention, derived research and any display use before calling API from collectors. |
| ShareHub | Public API documentation for historical charts, price history, broker analytics and floorsheets. | Requires a licensed Data API account, service entitlement and allow-listed server IP. | Not available under $0 budget absent explicit owner approval; no credentials or paid licence assumed. |
| Urek Hugging Face dataset | Public daily floorsheet/index archive; dataset card declares MIT, schema and 2024-01-02 through 2026-08-26 coverage. | The project's existing provenance review says this is a publisher-level licence claim only: the card does not identify the exact upstream endpoint/acquisition code or prove upstream rights or independent lineage. The public viewer currently fails on a quoted contract-number value declared as int64. | Bounded parser/reconciliation research only, with exact string contract IDs and source separation. No canonical promotion or independent-lineage credit until provenance and rights are resolved. |
| Other public datasets / archives | Existing project register includes additional public Parquet and GitHub archives. | Check each dataset card, repository licence, upstream lineage, data rights, immutable revision and provenance independently. A code licence does not automatically license underlying data. | Research-only until each source's rights and lineage are established; prefer bounded read-only tests and preserve source separation. |

## Collector retirement applied in PR #814

The following five direct official-NEPSE workflows are replaced by inert manual-dispatch stubs whose sole job is guarded by `if: ${{ false }}`, with no schedule or push trigger:
- `.github/workflows/capture-nepse-market-summary-history.yml`
- `.github/workflows/capture-nepse-price-volume-daily.yml`
- `.github/workflows/capture-nepse-daily-security-prices.yml`
- `.github/workflows/capture-nepse-conflict-ohlcv.yml`
- `.github/workflows/capture-nepse-security-history.yml`

The former mixed primary-reference workflow is reduced to a manual CDSC clearing-member capture only. Its NEPSE holiday listing/API requests and push trigger have been removed. The CDSC source is a separate clearing corporation, not an NEPSE endpoint. A regression test checks all five retired workflows and verifies the retained workflow contains no NEPSE host/client reference.

## Qualification gates

Before enabling any provider collector, record:
1. Provider identity, exact endpoint/export method and immutable documentation/version.
2. Terms/license URL, date checked, permission evidence, allowed purpose, automated-access status, raw retention, derivative use, public display, redistribution and deletion/retention requirements.
3. Authentication and access method issued by provider; never reverse engineer private endpoints, bypass login, rate limits or bot controls.
4. Exact schema, field definitions, timezone, market-session semantics, corporate-action basis, pagination, history depth, rate limits and freshness.
5. Retrieval timestamp (UTC), provider's source timestamp/session, HTTP status, content type, raw byte count, SHA-256, collector/parser version and immutable source revision.
6. Symbol/security identity, lifecycle, date coverage, duplicates, missing sessions, OHLC bounds, volume/turnover arithmetic and cross-provider discrepancies.
7. Upstream lineage. Multiple sites reusing one feed count as one lineage.
8. Independent review and exact-head CI before any merge or promotion.

## Current status

- No new provider payload was collected or stored in this qualification pass.
- No provider is yet approved for automated collection plus raw retention under a verified no-cost permission grant.
- The Urek dataset has an existing one-session parser smoke test and pinned inventory in prior project evidence; this does not establish full archive completeness, upstream data rights or independent lineage.
- Existing third-party datasets and previously acquired project archives remain unchanged; their prior provenance and rights classifications are not upgraded by this document.
- No canonical history, certification ledger, training input, scanner signal, production configuration or admission count is changed.
- Production remains HOLD / NO_TRADE; AI/BUY remains disabled; canonical admissions remain zero.

## Next execution

1. Obtain no-cost written research/API permission from Nepalytix, Chukul, ShareSansar and Punji (for Punji, only if its feed can be independently sourced without official NEPSE collection).
2. In parallel, recheck the immutable Urek dataset revision and publisher-declared MIT licence; reuse existing pinned sample evidence before any additional download. Keep it research-only until upstream provenance/rights and complete file-level coverage are resolved.
3. Use the existing collector on only datasets/feeds whose rights are established; run read-only schema, quality, coverage and independent-lineage reports.
4. Do not restore any official NEPSE scheduled or manual collector unless the project owner explicitly reverses this directive.
