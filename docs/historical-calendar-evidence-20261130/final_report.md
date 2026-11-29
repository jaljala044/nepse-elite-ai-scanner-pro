# NEPSE historical validation

- **P0 partially completed.** Reconciled 229 positive-transaction sessions against original HTTP response bytes and verified one additional session in the prior capture. PR #485 still awaits independent admission review.
- **P1 completed for file content.** Processed all 2,401 pinned files and reproduced all 12 positive samples, totaling 344,595 sampled contracts. Found qualifying contract records in 2,367 files. Of 34 files with no qualifying contract, one is the disputed 2016-09-03. Completeness, effective-dated broker identity and redistribution rights remain unverified.
- **P2 partially completed.** Screened 910 early gaps against a pinned index series. Found 907 dated index observations, with no positive reported turnover for those observations. A dated ShareSansar historical recap provides positive turnover on four 2014 dates. The other 906 dates still need qualifying actual-trade evidence.
- **P3 partially completed.** Recovered and validated 70 alternate floorsheets, covering 64 missing 2024 dates and six missing 2025 dates. Twenty dates remain missing from the screened contract archives outside 2011–2014.
- **P4 partially completed.** The official summary page displayed dated records. AskNepse floorsheet access in Cloud Browser presented a terms-acceptance screen. Source acquisition used pinned Git archives and published economic reporting. The rest of the requested provider checks remain pending.
- **P5 partially completed.** Official raw data confirms 56,009 trades on 2025-12-02. The 2016-09-03 conflict is unresolved. Historical schedule notices are recorded with URLs.
- **P6 completed for this evidence pass.** The register covers the full baseline. There are 230 exchange-backed dates, 2,440 single-source open candidates, 959 unknown dates and one conflict. Zero independent approvals or canonical upgrades.
- **P7 partially completed.** Main passed 1,844 backend tests under UTC. The integration worktree passed 1,847 under UTC, including three added archive validation tests. Contract validation covers dated identity, numeric quantity and price, duplicate and conflicting IDs, amount mismatches and broker-code presence. BS conversion and authoritative broker mapping were outside the completed bulk checks.
- **P8 blocked.** The regenerated read-only readiness check remains 0/12. Eligible OHLCV and verified broker-identity coverage remain unmeasured. Training and backtest promotion remain blocked.

All classifications in this package are evidence assessments for review. Turnover
in the floorsheet ledgers is quantity times rate for accepted contract IDs.
Amounts differing by more than NPR 0.01 are counted separately. A numeric
broker identifier is a format observation. Historical identity requires an
effective-dated mapping. The contract-validation CSV summarizes row checks
per file without redistributing the underlying transactions.

Yearly coverage and evidence percentages are in annual_coverage_report.csv.
Canonical approval is 0% for each year. Across the full baseline 2,670 dates
have positive-trade evidence and 960 require further adjudication before
independent admission review can be completed. The original 72.4518% measures
the union of the original 229 response candidates and 2,401 archive paths.
