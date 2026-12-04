# P-market.1 — Sector Membership Coverage via Official Company List (2026-11-29)

Priority-queue item 7 (P2 market/broker intelligence): validate actual sector
coverage before promotion. Branch `p4114/2024-post-boundary-lifecycle-cohort`
(PR #469).

## Gap found

`sector_strength_features` / `market_sector_participation_features` require a
`sector_membership` map, but **no sector dataset existed in the repo** — the
NEPSE `security/classification` endpoint (281 records) has no sector field.

## Discovery

`GET /api/nots/company/list` returns 652 company records, **all with
`sectorName`** — the only official sector-membership field across probed
endpoints.

## Capture

- `backend/capture_nepse_company_list.py` (raw bytes + SHA256 preserved)
- `data/evidence/raw/nepse/company/list…` →
  `data/evidence/raw/nepse/company-list/2026-11-29/`
  - 196,205 bytes, SHA256 `0d353d75…fcb28`, HTTP 200, origin verified,
    retrieved 2026-11-29T03:05:53Z

## Coverage result

All **281/281** lifecycle equity symbols matched a company record with
`sectorName` — zero missing, zero ambiguous duplicates.

| Sector | Symbols |
|---|---|
| Hydro Power | 112 |
| Microfinance | 49 |
| Commercial Banks | 19 |
| Manufacturing And Processing | 18 |
| Development Banks | 16 |
| Life Insurance | 14 |
| Finance | 14 |
| Non Life Insurance | 13 |
| Others | 9 |
| Hotels And Tourism | 8 |
| Investment | 7 |
| Tradings | 2 |

Distribution is consistent with NEPSE's known sector composition.

## Artifact

`data/reference/nepse_sector_membership_candidates_2026-11-29.csv` — 281 rows
(`symbol, security_id, sector_name, company_id, company_status,
instrument_type`) all marked `candidate_unverified`: point-in-time official
membership only; **historical sector validity intervals are not established**
(a symbol's sector could have changed; the list is current-state).

## Guardrails

- `promotion_allowed: false` in capture report.
- Candidate status — usable as review input to sector features, not as
  verified point-in-time membership for historical dates.
- Non-equity company records (652 total vs 281 equity) not yet triaged —
  debentures/funds/promoter shares may need separate handling.

## Remaining item-7 work

- Broker coverage validation (`analyze_floorsheet_broker_code_coverage`,
  `report_broker_identity_coverage`) against actual floorsheet archives.
- Breadth validation: denominator checks against verified-open calendar.
- Dated sector-membership history (NEPSE sector reclassifications) if
  point-in-time accuracy is required.
