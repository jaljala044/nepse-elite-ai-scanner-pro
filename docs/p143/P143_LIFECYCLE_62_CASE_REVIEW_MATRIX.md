# P143 — 62-case unverified lifecycle start review matrix

Date: 2026-11-30 · Scope: the 62 `unverified` rows in
`data/reference/nepse_equity_lifecycle_coverage_input_2026-11-26.csv` at PR #469
head `e86b94de5bdd0a3cc699914a9525faeabbd773cc` (reproduced: 281 rows, statuses
119 verified_primary_notice / 62 unverified / 59 verified_secondary_first_trade_archive_match
/ 41 verified_secondary_notice). `admitted=0` preserved; nothing promoted.

Per-case fields joined from the master-data first-trade sweep
(`Nepse-master-data/evidence/p131_lifecycle_first_trade_sweep_2026-11-30/symbol_level_first_trade_sweep.csv`,
commit lineage on `research/v301-master-admission`). "Agree n" = count of the
five pinned archives (chukul, menace, aabishkar2, kaggle_zeuton,
sharehub_monthly_ltp) agreeing on a first-positive date; 52/62 have zero
agreement. All cases remain `HOLD_LIFECYCLE_UNVERIFIED`.

## Cohort classification

| Tier | Count | Meaning | Missing authority |
|---|---|---|---|
| PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE | 27 | Earliest archive observation predates or equals archive boundary; archives cannot see the true first trade | NEPSE exchange listing/first-trade notice or pre-archive primary record |
| EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW | 25 | Independent archives show earlier positive volume than floorsheet first+ but disagree or are unresolved | Independent ruling on which observation is the first executed contract; exchange primary |
| LIFECYCLE_IDENTITY_BOUNDARY_REVIEW | 8 | Symbol/ticker identity boundary issues (mergers, renames) confound start attribution | Corporate-action registry + exchange notices |
| HISTORICAL_COVERAGE_INCOMPLETE_REVIEW | 2 | Coverage gaps prevent any first-trade determination | Additional archive coverage or exchange records |

## Prioritized evidence requests

1. **Exchange-primary listing/trading-commencement notices** for the 27
   pre-archive-boundary symbols (SBI, HBL, NABIL, SCB, NLICL etc. — mostly
   pre-2014 listings). Authority: NEPSE official notices / SEBON historical
   roster.
2. **Independent adjudication of earlier positive-volume observations** for the
   25-symbol cohort — resolve whether chukul/menace/srijan earlier dates are
   same-lineage duplicates or genuine earlier trades.
3. **Corporate-action identity rulings** for the 8 identity-boundary symbols
   (CZBIL, GBIME, JBBL, KBL, MNBBL, PCBL, SADBL, SANIMA).
4. **Coverage extension** for IGI and RBCL.

## Case matrix

| # | Symbol | Tier | Agree n | Agree sources | Earliest indep. first | Official listing | Exch. reported start | Floorsheet first+ | Contracts check |
|---|---|---|---|---|---|---|---|---|---|
| 1 | ADBL | EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW | 0 |  | 2010-09-02 | — | 2010-08-16 | 2014-05-06 | PASS |
| 2 | ALICL | PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE | 0 |  | 2010-05-12 | — | 2010-04-16 | 2014-05-05 | PASS |
| 3 | BBC | EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW | 0 |  | 1995-07-20 | — | 2007-07-26 | 2014-06-04 | PASS |
| 4 | BFC | EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW | 3 | chukul/menace/srijan | 2011-05-05 | — | 2007-07-29 | 2017-10-15 | PASS |
| 5 | BNL | EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW | 0 |  | 2011-04-19 | — | 2007-07-29 | 2014-08-26 | PASS |
| 6 | BNT | EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW | 0 |  | 2011-03-25 | — | 2007-07-29 | 2014-06-09 | PASS |
| 7 | BPCL | PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE | 0 |  | 2005-01-20 | — | 2007-07-26 | 2014-05-05 | PASS |
| 8 | CBBL | PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE | 0 |  | 2005-02-09 | — | 2007-07-26 | 2014-05-05 | PASS |
| 9 | CHCL | PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE | 0 |  | 2006-06-13 | — | 2007-07-26 | 2014-05-05 | PASS |
| 10 | CIT | EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW | 0 |  | 2011-04-06 | — | 2007-07-29 | 2014-05-06 | PASS |
| 11 | CORBL | PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE | 0 |  | 2011-08-17 | — | 2011-07-03 | 2014-05-05 | PASS |
| 12 | CZBIL | LIFECYCLE_IDENTITY_BOUNDARY_REVIEW | 0 |  | 2007-12-27 | — | 2017-01-10 | 2014-05-05 | PASS |
| 13 | DDBL | PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE | 0 |  | 2005-06-14 | — | 2007-07-26 | 2014-05-05 | PASS |
| 14 | EBL | PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE | 0 |  | 2011-03-20 | — | 2007-07-25 | 2014-05-05 | PASS |
| 15 | EDBL | PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE | 0 |  | 2007-12-04 | — | 2007-11-26 | 2014-05-05 | PASS |
| 16 | GBIME | LIFECYCLE_IDENTITY_BOUNDARY_REVIEW | 0 |  | 2012-09-09 | — | 2017-07-26 | 2014-05-05 | PASS |
| 17 | GBLBS | EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW | 4 | chukul/menace/sharehub_ltp/srijan | 2015-11-25 | — | 2015-11-23 | 2018-04-29 | PASS |
| 18 | GFCL | EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW | 0 |  | 2011-07-07 | — | 2007-07-29 | 2014-05-20 | PASS |
| 19 | GILB | EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW | 1 | srijan | 2015-12-22 | — | 2015-12-01 | 2018-02-08 | PASS |
| 20 | GMFIL | PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE | 0 |  | 2011-07-10 | — | 2007-07-30 | 2014-05-05 | PASS |
| 21 | HBL | PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE | 0 |  | 2011-03-20 | — | 2007-07-25 | 2014-05-05 | PASS |
| 22 | HDL | EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW | 0 |  | 2011-10-24 | — | 2007-07-29 | 2014-05-08 | PASS |
| 23 | HLBSL | EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW | 1 | srijan | 2015-11-26 | — | 2015-10-25 | 2023-07-23 | PASS |
| 24 | ICFC | EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW | 0 |  | 2011-03-20 | — | 2007-10-19 | 2014-05-06 | PASS |
| 25 | IGI | HISTORICAL_COVERAGE_INCOMPLETE_REVIEW | 4 | chukul/menace/sharehub_ltp/srijan | 2017-12-10 | — | 2007-07-29 | 2017-12-10 | PASS |
| 26 | JBBL | LIFECYCLE_IDENTITY_BOUNDARY_REVIEW | 0 |  | 2011-03-20 | — | 2017-11-24 | 2014-05-05 | PASS |
| 27 | JFL | EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW | 0 |  | 2011-04-05 | — | 2007-07-30 | 2014-05-06 | PASS |
| 28 | KBL | LIFECYCLE_IDENTITY_BOUNDARY_REVIEW | 0 |  | 2011-03-20 | — | 2017-09-06 | 2014-05-05 | PASS |
| 29 | LICN | PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE | 0 |  | 2011-03-20 | — | 2007-07-29 | 2014-05-05 | PASS |
| 30 | MBL | PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE | 0 |  | 2011-03-20 | — | 2007-07-25 | 2014-05-05 | PASS |
| 31 | MDB | PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE | 0 |  | 2011-04-04 | — | 2010-03-14 | 2014-05-05 | PASS |
| 32 | MNBBL | LIFECYCLE_IDENTITY_BOUNDARY_REVIEW | 0 |  | 2011-11-03 | — | 2015-09-22 | 2014-05-05 | PASS |
| 33 | NABBC | EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW | 2 | chukul/menace | 2011-04-07 | — | 2007-07-26 | 2020-12-03 | PASS |
| 34 | NABIL | PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE | 0 |  | 2011-03-20 | — | 2007-07-25 | 2014-05-05 | PASS |
| 35 | NFS | EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW | 0 |  | 2011-03-24 | — | 2007-07-29 | 2014-06-09 | PASS |
| 36 | NHPC | PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE | 0 |  | 2011-03-20 | — | 2007-07-26 | 2014-05-05 | PASS |
| 37 | NICA | PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE | 0 |  | 2013-07-14 | — | 2007-07-25 | 2014-05-05 | PASS |
| 38 | NICL | PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE | 0 |  | 2011-04-27 | — | 2007-07-29 | 2014-05-05 | PASS |
| 39 | NIL | EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW | 0 |  | 2011-03-25 | — | 2007-07-29 | 2014-06-02 | PASS |
| 40 | NLIC | EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW | 0 |  | 2011-03-25 | — | 2007-07-29 | 2014-05-06 | PASS |
| 41 | NLICL | PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE | 0 |  | 2011-03-25 | — | 2007-07-29 | 2014-05-05 | PASS |
| 42 | NLO | EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW | 0 |  | 2011-10-30 | 1986-12-14 | 2007-07-29 | 2015-01-05 | PASS |
| 43 | NMBMF | EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW | 1 | srijan | 2015-12-23 | — | 2015-11-22 | 2016-05-08 | PASS |
| 44 | NTC | PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE | 0 |  | 2011-03-20 | — | 2008-08-24 | 2014-05-05 | PASS |
| 45 | NUBL | PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE | 0 |  | 2011-04-06 | — | 2007-07-26 | 2014-05-05 | PASS |
| 46 | OHL | PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE | 0 |  | 2011-03-28 | — | 2007-07-25 | 2014-05-05 | PASS |
| 47 | PCBL | LIFECYCLE_IDENTITY_BOUNDARY_REVIEW | 0 |  | 2011-03-20 | — | 2017-07-07 | 2014-05-05 | PASS |
| 48 | PFL | EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW | 0 |  | 2011-05-25 | — | 2007-07-29 | 2014-05-06 | PASS |
| 49 | PROFL | EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW | 0 |  | 2011-05-11 | — | 2009-03-01 | 2014-06-03 | PASS |
| 50 | RBCL | HISTORICAL_COVERAGE_INCOMPLETE_REVIEW | 2 | srijan/zeuton | 2015-06-22 | — | 2007-07-29 | 2015-06-22 | PASS |
| 51 | RLFL | EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW | 3 | chukul/menace/sharehub_ltp | 2014-08-28 | — | 2013-11-15 | 2014-09-01 | PASS |
| 52 | SADBL | LIFECYCLE_IDENTITY_BOUNDARY_REVIEW | 0 |  | 2011-11-16 | — | 2017-07-26 | 2014-09-07 | PASS |
| 53 | SANIMA | LIFECYCLE_IDENTITY_BOUNDARY_REVIEW | 0 |  | 2012-02-27 | — | 2017-02-07 | 2014-05-05 | PASS |
| 54 | SBI | PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE | 0 |  | 2011-03-20 | — | 2007-07-25 | 2014-05-05 | PASS |
| 55 | SCB | PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE | 0 |  | 2011-03-20 | — | 2007-07-25 | 2014-05-05 | PASS |
| 56 | SHL | PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE | 0 |  | 2011-03-24 | — | 2007-07-25 | 2014-05-05 | PASS |
| 57 | SICL | PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE | 0 |  | 2011-03-25 | — | 2007-07-29 | 2014-05-05 | PASS |
| 58 | STC | EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW | 0 |  | 2012-02-01 | — | 2007-07-26 | 2014-07-13 | PASS |
| 59 | SWBBL | PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE | 0 |  | 2011-03-24 | — | 2007-08-17 | 2014-05-05 | PASS |
| 60 | TRH | PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE | 0 |  | 2011-03-28 | — | 2007-07-25 | 2014-05-05 | PASS |
| 61 | UNL | EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW | 0 |  | 2011-03-28 | — | 2007-07-29 | 2014-05-06 | PASS |
| 62 | USLB | EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW | 3 | chukul/menace/sharehub_ltp | 2020-08-30 | — | 2018-03-06 | 2020-08-31 | PASS |


## Regression note

No new reproducible defect was found in this pass; the existing
`test_validate_equity_lifecycle_input.py` dynamic-selection fix (`0e8aaee0` on
the #469 branch, merged forward in `e86b94de`) remains the covering regression
test. Lifecycle events CSV keeps listing date, trading-start reference, first
positive-volume bar and first executed contract as distinct event types.
