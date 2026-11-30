# Secondary first-trade candidates — 2026-11-30

Sixteen securities that remain marked unverified in the 2026-11-26 lifecycle input now have secondary profile dates to investigate. Nine have a contemporaneous ShareSansar market report showing activity on the proposed first-trade date; the remaining seven have profile/listing/chart evidence only.

| Symbol | Company | Listing date | First-trade date candidate | Evidence strength |
| --- | --- | --- | --- | --- |
| AHL | Asian Hydropower | 2023-03-22 | 2023-03-23 | SRAN profile + same-day ShareSansar report |
| ANLB | Aatmanirbhar Laghubitta | 2023-04-30 | 2023-05-02 | SRAN profile + same-day ShareSansar report |
| AVYAN | Aviyan Laghubitta | 2022-09-23 | 2022-09-25 | SRAN profile + same-day ShareSansar report |
| BEDC | Bhugol Energy Development | 2023-06-07 | 2023-06-08 | SRAN profile + same-day ShareSansar report |
| BGWT | Bhagawati Hydropower | 2023-10-11 | 2023-10-12 | SRAN profile + same-day ShareSansar debut report |
| KDL | Kalinchowk Darshan | 2023-03-22 | 2023-03-23 | SRAN profile only |
| MKHC | Maya Khola Hydropower | 2023-03-20 | 2023-03-22 | SRAN profile; ShareSansar confirms activity on 2023-03-23 |
| DOLTI | Dolti Power | 2023-06-07 | 2023-06-08 | SRAN profile + same-day ShareSansar report |
| MSHL | Mid Solu Hydropower | 2023-10-11 | 2023-10-12 | SRAN profile + same-day ShareSansar debut report |
| SMHL | Super Madi Hydropower | 2023-03-03 | 2023-03-05 | SRAN profile + same-day ShareSansar report explicitly calling it first trading day |
| CITY | City Hotel | 2023-06-08 | 2023-06-11 | SRAN profile + same-day ShareSansar report |
| IHL | Ingwa Hydropower | 2023-06-19 | 2023-06-20 | SRAN profile + ShareSansar/Merolagani listing notices |
| MCHL | Menchhiyam Hydropower | 2023-06-15 | 2023-06-18 | SRAN profile + ShareSansar listing notice + NEPSEDATA history start |
| MHCL | Molung Hydropower | 2023-04-12 | 2023-04-13 | SRAN + NepseLabs profiles |
| SMH | Super Mai Hydropower | 2023-03-20 | 2023-03-22 | SRAN profile only |
| HHL | Himalayan Hydropower | 2022-08-05 | 2022-08-07 | SRAN profile only |

## Evidence treatment

- These are **candidates**, not verified lifecycle starts.
- Listing date and first-trade date remain separate fields.
- Same-day market reports establish that a security traded on that date, but do not alone prove it was the first executed trade.
- SRAN profile lineage is not independently established. Do not assume its dates are independent of ShareSansar or other data vendors.
- No page payloads were captured or hashed in this research pass. Capture time, raw payload and SHA-256 are required before evidence-store ingestion.
- The authoritative lifecycle input and event ledger are unchanged. All 16 remain unverified; no training/backtest/canonical admission.

Machine-readable source URLs and per-symbol claims are in first_trade_secondary_candidates_20261130.json.
