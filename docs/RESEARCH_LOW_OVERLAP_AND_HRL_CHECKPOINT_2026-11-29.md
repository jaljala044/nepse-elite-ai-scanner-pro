# Research checkpoint — 2026-11-29

## Actual archive inspection
26 History Starter equity CSV files retrieved, with blob IDs recorded in the three batch CSVs under data/reference. 5311 rows inspected; 0 invalid numeric/OHLC geometry or volume rows, 0 duplicate dates, 0 out-of-order dates and 1224 equal adjacent payload flags. The checks do not certify date syntax, lifecycle, source rights, finality, or completeness. Equal payloads are flags only. The remaining 255 symbols and SMC archive are not newly audited in this batch.

## HRL 2026-11-19
History Starter blob 2c7318c47591d193d5f0fb83301cd26b28b984a0 and retained ShareSansar CSV blob 79fbb09935a1b704a3e247a06c1c2ed55220dcba report O/H/L/C/V 483/488/480/483.90/49184. Retained transaction-derived CSV blob 231e3cf047df1e7ac0c070baf917aa1b98b3961f reports low 469 with matching close and volume; trade-type explanation not established. Earlier pinned SMC and SocrateAI values differ in volume and/or close. See docs/issue4/HRL_2026-11-19_adjudication.md. The 483.90 value is the Starter close, not its low. Preserve the project-owner assertion separately. Candidate only; no independent lineage confirmation or owner signoff inferred.

## Disposition
No new scanner, backtest, training or production admission. Existing quarantine and release controls unchanged. Next: classify adjacent repeats against session/floorsheet evidence; verify lifecycle and permissions, and examine transaction type for HRL. No raw modifications.
