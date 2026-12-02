# P4.11.15 — Listing-Date Ceiling Analysis for Remaining 88 (2026-11-29)

Phase: lifecycle backlog item 1 — exhaustive check of whether the official
`listingDate` field can close the remaining 88 unverified symbols.
Branch `p4114/2024-post-boundary-lifecycle-cohort` (PR #469).

## Method

1. Enumerated `listingDate` for all 88 unverified symbols from the pinned
   classification capture.
2. Cross-checked every unverified symbol against the independent
   `Aabishkar2/nepse-data` archive (pinned ref `b5d75c08`, `data/company-wise/`
   CSVs reaching ~2009–2011) — 43 symbols present, 45 absent (404).
3. Tested `listingDate` uniqueness across all 281 securities to detect
   batch-migration defaults.

## Findings

### Batch-default listingDates (rejected as evidence)

35 listingDates are shared by multiple securities — migration/batch values,
not per-company listing dates. Pre-2012 examples: `1984-11-08` (BBC, NICL,
RBCL), `1986-11-05` (BNL, BNT), `1988-07-04` (HBL, SCB),
`2004-12-28` (BPCL, CBBL), `2003-03-21` (HDL, LICN). 11 unverified symbols
carry these → stay unverified.

### Artifact-window listingDates (rejected)

`2007-07-25..2007-07-30` weekend batch values (BFC, NICA, GMFIL, JFL) and
suspect late-2007 values — same migration window as the `tradingStartDate`
artifact → stay unverified.

### Unique listingDates, pre-2012 (44 symbols)

Unique per-security dates (NABIL 1985-11-24, CIT 1995-12-26, EBL
1995-04-03, etc.) — plausibly real listing dates. **Still not promoted**:
per P4.11.5 semantics, `listingDate` is the share-listing/IPO date
(typically 1–3 sessions *before* trading starts) and is explicitly "not a
first-trade proof". No archive reaches these dates to supply the trade
level.

### In-range conflicts (29 symbols)

Chukul/aabishkar2 volume predates or postdates `listingDate` by
months–years. aabishkar2 independently confirmed predecessor-lineage for
CZBIL, GBIME, JBBL, KBL (volume years before listingDate = ticker reuse).
→ stay unverified pending per-symbol lineage adjudication.

## aabishkar2 cross-check detail

- 43/88 unverified symbols present at pinned ref; first-positive-volume
  bars computed per symbol.
- Confirmed conflicts: CZBIL (−2756d), GBIME (−1764d), JBBL (−2437d),
  KBL (−2362d) — archive volume long before listingDate.
- Archive-start artifacts: CIT first bar 2011 vs listingDate 1995 —
  collection-start gap, not evidence.
- 4 weak near-matches (ADBL +31d, AHPC +8d, ALICL +58d, BPCL +23d) — gaps
  too large to distinguish scrape-start from trade-start; not promoted.

## Verdict

The 88 unverified symbols are at the **external evidence ceiling**:
official `listingDate` is not a first-trade proof, archive coverage ends
2012 (Chukul) / ~2011 (aabishkar2), and floorsheet archives reach only
2024+. First-trade verification for these requires dated NEPSE listing
notices or physical-era floorsheet records not available via current APIs.

Register state: **193 verified / 88 unverified (69%)** — up from 90/191
(32%) at the start of this backlog.
