"""Project the qualified master-data GitHub Actions artifact into dashboard counts."""

import argparse
import csv
import hashlib
import io
import json
import sys
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.historical_certification import HistoricalCertification

SOURCE = {
    "repository": "jaljala044/Nepse-master-data",
    "commit": "829afe8ed17e3c5d512bf5b09341bdb0459ec64e",
    "workflow_checkout_commit": "58b1a01a34abbca1eb75e030fbda7a451a10d981",
    "workflow_run": 48861708936,
    "artifact_id": 16561859873,
    "artifact_sha256": "4be8483df0bbdc42ec60dd3f76f5742844f9161c7ae89c483b3ff4678c071734",
}
TURNOVER_FIELDS = {
    "PINNED_FLOORSHEET_CORROBORATION": "floorsheet_corroborated",
    "PINNED_OFFICIAL_CORROBORATION": "official_corroborated",
    "MATCHED_LINEAGE_UNVERIFIED": "matched_lineage_pending",
    "CONFLICT_HOLD": "conflicts",
    "ROUNDING_VARIANCE_HOLD": "rounding_variances",
    "UNVERIFIED": "unverified",
}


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
            rows = 0
            with bundle.open("record_level_diagnostic.csv") as member:
                for row in csv.DictReader(io.TextIOWrapper(member, encoding="utf-8", newline="")):
                    if row["diagnostic_only"] != "true":
                        raise ValueError("Input contains non-diagnostic records")
                    rows += 1
                    for field, counter in fields.items():
                        counter[row[field]] += 1
                    blockers.update(set(row["external_blockers"].split("|")) - {""})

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
        "PINNED_LEDGER_AND_OVERLAY_ONLY; OWNER_AND_LOCAL_RECOVERY_PENDING"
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
