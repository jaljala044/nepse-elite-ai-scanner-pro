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
python3 - <<'PY'
import os
from pathlib import Path
v = Path("/Volumes/Untitled 2")
p = Path(os.environ["NEPSE_EVIDENCE_DIR"])
assert os.path.ismount(v) and v.resolve(strict=True) == v
assert p.resolve(strict=True) == p and p.is_dir() and os.access(p, os.W_OK)
assert p.stat().st_dev == v.stat().st_dev
PY
```

The directory component `Evidence proof ` ends with one literal space.
Always quote the path. The owner relocated the existing Desktop evidence
packages here and reported nine archive integrity checks passing on 2026-12-18.
Use this archive first; do not recollect, move or copy existing files just
because their old Desktop path is absent.

- Select this directory as the browser download destination (or use an explicit
  output directory in CLI downloads) **before** collecting project files.
  Do not use `~/Desktop`, `~/Downloads` or a repository as an archival destination.
- Preserve raw bytes, publisher/source, retrieval timestamp, filename, size and
  SHA-256. Check existing hashes before collecting duplicates; never silently
  overwrite an original or conflicting version.
- Mac operators: before each browser or CLI acquisition, verify the designated
  volume is actually mounted (not merely a writable directory), and verify
  the archive is on that volume. The shared helper enforces this for HTTPS
  downloads. If unavailable, stop that Mac acquisition; no fallback.
- Hosted jobs: new ad-hoc evidence acquisition must wait for an approved
  owner-archive handoff; a hosted runner must not claim the Mac volume is
  mounted. Existing manifest-bound CI/test staging remains permitted.
  Existing separately authorized public-source automated capture workflows
  may continue their established, rights-approved public evidence publication
  paths; this is not permission to publish private/restricted raw evidence,
  expand collection, or create a new archival destination. For example,
  `capture-nepse-daily-security-prices.yml` retains its existing public
  capture contract only where redistribution rights have already been
  established. Otherwise stop the acquisition/publication. Do not change
  independently owned capture workflows under this documentation change.
- Keep runtime caches, source repositories, dependencies and existing test staging
  separate from archival downloads; do not relocate canonical databases or rewrite pinned manifests.
- Archive integrity is not source certification or permission to admit records.
  Existing qualification, independent review and release gates remain unchanged.
  Production HOLD; AI/BUY disabled; canonical admissions zero unless separately
  authorized under the existing release policy.

For authorized HTTPS downloads, the shared helper is in master-data
[PR #155](https://github.com/jaljala044/Nepse-master-data/pull/155),
at `tools/nepse-download.sh`. It is pending merge; until then, use the exact
reviewed branch revision only if authorized, or explicitly select the archive in
the browser Save dialog. After merge the command from the master-data checkout is
`bash tools/nepse-download.sh HTTPS_URL FILENAME`. Do not duplicate the helper
in the application repository.

For the existing Kaggle floorsheet acquisition, first search for an already
downloaded ZIP in the owner archive. Stage an existing authorized ZIP without
network access:

```bash
python3 backend/ingest_kaggle_floorsheet.py --archive "$NEPSE_EVIDENCE_DIR/existing.zip"
```

Only when no existing copy is available, use the authorized Kaggle CLI workflow:

```bash
python3 backend/ingest_kaggle_floorsheet.py --confirm-download
```

The importer checks the physical owner mount and downloads into a dedicated
new directory under the owner archive, refuses a repeat when that directory
already exists, and then extracts to the established repository staging layout.
If an interrupted acquisition leaves a directory, inspect it before any retry;
do not overwrite it. The original ZIP remains outside Git. Existing private
manifest-bound ZIPs can be staged with `--archive` on authorized hosted agents.
No new hosted Kaggle download is permitted by this rule.

## Change log

- 2026-11-29: Project owner clarified that evidence may come from any credible source;
  named NEPSE, Chukul, ShareHub, ShareSansar and NEPSE Alpha sources are examples,
  not an exhaustive allowlist. Applied the open-source, claim-specific rule.

- 2026-12-18: Owner designated the mounted external evidence/download archive.
