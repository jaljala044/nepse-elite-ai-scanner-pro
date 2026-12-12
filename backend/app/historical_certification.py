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


class HistoricalCertification(ReportModel):
    schema_version: Literal["nepse-historical-certification/1"]
    source: Provenance
    ledger_records: Annotated[int, Field(gt=0)]
    raw_ohlc_ledger_attested: Count
    volume_unverified: Count
    turnover: Turnover
    owner_dispositions: OwnerDispositions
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
