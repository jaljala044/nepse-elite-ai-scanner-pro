# Third-party source capability matrix — Issue #813

**As of:** 2026-12-22  
**Purpose:** Distinguish documented or inventoried data capabilities from unknown fields, access permission, and canonical eligibility for the $0-cost third-party replacement path.  
**Evidence boundary:** This is a read-only synthesis of the repository's existing `docs/DATA_SOURCES.md`, the provider-rights findings and inventory recorded in [Issue #813](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/issues/813), and the provider gate proposed in [PR #816](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/pull/816). No provider endpoints were queried and no dataset was downloaded to produce this matrix.

## Status vocabulary

- **Documented:** A public product description, dataset card, or existing repository inventory explicitly identifies the capability. This does not prove completeness, accuracy, rights, or availability today.
- **Observed inventory:** The repository has prior file/row inventory or a bounded sample for the capability. This is not a fresh download or full-history validation.
- **Unknown:** Existing evidence does not establish the capability, schema, coverage, or access method. Do not interpret as unavailable.
- **Restricted:** The provider's terms or service model prevent automated collection or retention without additional permission/licence.
- **Excluded:** The source does not satisfy the project owner's third-party-only/no-cost boundary or another explicit policy condition.
- **Research-only:** Existing data may be inspected in bounded, source-separated research, but cannot be promoted to canonical history, backtests, scanner inputs, or production.

## Provider-by-capability matrix

| Source | Equity OHLCV / charts | Indices | Market summary | Floorsheet / broker flow | Corporate actions | Fundamentals | News | Trading calendar | Access, rights and current decision |
|---|---|---|---|---|---|---|---|---|---|
| **Chukul** | Charts/platform capability described; raw export/API schema unknown | Unknown | Platform market views; export/API unknown | Broker desk/analytics described; raw floorsheet export unknown | Unknown | Unknown | Unknown | Unknown | No public developer API or raw-data reuse permission verified. Paid research platform; request no-cost provider-authorized export. No automated login or paid plan. **Restricted / not qualified.** |
| **ShareSansar / OmitNomis mirror** | Daily OHLC history publicly described from March 2024; third-party mirror | Unknown for a rights-cleared feed | Public pages exist; structured feed unknown | No documented floorsheet archive endpoint in existing review | Unknown | Public company pages may exist; machine-readable feed unknown | Publisher news pages exist; feed/API unknown | Unknown | Mirror code licence does not grant rights to underlying market data. Automated access/storage/processing blocked pending written rights. **Restricted / research-only.** |
| **Nepalytix** | API advertises prices; exact history/schema unknown | API advertises indices | Unknown | API advertises floorsheets and broker analytics | Unknown | Unknown | Unknown | Unknown | Terms require prior written consent for automated bots/scripts and written permission for copying/redistribution. No collector enabled. **Restricted / not qualified.** |
| **MeroLagani** | Public market/datewise pages; authorized bulk schema unknown | Public market information; structured feed unknown | Public market pages; structured feed unknown | Public floorsheet/broker views; export schema unknown | Unknown | Public company/fundamental pages may exist; bulk rights unknown | Publisher news pages exist | Unknown | Published terms prohibit automated collection and storage/reproduction absent prior written permission. **Excluded from automation unless written permission is obtained.** |
| **Punji** | Consumer market-data display | Consumer market-data display | Consumer market-data display | Unknown | Unknown | Unknown | Unknown | Unknown | Product describes data as read from NEPSE-published data. This does not meet the owner's third-party-source boundary. Consider only if provider proves a separately sourced third-party feed and grants rights. **Excluded pending proof.** |
| **ShareHub** | API documentation describes historical charts and price history | Unknown in reviewed evidence | Unknown | API documentation describes broker analytics and floorsheets | Unknown | Unknown | Unknown | Unknown | API requires licensed account/service entitlement and allow-listed server IP. Outside $0 budget unless separately approved. **Restricted / not qualified.** |
| **Urek Hugging Face floorsheet-and-indices dataset** | Not established by the reviewed dataset inventory | **Observed inventory:** 6,429 index files, path dates 1997-07-20 to 2026-08-26 | Unknown | **Observed inventory:** 603 daily floorsheet files, 2024-01-02 to 2026-08-26 | Publisher says corporate actions are not adjusted | Unknown | Unknown | Dataset path dates are not an exchange calendar | Dataset card declares MIT; upstream endpoint/acquisition code and upstream rights are not established. Existing one-session sample: 85,435 floorsheet rows and 16 index rows accepted. **Research-only; no independent-lineage credit or canonical promotion.** |
| **AnkitSanjyal Parquet dataset** | **Observed inventory:** `eod_price` and `eod_history_ext`; OHLC anomalies remain in extended history | No index table established in inspected six-table warehouse | `daily_stats` table | **Observed inventory:** `floorsheet` and `broker_flow_daily` | Unknown | Unknown | Unknown | Dataset gaps are not a calendar | Existing inventory: 306 files / 1,139,853 rows across six tables. Dataset licence is listed as `other`; pipeline description states direct NEPSE capture. **Excluded from this third-party replacement path; retain prior research findings separately.** |
| **Kaggle qramkrishna/nepal-stock-exchange-data** | Per-company CSVs are not established as daily OHLCV in reviewed evidence | Unknown | Unknown | Historical trade-level floorsheet described through 2019-10-10, 218 companies | Unknown | Unknown | Unknown | Trade dates cannot be inferred from contract numbers | Listing describes noncommercial/educational use, but complete data rights and date/schema validation remain unresolved. **Research candidate only; no canonical use.** |
| **SamirWagle/Nepse-All-Scraper** | Unknown | Sector-index CSVs described | Unknown | Daily floorsheet CSV/JSON described | Unknown | Unknown | Unknown | Unknown | Public GitHub Pages/API and flat files identified; current snapshot may lag current sessions. Rights and upstream lineage not qualified. **Research candidate only.** |
| **jaljala044/nepse-history-starter / nepse-smc-data** | User-maintained EOD imports/source records and chart packages | Index data described in project scope | Unknown | Daily floorsheet data described in project scope | Depends on source record; not qualified here | Unknown | Unknown | Depends on source record; not qualified here | These are project repositories, not independent external provider lineages. Each imported record retains its own source and rights classification. **Do not count as independent corroboration by repository name.** |

## Capability conclusions

1. The only existing file-level public-dataset inventories in this reviewed set with both floorsheet and index content are Urek's archive and the Ankit warehouse. Neither currently passes the rights/upstream-lineage gate for canonical promotion.
2. Nepalytix is the clearest advertised API capability for prices, indices, floorsheets and broker analytics, but written automation/retention permission and exact API schema are prerequisites; no endpoint was called.
3. ShareHub documents a broad historical/broker/floorsheet API surface but requires a licensed service entitlement, which does not meet the current $0 constraint.
4. Chukul and ShareSansar remain permission/export requests, not authorized ingestion sources. MeroLagani remains excluded from automated collection absent written permission. Punji is excluded unless it can prove an independently sourced feed not based on direct official NEPSE collection.
5. Corporate actions, fundamentals and a complete trading calendar are **unknown across this reviewed provider set**. Publisher pages or product claims must not be treated as a machine-readable, complete, rights-cleared feed.
6. No provider in this matrix currently satisfies the full acceptance test: verified no-cost rights for the intended automated access and retention, exact documented schema, immutable source revision, representative actual sample, reproducible full coverage/quality report, point-in-time timestamps, and acceptable lineage.

## Next evidence required per provider

Before changing any status from restricted/research-only to qualified, attach:
- written provider permission and its exact scope (automated access, raw retention, research/derived processing, display, redistribution, retention/deletion);
- the provider-issued endpoint/export contract, authentication method, rate limits and schema;
- immutable source revision or export identity, raw bytes, retrieval timestamp, source timestamp, content type, byte count and SHA-256;
- instrument/session coverage, pagination completeness, duplicate and value validation, lifecycle/calendar/corporate-action handling, and point-in-time availability;
- upstream lineage assessment and independent-source comparison;
- independent review and exact-head CI.

## Safety / execution boundary

- No official NEPSE website or API was contacted to prepare this matrix.
- No third-party endpoint was called and no new dataset bytes were downloaded.
- No raw archive, source dataset, canonical history, certification ledger, production configuration, scanner state or admission count was changed.
- Do not run existing collectors merely because a URL is public or an endpoint is advertised. ShareSansar collectors return `BLOCKED_RIGHTS` before network access while permission remains unknown; this is a source-use policy, not an owner-supplied environment attestation.
- Production remains **HOLD / NO_TRADE**; AI/BUY remains disabled; canonical admissions remain zero.
- This matrix completes a documentation inventory task only. It does not satisfy Issue #813's provider-rights, complete-coverage, lineage, independent-review or production-qualification acceptance criteria.
