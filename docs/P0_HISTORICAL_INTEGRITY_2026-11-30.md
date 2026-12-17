# P0 historical integrity evidence

The audit starts on 2015-01-01. The two pinned project archives contain 614,989 rows across 1,050 symbol files. Observations used for the 281-equity scope total 478,231 rows. The SMC archive has 837 equity geometry failures and four nonpositive equity price rows. The Starter archive has zero failures under these checks. The pinned archives are project sources with unproven independent upstream lineage. None of the 841 invalid keys has a dated replacement in the Starter clone. The audit rejects bad rows with their physical line numbers and retains source hashes. No prices are repaired.

All 281 provisional equities have a first observed positive-volume record in scope. Those dates are observations, not verified first executions or listing, suspension, resumption, delisting, merger or corporate-action boundaries. No new boundaries are admitted here.

## Floorsheet reconciliation

On 2026-11-18, the SocrateAI pinned archive contains all 41,594 Rajeev/MeroLagani records with exact shared fields plus 33 additional contracts covering three securities. The 33 contracts add 34,122 shares and NPR 3,631,150.50. The larger archive matches all four controls in the retained official NEPSE response: 41,627 transactions, 10,162,605 shares, NPR 4,154,925,107.54 and 347 securities. This resolves the quantified shortfall at the evidence level. Contract identity upstream, admission and publication rights remain separate review decisions.

On 2016-09-04, the 8,972 dated contracts still fall 110 short of the contemporary count of 9,082. The tested SocrateAI path was unavailable for that date. The reopened full-session question requires the original missing rows or an authoritative explanation of scope.

On 2015-01-04, contract 201501042415022 reports NPR 28,371.00 against a calculated NPR 28,370.70. Keep monetary reconciliation quarantined pending the original contract or a correction notice.

The 2026-11-18 and 2015-01-04 downloads match the Git blob IDs in the previous stratified manifest, but both prior SHA-256 values differ from the reproducibly hashed bytes. Preserve the mismatch as a provenance exception. Do not overwrite the previous manifest or treat the two SHA-256 versions as interchangeable.

## Broker identity and source rights

SEBON Annual Report FY 2016/17, Annex 10, PDF pages 70–71, records 50 source-specific broker number/name observations. All 49 broker codes in the September 4 floorsheet occur in the directory. Leave legal validity dates blank. Annual-list membership does not establish when a name began or ended, and does not establish point-in-time publication availability.

Sources

- [SEBON annual report](https://www.sebon.gov.np/uploads/uploads/ynl01cl70VOmmmPCct0XQVu0joqWykWtZYEzIitO.pdf), SHA-256 `982d16b703be3469617d118ba832fa9252cc5ff6c923a55e8d5a0bc27fb633fa`.
- [Pinned SocrateAI November 18 file](https://github.com/socrateai-official/nepse-open-data/blob/cfa92493e93211c7019a5cd0b2cbe7d400d9c4e3/floorsheet/floorsheet_2026-11-18.csv).
- [Pinned Rajeev/MeroLagani archive](https://github.com/rajeevpaudel/nepse-history/tree/927a15986012b31dba6c29c2266fb17f966a087b/data/floorsheet).
- [Official summary capture](../data/evidence/raw/nepse/market-summary-history/2026-11-30/response-body.bin).

Production rights and independent admission remain pending. This branch contains derived evidence, source pointers and hashes. It changes no canonical rows or eligibility gates.

## Owner follow-up evidence — 2026-12-07 (review-only)

The September 4, 2016 floorsheet shortfall was revisited using a secondary public mirror of the Kaggle dataset `qramkrishna/nepal-stock-exchange-data`. The source archive SHA-256 is `adc938ab6f5fb0d359d2edf17c97eed5ff3157dd7b9b10761797daa364800bba`. It supplied 30 transaction rows (SKDBL 23; TNBL 7) with unique contract IDs, arithmetic-consistent amounts, and aggregate quantity/turnover matching the two symbols' residuals. This is **30 of the 110 missing contracts at secondary-archive evidence level; 80 remain unrecovered**. The archive's publisher limits use to noncommercial/educational purposes; it is not original NEPSE response data. Do not redistribute the raw rows, treat the residual as closed, or admit these records to canonical history without separate rights and independent-lineage review. Source inventory is cross-referenced in [Nepse-master-data PR #60](https://github.com/jaljala044/Nepse-master-data/pull/60).

Three additional priority-date transaction extracts were also inspected from that secondary archive:

| Date | Extracted contracts | Extracted quantity | Extracted turnover (NPR) | Disposition |
|---|---:|---:|---:|---|
| 2016-04-05 | 2,427 | 646,073 | 493,505,923.20 | Partial; daily controls disagree |
| 2017-03-06 | 5,450 | 1,492,020 | 719,251,832.68 | Partial; daily controls disagree |
| 2017-10-17 | 4,823 | 1,195,638 | 547,842,010.71 | Partial; daily controls disagree |

The independent per-day summary candidates differ materially from the extracted archive on all three dates. These extracts are **PARTIAL / NOT CERTIFIED**. Preserve the disagreements as unresolved evidence; do not arithmetic-patch, select a preferred source, or promote these records.

This follow-up adds evidence status only. No canonical rows, source archives, eligibility gates, or production release controls are changed. All 841 OHLCV anomaly keys and unresolved floorsheet records remain quarantined/review-only pending independent evidence and review.
## Additional owner evidence — 2026-11-30 (review-only)

A follow-up comparison found that the pinned ShareSansar-derived source reproduces all five OHLCV fields for 840 of the 841 quarantined observations. Because this is shared lineage, it is not an independent correction source; all 841 anomaly keys remain quarantined. Five direct provider captures were separately reported to reconcile date-specific contract counts, volume, high, low and turnover. Their publisher opens equal the previous close (four are zero); MERO's only matched contract at NPR 392 supports only a review-only open candidate. Direct March and October 2017 captures reproduce the disputed publisher totals, while NCCB is absent from the March table. These observations do not establish canonical replacement values or justify releasing any quarantined key.

The prior owner evidence report records independent approvals as absent at that checkpoint. Preserve source-specific evidence and do not merge shared-lineage agreement with independent corroboration.
