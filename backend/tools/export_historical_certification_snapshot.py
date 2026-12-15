"""Project the qualified master-data GitHub Actions artifact into dashboard counts."""

import argparse
import csv
import hashlib
import io
import json
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.historical_certification import HistoricalCertification

SOURCE = {
    "repository": "jaljala044/Nepse-master-data",
    "commit": "446a7772d231036852cb4bca6d9293038a622f70",
    "workflow_checkout_commit": "f2e14c0f4fdaa0b1209d830734bbc02fc319b64b",
    "workflow_run": 48865074122,
    "artifact_id": 16563753481,
    "artifact_sha256": "0626ae2e7a660ae0cb5c28d988281e9b64eac33ebecc631c446867abb86c8fb3",
}
TURNOVER_FIELDS = {
    "PINNED_FLOORSHEET_CORROBORATION": "floorsheet_corroborated",
    "PINNED_OFFICIAL_CORROBORATION": "official_corroborated",
    "MATCHED_LINEAGE_UNVERIFIED": "matched_lineage_pending",
    "CONFLICT_HOLD": "conflicts",
    "ROUNDING_VARIANCE_HOLD": "rounding_variances",
    "UNVERIFIED": "unverified",
}


OWNER_INPUT_SHA256 = "aff75654434bffb2bf4cde44b581d48f52d86a70665c056a274c171a64c5b821"
OWNER_FIELDS = {
    "OWNER_SUPPLIED_PENDING_VERIFICATION": "supplied_pending",
    "OWNER_REPEAT_REVIEW_HOLD": "repeat_holds",
    "OWNER_CONFLICT_HOLD": "conflict_holds",
    "OWNER_NO_TRADE_ASSERTION_HOLD": "no_trade_holds",
}


def owner_dispositions(summary, owner_rows):
    reported = {}
    for row in summary["owner_reconciliation_records"]:
        key = (row["symbol"], row["matched_security_id"], row["trade_date"])
        if (
            key in reported or row["identity_match"] != "UNIQUE_SYMBOL_DATE_REVIEW_ONLY"
            or row["recovery_status"] != "CLOSED_OWNER_SUPPLIED"
            or row["certification_status"] != "INDEPENDENT_VERIFICATION_PENDING"
            or row["admission_status"] != "NOT_ADMITTED"
            or row["admission_authorized"] is not False or row["scanner_hold"] != "YES"
        ):
            raise ValueError("Owner disposition must remain on independent review hold")
        reported[key] = (row["owner_value_status"], row["owner_turnover_npr"], row["evidence_id"])

    counts = Counter(status for status, _, _ in owner_rows.values())
    if (
        owner_rows != reported or len(owner_rows) != summary["owner_rows"]
        or counts != summary["owner_status_counts"] or counts.keys() - OWNER_FIELDS.keys()
        or summary["input_sha256"]["owner_evidence"] != OWNER_INPUT_SHA256
        or sum(Decimal(amount) for _, amount, _ in owner_rows.values())
        != Decimal(summary["owner_turnover_total_npr"])
    ):
        raise ValueError("Owner disposition rows and producer summary do not reconcile")
    return {"input_sha256": OWNER_INPUT_SHA256, **{
        field: counts[status] for status, field in OWNER_FIELDS.items()
    }}


def project(artifact: Path) -> HistoricalCertification:
    with artifact.open("rb") as archive:
        if hashlib.file_digest(archive, "sha256").hexdigest() != SOURCE["artifact_sha256"]:
            raise ValueError("Archive SHA-256 does not match the qualified hosted artifact")
        archive.seek(0)
        with ZipFile(archive) as bundle:
            summary_bytes = bundle.read("summary.json")
            summary = json.loads(summary_bytes)
            csv_digest = summary["output_sha256"]["record_level_csv"]
            with bundle.open("record_level_diagnostic.csv") as member:
                if hashlib.file_digest(member, "sha256").hexdigest() != csv_digest:
                    raise ValueError("Diagnostic CSV SHA-256 disagrees with the producer summary")

            fields = {
                field: Counter() for field in (
                    "raw_ohlc_evidence", "raw_volume_evidence", "turnover_value_evidence",
                    "admission_status_before", "admission_status_after", "eligibility_result",
                )
            }
            blockers = Counter()
            owner_rows = {}
            rows = 0
            with bundle.open("record_level_diagnostic.csv") as member:
                for row in csv.DictReader(io.TextIOWrapper(member, encoding="utf-8", newline="")):
                    if row["diagnostic_only"] != "true":
                        raise ValueError("Input contains non-diagnostic records")
                    rows += 1
                    for field, counter in fields.items():
                        counter[row[field]] += 1
                    blockers.update(set(row["external_blockers"].split("|")) - {""})
                    owner = (row["owner_value_status"], row["owner_turnover_candidate_npr"], row["owner_evidence_id"])
                    if any(owner):
                        key = (row["symbol"], row["security_id"], row["trade_date"])
                        if key in owner_rows or not all(owner):
                            raise ValueError("Duplicate or incomplete owner disposition")
                        owner_rows[key] = owner

    reported = summary["value_certification_counts"]
    if (
        rows != summary["ledger_rows"] or rows != summary["unique_ledger_keys"]
        or any(reported[field] != fields[field] for field in (
            "raw_ohlc_evidence", "raw_volume_evidence", "turnover_value_evidence",
        ))
        or any(fields[field] != {"BLOCKED": rows} for field in (
            "eligibility_result", "admission_status_before", "admission_status_after",
        ))
        or any(summary[field] != {"BLOCKED": rows} for field in (
            "admission_status_before_counts", "admission_status_after_counts",
        ))
        or summary["admission_status_mutated"] is not False
        or summary["value_certification_scope"] !=
        "PINNED_LEDGER_AND_OVERLAY; OWNER_ASSERTIONS_REVIEW_ONLY; LOCAL_RECOVERY_PENDING"
    ):
        raise ValueError("Producer summary and row evidence do not reconcile")

    return HistoricalCertification.model_validate({
        "schema_version": "nepse-historical-certification/1",
        "source": {
            **SOURCE,
            "summary_sha256": hashlib.sha256(summary_bytes).hexdigest(),
            "record_csv_sha256": csv_digest,
            "diagnostic_run_id": summary["diagnostic_run_id"],
        },
        "ledger_records": rows,
        "raw_ohlc_ledger_attested": fields["raw_ohlc_evidence"]["LEDGER_RAW_PRICE_VERIFIED"],
        "volume_unverified": fields["raw_volume_evidence"]["UNVERIFIED"],
        "turnover": {key: fields["turnover_value_evidence"][status]
                     for status, key in TURNOVER_FIELDS.items()},
        "owner_dispositions": owner_dispositions(summary, owner_rows),
        "owner_verified": None,
        "independent_provider_verified": None,
        "ca_unverified": blockers["CORPORATE_ACTION:UNVERIFIED"],
        "pit_unverified": blockers["PIT:UNVERIFIED"],
        "adjusted_series_unverified": blockers["ADJUSTED_SERIES:UNVERIFIED"],
        "production_eligible_records": summary["diagnostic_clear_candidates"],
        "blocked_records": summary["blocked_records"],
        "admitted_records": summary["admitted_records"],
        "production": summary["production"],
        "production_ai": summary["ai_buy"],
        "production_buy": summary["ai_buy"],
    })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path)
    args = parser.parse_args()
    print(project(args.artifact).model_dump_json(indent=2))
