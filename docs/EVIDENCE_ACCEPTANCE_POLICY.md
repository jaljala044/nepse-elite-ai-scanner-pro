# Evidence acceptance and source-discovery policy

Effective: 2026-11-29
Authority: project-owner instruction recorded in the project conversation.
Scope: every agent, contributor, automated workflow, data pipeline, research module,
review, documentation change and deployment decision in this repository.

## Governing rule

**NO EVIDENCE — NO CHANGE.** Do not change code, data, configuration, documentation,
classification, a signal, a score, a security master, a historical record or a project
status claim unless the proposed change is supported by traceable evidence. When the
evidence is missing, inaccessible, incomplete, contradictory or insufficient for the
specific claim, stop that change and record the blocker. Do not fill gaps with guesses.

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
- User-supplied documents, files or records where provenance and integrity can be checked.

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
silently generalize that threshold to unrelated claims, and do not waive it where it
does apply. For high-impact, disputed or manipulation/ownership claims, require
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
- UNVERIFIABLE: source/provenance cannot be established; reject it for decision use.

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

## Owner-designated external archive and download location (2026-12-18)

For all NEPSE agents and operators on the owner's Mac, the single destination
for newly downloaded project evidence and other downloaded project files
(archives, raw source exports, PDFs, CSV/JSON, screenshots, reports and handoff
packages) is:

```bash
export NEPSE_EVIDENCE_DIR="/Volumes/Untitled 2/Evidence proof /Desktop/"
test -d "$NEPSE_EVIDENCE_DIR" && test -w "$NEPSE_EVIDENCE_DIR"
```

The directory component `Evidence proof ` ends with one literal space.
Always quote the path. The owner relocated the existing Desktop evidence
packages here and reported nine archive integrity checks passing on 2026-12-18.
Use this archive first; do not recollect, move or copy existing files just
because their old Desktop path is absent.

- Select this directory as the browser download destination (or use an explicit
  output directory in CLI downloads) **before** collecting project files.
  Do not use `~/Desktop`, `~/Downloads` or a repository as an archival destination.
- Verify the mounted directory exists and is writable before downloading. If not,
  stop that acquisition and request access to the designated directory; do not
  create a similarly named fallback or silently save project downloads elsewhere.
- Preserve raw bytes, publisher/source, retrieval timestamp, filename, size and
  SHA-256. Check existing hashes before collecting duplicates; never silently
  overwrite an original or conflicting version.
- External/hosted agents must not pretend the Mac volume is mounted. For approved
  transient CI/test staging, use only authorized private storage and existing
  manifest-bound inputs; the owner archive remains the final destination for new
  downloadable project artifacts. Do not publish private evidence, secrets or
  raw restricted payloads to GitHub. Keep runtime caches, source checkouts,
  dependencies and existing required test-staging layouts separate from archival
  downloads. Do not relocate canonical databases or rewrite pinned manifests.
- Archive integrity is not source certification or permission to admit records.
  Existing qualification, independent review and release gates remain unchanged.
  Production HOLD; AI/BUY disabled; canonical admissions zero unless separately
  authorized under the existing release policy.

For command-line downloads, use the shared master-data helper documented in [the owner archive policy PR](https://github.com/jaljala044/Nepse-master-data/pull/155). Do not duplicate download implementations in the application repository. Browser downloads require explicit destination selection.

## Change log

- 2026-11-29: Project owner clarified that evidence may come from any credible source;
  named NEPSE, Chukul, ShareHub, ShareSansar and NEPSE Alpha sources are examples,
  not an exhaustive allowlist. Applied the open-source, claim-specific rule.

- 2026-12-18: Owner designated the mounted external evidence/download archive.
