"""Read-only projection of a pinned master-data diagnostic."""

from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

REPORT_PATH = Path(__file__).with_name("historical_certification_snapshot.json")
Count = Annotated[int, Field(ge=0)]
SHA = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}$")]
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class ReportModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Provenance(ReportModel):
    repository: Literal["jaljala044/Nepse-master-data"]
    commit: SHA
    workflow_checkout_commit: SHA
    workflow_run: Annotated[int, Field(gt=0)]
    artifact_id: Annotated[int, Field(gt=0)]
    artifact_sha256: Digest
    summary_sha256: Digest
    record_csv_sha256: Digest
    diagnostic_run_id: Digest


class Turnover(ReportModel):
    floorsheet_corroborated: Count
    official_corroborated: Count
    matched_lineage_pending: Count
    conflicts: Count
    rounding_variances: Count
    unverified: Count


class OwnerDispositions(ReportModel):
    input_sha256: Digest
    supplied_pending: Count
    repeat_holds: Count
    conflict_holds: Count
    no_trade_holds: Count

    def record_count(self) -> int:
        return self.supplied_pending + self.repeat_holds + self.conflict_holds + self.no_trade_holds


class CollectionUpdate(ReportModel):
    """Administrative closure, separate from independently certified coverage."""
    source_commit: SHA
    phase7_reported_candidates: Count
    original_source_turnover: Count
    closed_previously_uncovered: Count
    collection: Literal["CLOSED"]
    owner_review: Literal["CLOSED"]
    technical_certification: Literal["PENDING"]
    # Phase 7 physical counts are owner-reported, not the hosted diagnostic.
    evidence_level: Literal["OWNER_REPORTED_PHASE7_PLUS_GITHUB_CLOSURE"]


class PhysicalT04(ReportModel):
    evidence_level: Literal["MACBOOK_REPORTED_CHECKSUM_PASS"]
    snapshot_csv_sha256: Digest
    triage_csv_sha256: Digest
    source_present: Count
    candidate_present: Count
    missing: Count
    owner_collection_closed_keys: Count
    distinct_amount_conflicts: Count
    baseline_multi_source: Count
    rounding: Count
    floorsheet: Count
    owner_closed_segment: Count
    review_flags: Count
    newly_certified: Literal[0]
    technical_certification: Literal["PENDING"]


class OwnerPolicyReview(ReportModel):
    """Dated PR-reported reconciliation, not a certified producer snapshot."""
    evidence_level: Literal["DRAFT_PR_REPORTED_RECONCILIATION"]
    restricted_commit: SHA
    restricted_run: Annotated[int, Field(gt=0)]
    restricted_ci: Literal["PASS"]
    policy_commit: SHA
    policy_run: Annotated[int, Field(gt=0)]
    policy_ci: Literal["FAILED"]
    review_records: Count
    restricted_turnover: Count
    chukul_selected: Count
    unresolved_retained: Count
    prior_preserved: Count
    specific_approvals: Count
    exact_key_matches: Count
    identity_holds: Count
    later_closure_files_unavailable: Literal[True]
    approval_artifact_integrity: Literal["FAILED"]
    independently_certified: Literal[0]
    admitted: Literal[0]

    @model_validator(mode="after")
    def partition(self):
        if (self.restricted_turnover + self.chukul_selected +
                self.unresolved_retained + self.prior_preserved != self.review_records):
            raise ValueError("Owner policy counts do not partition the review register")
        if (self.exact_key_matches + self.identity_holds != self.specific_approvals
                or self.specific_approvals > self.chukul_selected):
            raise ValueError("Specific approvals must be a subset of Chukul selections")
        return self


class HistoricalCertification(ReportModel):
    schema_version: Literal["nepse-historical-certification/1"]
    source: Provenance
    ledger_records: Annotated[int, Field(gt=0)]
    raw_ohlc_ledger_attested: Count
    volume_unverified: Count
    turnover: Turnover
    owner_dispositions: OwnerDispositions
    collection_update: CollectionUpdate | None = None
    physical_t04: PhysicalT04 | None = None
    owner_policy_review: OwnerPolicyReview | None = None
    owner_verified: None
    independent_provider_verified: None
    ca_unverified: Count
    pit_unverified: Count
    adjusted_series_unverified: Count
    production_eligible_records: Count
    blocked_records: Count
    admitted_records: Count
    production: Literal["HOLD"]
    production_ai: Literal["DISABLED"]
    production_buy: Literal["DISABLED"]

    @model_validator(mode="after")
    def reconcile(self):
        if self.collection_update:
            update = self.collection_update
            if (update.original_source_turnover + update.phase7_reported_candidates
                    + update.closed_previously_uncovered != self.ledger_records):
                raise ValueError("Collection update does not reconcile with ledger")
        if self.physical_t04:
            t = self.physical_t04
            if t.source_present + t.candidate_present + t.missing != self.ledger_records:
                raise ValueError("Physical T04 coverage does not reconcile")
            if (t.distinct_amount_conflicts + t.baseline_multi_source + t.rounding
                    + t.floorsheet + t.owner_closed_segment != t.review_flags
                    or t.review_flags > self.ledger_records
                    or t.owner_collection_closed_keys > self.ledger_records):
                raise ValueError("Physical T04 triage does not reconcile")
        if self.owner_policy_review:
            if (not self.physical_t04 or self.owner_policy_review.review_records
                    != self.physical_t04.review_flags):
                raise ValueError("Owner policy denominator does not match T04 review")
        if sum(self.turnover.model_dump().values()) != self.ledger_records:
            raise ValueError("Turnover buckets do not partition the ledger")
        if any(count > self.ledger_records for count in (
            self.raw_ohlc_ledger_attested, self.volume_unverified,
            self.ca_unverified, self.pit_unverified, self.adjusted_series_unverified,
            self.owner_dispositions.record_count(),
        )):
            raise ValueError("Evidence count exceeds ledger records")
        if self.blocked_records != self.ledger_records or (
            self.production_eligible_records or self.admitted_records
        ):
            raise ValueError("Snapshot must preserve the diagnostic release hold")
        return self


def load_historical_certification(path: Path) -> HistoricalCertification:
    return HistoricalCertification.model_validate_json(path.read_bytes())
