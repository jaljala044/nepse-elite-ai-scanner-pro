## December 1, 2026 P165 identity recovery & admission readiness checkpoint

`agent3/p165-identity-recovery` head `25b0f6bc28b34fb2665f7bcde2cd1887c8f82be4` (draft PR jaljala044/Nepse-master-data#43, stacked on P164 `dec0762b`; CI run 46740268905 **success** on exact head):

- **T01/T02 recovered facts:** ALICL listing_on_nepse 2067/01/03 BS -> 2010-04-16 AD (**verified** vs NEPSE classification listingDate+tradingStartDate); ALICL share_trading_commencement 2067/01/29 -> 2010-05-12 (**unverified** — NEPSE shows 2010-04-16, discrepancy preserved); HBL successor_share_listing (erstwhile Civil Bank) 2079/11/25 -> 2023-03-09 (no independent corroboration; kept distinct from HBL listingDate 1988-07-04). BS->AD via `nepali-datetime==1.0.8.5` calendar tables + epoch anchor validation; no estimates; new CI dep added.
- **T03 unresolved listings:** BPCL/CBBL listing 2004-12-28, trading 2007-07-26; MNBBL 2015-09-22; SADBL 2017-07-26 — from pinned NEPSE classification capture, staged `candidate_requires_dedicated_circular`. Dedicated circulars still blocked (NEPSE OAuth / CDSC shallow).
- **T04 ISIN:** all 27 symbols' ISINs pass ISO 6166 format + Luhn check digit; master == classification byte-identical; **zero ISIN effective dates in any source** (`not_present_in_sources`); historical continuity unproven.
- **T05 OCR:** Vision OCR 200/300dpi on OHL x2 + EDBL originals — still garbled, `recovered_facts=0`.
- **T06/T07/T08:** 33 staged schema rows (existing master schema, canonical CSV untouched); **30 hash-bound admission requests** all PENDING_INDEPENDENT_REVIEW (`verify_request_integrity` fails closed on missing provenance/hash mismatch/bad check digit); readiness scopes unresolved identities to affected securities only; Agent-2 consumption note issued.
- **Tests:** 13 P165 regressions; full discovery **626 OK**; `py_compile` clean. `admitted_records=0`; unmerged.

