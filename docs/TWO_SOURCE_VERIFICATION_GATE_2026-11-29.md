# Two-source verification gate — 2026-11-29

Purpose: enforce the project rule that no OHLCV value, lifecycle date, or admission decision is accepted from a single source. This gate sits upstream of canonical promotion, training, scanner eligibility, and the master-data release gate.

## Rule

A record may be marked `resolved` / `verified` only when at least **two independent observations** agree, and at least one is exchange-origin (NEPSE/CDSC) or an authoritative primary notice. Secondary mirrors (SocrateAI, ShareHub, Chukul, ShareSansar, srijankarki07) are corroboration only — they never override exchange-origin evidence and never repair raw rows by themselves.

## Current enforcement mapping

| Decision class | Two-source status | Canonical promotion |
|---|---|---|
| HRL 2026-11-19 low = 480.00 | NEPSE primary + History Starter/source B + Chukul/ShareSansar corroboration | false (`HOLD_FIELD_EVIDENCE_ONLY`) |
| API / RHGCL 2026-11-19 | NEPSE field-scoped capture; `open` omitted, not inferred | false |
| Five 2025-07-28 conflicts | User-authoritative PDF (ShareHub daily + floorsheet totals) | false |
| 1,331 invalid OHLC rows | Single-source (SMC) arithmetic failures; external corroboration does not validate geometry | quarantined |
| 3,121 gap keys | Both-source or single-source gaps; unresolved no-trade/missing/lifecycle | false |
| Lifecycle start dates | Primary notice or secondary+archive match required; `listingDate` alone is not proof | register only |

## Blocked until gate passes

- SAIL 2025-11-23: needs the complete NEPSE floorsheet (exchange-origin) in addition to the secondary start notice.
- 81 unverified lifecycle equities: need primary debut/commencement notices or exchange-origin first-trade evidence.
- Pre-2012 session calendar: needs exchange-origin or certified index evidence (HF `urekmazino69` indices are candidate corroboration, not exchange truth).
- Master-data admission: `admitted=0` until human-signed `release_gate_approval.json`.

## Non-goals

This gate does not modify raw sources, repair OHLC geometry, infer omitted fields, or promote any record. It only classifies whether existing evidence is sufficient for the next review step.
