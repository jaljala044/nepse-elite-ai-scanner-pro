# Evidence acceptance and source-discovery policy

Effective: 2026-12-17
Authority: project-owner instruction recorded in the project conversation.
Scope: every agent, contributor, automated workflow, data pipeline, research module,
review, documentation change and deployment decision in this repository.

## Governing rule

**NO EVIDENCE — NO CHANGE.** Do not change code, data, configuration, documentation,
classification, a signal, a score, a security master, a historical record or a project
status claim unless the proposed change is supported by traceable evidence. When the
evidence is missing, inaccessible, incomplete, contradictory or insufficient for the
specific claim, stop that change and record the blocker. Do not fill gaps with guesses.

## Owner-provided data and instrument identity — controlling amendment

The project owner designates all previously and subsequently supplied project data as original owner-provided input. Accept these inputs without demanding original upstream files, additional proof of origin, or repeated submission solely because automated provenance identification fails. Record owner declaration separately from independent verification; do not mislabel owner-provided data as an exchange attestation.

Official NEPSE identity evidence is optional, not a mandatory admission or processing prerequisite. Resolve security identifiers, symbols, instrument types and effective dates from available owner-provided datasets or credible alternative sources. Absence of official NEPSE documentation alone is not grounds to block the work.

This amendment supersedes conflicting source-origin and mandatory official-NEPSE identity requirements in earlier project policies and task registers. Existing data may be processed and validated immediately. Retain checks for actual availability, schema, identity ambiguity, conflicting values, chronology, duplicates, point-in-time correctness and applicable rights. Do not invent missing values or claim that inaccessible bytes were inspected. Independent review and other production authorization gates remain unchanged.

## Open source discovery (not a closed allowlist)

Evidence may be discovered anywhere. The source register and examples in this repository
are starting points, not an exhaustive whitelist or a restriction on acceptable sources.
Search beyond named providers whenever another source can materially establish or
corroborate the fact.

Potential sources include, but are not limited to:
- Primary exchange, depository, regulator, government, court and issuer publications;
- NEPSE notices, market data and trading records, and CDSC records;
- Provider platforms and exports such as Chukul, ShareHub Nepal, ShareSansar,
  NEPSE Alpha, Merolagani, ChartNepali and other market-data services;
- Broker statements, authenticated broker exports, floorsheets and transaction records;
- Public datasets, source-code repositories, archived pages, research publications,
  academic work and other independently inspectable records;
- Owner-supplied documents, files or records accepted under the controlling amendment above.

These are examples, not endorsements. A named source is not automatically approved,
and an unfamiliar source is not automatically rejected. Assess each item for the claim
it is being used to support. Do not describe a third-party record as an official NEPSE
record merely because it contains NEPSE-related data.

## Claim-specific evidence assessment

For each material evidence item, record as applicable:
1. Claim and exact fields/events the evidence supports; do not overextend its meaning.
2. Publisher/provider, original URL or artifact location, and source type.
3. Publication/effective timestamp, retrieval timestamp in UTC, and relevant market session.
4. Raw response/file or stable excerpt, content type/schema, query or capture method,
   and SHA-256 when a raw artifact is available.
5. Source lineage and upstream dependencies; multiple mirrors of one upstream feed
   are not independent corroboration.
6. Completeness, pagination, row counts, stable identifiers, duplicate checks,
   schema/version and reproducibility.
7. Validation performed, discrepancies, limitations and rights/access conditions.
8. Evidence classification, confidence and reviewer/approval status.

Use the strongest available evidence for the claim. Primary evidence is preferred for
claims within the publisher's authority, but credible secondary or tertiary evidence may
be accepted when primary evidence is unavailable, incomplete or not designed to attest
that fact. Preserve its actual source tier and limitations. Do not downgrade useful
evidence solely because it is not on the current source register.

Corroboration is claim-dependent. Apply any stricter domain-specific rule already
specified by an approved project policy (for example, the matching lineage-independent
two-source rule for COMPLETE_EVIDENCED historical chart/floorsheet records). Do not
silently generalize that threshold to unrelated claims, and apply it where it does apply, subject to the controlling owner-data amendment. For high-impact, disputed or manipulation/ownership claims, require
independent corroboration appropriate to the claim; a broker execution code alone
does not establish beneficial ownership or intent.

## Evidence classes and handling

- VERIFIED_PRIMARY: authenticated/traceable primary record that directly supports
  the stated claim and passes applicable validation.
- CORROBORATED_SECONDARY: independent secondary sources agree on the relevant fields;
  retain the secondary classification and provenance.
- SINGLE_SOURCE_SECONDARY: credible, traceable single-source evidence; may support
  limited descriptive use with explicit LOW/MEDIUM confidence as warranted, but not
  a claim requiring independent corroboration.
- INFERRED_OR_MODEL_INTERPRETATION: derived analysis or interpretation, explicitly
  separated from source facts and reproducible from cited inputs.
- CONFLICTED_OR_INCOMPLETE: evidence disagrees, is partial, or cannot be validated;
  quarantine the affected field/record and block dependent promotion.
- OWNER_PROVIDED: data supplied and designated original by the project owner; eligible for validation without additional original-source documentation. Record independent verification status separately.
- UNVERIFIABLE: material factual claims cannot be validated from available inputs; withhold the affected claim, not unrelated work.

A source's authority, evidence tier, data quality, source rights and permission to
redistribute are separate dimensions. Evidence can be factually useful without granting
permission to scrape, store, expose or redistribute it. Use only authorized access
methods; never bypass authentication, paywalls, rate limits or provider controls.
Do not commit secrets or redistribute raw payloads without evidenced rights.

## Market-data and NEPSE-specific controls

- Keep source session/effective time separate from retrieval time. Enforce point-in-time
  availability and prevent look-ahead bias.
- Preserve raw observations; do not silently overwrite, interpolate, adjust or delete
  conflicting prices, OHLCV, floorsheet rows or corporate-action records.
- Validate symbol/security identity, lifecycle, session calendar, timezone, duplicates,
  OHLC bounds, volume, turnover/arithmetic, pagination and coverage as relevant.
- Treat third-party snapshots and unofficial APIs as third-party records, not exchange
  attestations. A security-level listing/trading-start reference does not by itself prove
  the first executed trade.
- Treat broker IDs as execution-channel identifiers, not beneficial-owner identity.
  Do not allege manipulation, circular trading, cornering or pump-and-dump without
  independent, claim-specific evidence.
- Unverified, stale, partial or conflicted records remain quarantined and cannot feed
  production signals, rankings, scores or backtests unless an approved policy explicitly
  permits a bounded research-only use with visible limitations.
- Never fabricate prices, volume, dates, trades, ownership, signals, probabilities,
  backtest outcomes, CI results, approvals or completion status.

## Change and approval workflow

Before a change:
1. State the exact claim or defect and the proposed change.
2. Link the evidence and show why it supports that exact change.
3. Run the relevant integrity checks and record results without overstating them.
4. Preserve source artifacts, hashes, prior values and audit history where applicable.
5. Keep unresolved conflicts and missing evidence explicit; fail closed for dependent
   production use.
6. Obtain independent review for material/high-risk changes and follow branch protection.
   An agent's own implementation or a passing CI run is not independent approval.

If evidence does not support the change, make no change. A documentation-only clarification
may describe a known limitation, but must not imply that a data fact has been verified.

## Agent and automation obligations

Every agent must read and follow this policy before repository work. Root `AGENTS.md`
and `.github/copilot-instructions.md` point here. Workflows and scripts must preserve
the same evidence gates; they must not turn a source allowlist into a hard boundary or
promote records merely because they came from a familiar provider.

This repository policy instructs agents and CI that consume it. It does not, by itself,
prove that every external agent, account-level integration or unconfigured third-party
automation has loaded or obeyed it. Enforce those boundaries with repository access,
branch protection, required checks and review configuration where available; verify
those settings rather than assuming them.

## Change log

- 2026-11-29: Project owner clarified that evidence may come from any credible source;
  named NEPSE, Chukul, ShareHub, ShareSansar and NEPSE Alpha sources are examples,
  not an exhaustive allowlist. Applied the open-source, claim-specific rule.

- 2026-12-17: Owner removed mandatory original-source resubmission and official NEPSE identity documentation requirements. Owner-provided data is accepted for validation; alternative identity sources are permitted. Integrity and independent production acceptance remain distinct.
