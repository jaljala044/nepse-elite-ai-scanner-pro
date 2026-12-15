# CH09 — News and corporate-actions section
Date: 2026-12-15
Status: implementation in progress; research-only

## Parent task and branch relationship

- Owner-approved task: issue #628, CH09 (P1 — news/corporate actions).
- Frontend dependency: draft PR #627, branch `chatgpt/phase8-clean-ui-foundation`.
- This work is isolated on `feat/ch09-news-section-20261215`, based on PR #627 head `41fe49d9cc49ebd8e784d852375f077917d6133b`.
- Do not edit PR #627 or its branch. This is a stacked feature slice.
- Prior notice research PR #174 is closed unmerged; preserve that disposition.

## Existing foundations to reuse

- `backend/app/corporate_action_policy.py`
- Existing official notice capture tooling and `backend/tests/test_capture_official_notice.py`
- `backend/app/source_provenance.py`, `source_trust_registry.py`, and `source_collector.py`
- Existing stock-detail tabs in `frontend/index.html` and `frontend/stock-details.js`
- Existing build parity under `frontend/public-build/`

No second corporate-action ledger, generic scraper framework, or parallel provenance registry should be introduced.

## Product scope

1. A market-wide News & Announcements destination.
2. A News tab in the selected-stock detail view, filtered to that symbol.
3. Separate lanes for:
   - NEPSE/company disclosures and exchange notices;
   - secondary market news and reporting.
4. Filters for symbol, category, source tier, and date; newest-first ordering only where publication timestamps are valid.
5. Each item shows headline, symbol when supplied, category when safely classified, publisher/source tier, publication timestamp, retrieval timestamp, and original-source/document link.
6. Mobile and desktop share the same data contract and behavior.

Initial categories: AGM/SGM, dividend, bonus, rights, book closure, financial reports, board/CEO/auditor appointments, trading halt/resumption, listing/delisting, exchange circular/news, and general market news.

## Source policy

- First-party NEPSE pages and original NEPSE-hosted attachments are the authority for exchange/company disclosures.
- The YONEPSE public JSON archive is a third-party mirror/discovery source. Its records may carry direct NEPSE attachment URLs, but must remain labeled as mirror-derived until the original document is fetched and verified. Do not label the mirror itself as NEPSE.
- ShareSansar and Merolagani are secondary publishers. Display them as secondary sources and link to the original article. Do not present their reporting as official filings.
- Exclude ShareHub's authenticated API because its documentation requires an account/token and an enabled service package; no paid service is authorized.
- Respect source terms, robots/access controls, request limits, and copyright. Prefer headline + source link; do not republish full article text.

## Evidence and safety contract

- Preserve stable source identity, source URL, publisher, source tier, symbol, published time as supplied, fetched time, and attachment URL where present.
- Keep publication time distinct from retrieval time. Do not invent or silently normalize dates, amounts, ratios, or event facts.
- Deduplicate on stable source identity (source + record/document ID); do not merge records on headline similarity alone.
- A mirrored notice is not an official attestation. Original NEPSE PDF bytes/hash and source response metadata are separate evidence.
- Do not automatically write news into the corporate-action ledger, adjust OHLC, change chart history, or alter scanner decisions.
- No sentiment score, price-impact prediction, or BUY/SELL inference in this slice.
- Missing, stale, malformed, or unreachable sources must render an explicit unavailable/stale state, never fabricated content or zero-valued substitutes.

## Acceptance gates

- Schema validation rejects malformed records, invalid URLs, unknown source tiers, invalid symbols, and non-timezone-qualified timestamps where a timestamp is required.
- Tests cover stable-ID deduplication, source-tier labeling, missing timestamps, source outage, stale cache, symbol/category/date filtering, HTML escaping, and attachment link safety.
- Frontend tests cover empty/loading/error/stale states, keyboard-accessible filters/tabs, mobile layout, and stock-symbol isolation.
- Build/source parity is maintained for every changed frontend asset.
- Exact-head hosted CI and independent review must pass before merge.
- No merge, deployment, production activation, or data promotion is authorized by this task.

## Cost and operational constraints

- $0 additional project spend.
- Free/open-source tools and publicly accessible sources only.
- No paid APIs, subscriptions, licenses, hosting, or services.
- No modifications to historical archives or canonical datasets.


## Initial source verification (2026-12-15)

- NEPSE's public data-search page is discoverable at `https://www.nepalstock.com.np/datasearch.php`; it is JavaScript-driven and was not readable through the text fetch interface. A direct machine-readable first-party feed contract has not yet been independently established.
- The YONEPSE developer documentation describes public, unauthenticated JSON mirror endpoints:
  - `https://raw.githubusercontent.com/Shubhamnpk/yonepse/main/data/notify/disclosures.json`
  - `https://raw.githubusercontent.com/Shubhamnpk/yonepse/main/data/notify/notices.json`
  - `https://raw.githubusercontent.com/Shubhamnpk/yonepse/main/data/notify/exchange_messages.json`
- The disclosures mirror was reachable and contained current-looking rows with symbol, title, body, source text, `publishedAt`, and direct NEPSE-hosted PDF attachment URLs (sample record: SSHL, published 2026-12-14). This proves the mirror endpoint is accessible, not that the mirror is a first-party NEPSE feed.
- The notices sample contains `expiresAt` but not a reliable publication timestamp. Expiry must never be substituted for publication time.
- Exchange-message records may omit `publishedAt`; missing timestamps must remain explicitly missing.
- ShareSansar's public news and announcement pages and Merolagani's announcement listing are discoverable and readable, but remain secondary sources. The first implementation must link out rather than republish full article text.
- ShareHub's announcements endpoint is documented behind an authenticated account and enabled service package; it is excluded.

## Outstanding source gates

1. Verify whether the current NEPSE site exposes a stable, first-party JSON contract for disclosures/notices and test the original attachment fetch path.
2. Check source terms and permitted automated access before adding recurring collection.
3. Establish source freshness metadata independently of client retrieval time; a successful HTTP fetch alone does not prove that a mirror has refreshed.
4. Only after those checks, implement a resilient adapter/cache and add exact schema fixtures. Until then, mirror-derived records remain visibly third-party and research-only.


## Implementation delivered on the isolated branch (2026-12-15)

- Added `backend/app/news_feed.py`: read-only, five-minute in-memory cached adapter for YONEPSE disclosures, exchange messages and general notices.
- Added `GET /v1/news` with symbol, category, record-type, date-range and bounded limit filters; added `GET /v1/news/status`.
- Registered the router in `backend/app/main.py`.
- Added stable IDs scoped by source/feed/record ID; no headline-similarity deduplication.
- Added explicit third-party mirror labeling; only HTTPS attachment links on the NEPSE host are surfaced, with a warning that the linked attachment has not been independently verified.
- Naive source publication timestamps remain unqualified; notices' `expiresAt` is not treated as a publication date. Only timezone-qualified timestamps are used for precise chronological ordering.
- The API exposes headline/category/metadata and links, not copied body/article text.
- Added a market-wide News & Announcements page, symbol/category/type/date filters, and a selected-company News tab. UI renders source content with `textContent`, not HTML injection.
- Added `frontend/news.js` to the static build copy list and registered syntax/contract checks in `frontend/package.json`.
- Added backend normalization/source-safety tests and frontend static contract tests.

## Validation state

- Code and tests are committed on the isolated feature branch.
- Tests have **not yet been executed** in a repository runtime. The draft PR is intended to trigger the hosted checks.
- No first-party NEPSE JSON contract has been independently established. Current records are mirror-derived only.
- Source terms/rights review remains open. The feature is not authorized for production distribution or automated scheduled harvesting until that review is completed.
- No canonical store, corporate-action ledger, OHLCV history, scanner output, or deployment configuration is modified.
