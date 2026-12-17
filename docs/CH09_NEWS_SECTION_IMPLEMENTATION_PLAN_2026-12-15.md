# CH09 — Multi-publisher News headlines
Date: 2026-12-15

## Proposed source scope — rights review pending
The News section uses only the following seven public publisher sites:
- Artha Kendra — https://arthakendra.com/category/nepse
- Mero Lagani — https://merolagani.com/NewsList.aspx?id=0&popular=false
- ShareSansar — https://www.sharesansar.com/news-page
- Nepali Paisa — https://nepalipaisa.com/news
- Insurance Khabar — https://english.insurancekhabar.com/feed/
- Bajarko Chirfar — https://bajarkochirfar.com/feed/
- Nepse Bajar — https://www.nepsebajar.com/feed/

NEPSE API, YONEPSE mirror feeds, and original NEPSE documents are not part of this News feature.

## Behavior
- Fetch headline listings from all seven publishers in parallel.
- Prefer RSS/Atom where the publisher exposes it; otherwise parse the public news listing page.
- Display headline, publisher, category, source-supplied publication label, retrieval time, and canonical original article URL.
- Do not copy article body text, infer publication timestamps, or present publisher reporting as official NEPSE notices.
- Each publisher has independent available/empty/unavailable status. A failed publisher does not suppress the other publishers.
- Three-minute in-memory cache; refresh reads current public publisher listings.
- No news sentiment scoring, price-impact inference, scanner decisions, or corporate-action ledger writes.
- News remains read-only and separate from canonical market data.

## Source checks and rights status
Public listings were inspected on 2026-12-15. Automated access, caching, headline display, linking, request-rate and publisher-terms/robots assessments have not been independently documented for all seven publishers. **Rights and automated-access scope remain PENDING for each publisher; the source list is an engineering allowlist, not legal permission or a claim of publisher approval.** Do not describe sources as approved for automated reuse until the per-publisher assessment is recorded and reviewed. Mero Lagani and ShareSansar expose dated headline links; Artha Kendra exposes a NEPSE category page; Nepali Paisa exposes a news listing and individual news-detail pages; Insurance Khabar, Bajarko Chirfar, and Nepse Bajar expose RSS feeds. Publisher publication labels are retained as supplied; parsing is only used for date filtering and ordering where unambiguous. Atom `updated` is not treated as publication time; date-only metadata remains date-only and does not acquire a fabricated midnight timestamp.

## Validation and limits
The parser uses HTTPS and exact publisher-host allowlists, bounded response sizes, headline-only extraction, stable IDs derived from canonical article URLs, and per-source failure isolation. Hosted CI and browser acceptance remain required. Source robots/terms and request-rate policies must be respected; no high-frequency polling or article-body republication is introduced.

No historical NEPSE dataset, OHLCV record, broker/floorsheet evidence, scanner output, or deployment configuration is changed. No merge, production deployment, or data promotion is authorized.


## Publisher transport safety (clean-main port)

- Automatic HTTP redirects are disabled. Each redirect target is resolved and checked against the exact configured HTTPS publisher host before any follow-up request; cross-host, non-HTTPS, credential-bearing and non-standard-port targets are rejected.
- Redirect chains are limited to three hops.
- Publisher responses are streamed and capped at 5 MiB after decompression; a declared oversized content length is rejected before reading.
- Concurrent cache misses are coalesced behind one process-local refresh lock; each publisher fetch has a bounded elapsed-time deadline.
- Publisher failures remain source-level `unavailable` states and do not create headlines or influence scanner scores, trading signals or BUY authorization.
