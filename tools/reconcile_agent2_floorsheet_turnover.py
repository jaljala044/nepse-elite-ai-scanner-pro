#!/usr/bin/env python3
"""Reconcile the 120 pinned SocrateAI floorsheet files against the Agent 2 turnover HOLD register.

This produces candidate evidence only. It never changes the source turnover register,
admits records, or authenticates source-lineage independence.
"""
from __future__ import annotations
import csv, gzip, hashlib, io, json, os, re, urllib.parse, urllib.request, zipfile
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

REPO = "jaljala044/nepse-elite-ai-scanner-pro"
ARTIFACT_ID = 14932801051
WORKFLOW_RUN_ID = 45416905641
ARTIFACT_SHA256 = "6290fb8db109a78eb73ea0459e4749174244ce38ad45edf1bbdb6ddb65e5233c"
ARTIFACT_SIZE = 143715264
RECOVERY_ZIP_SHA256 = "2dace52126729886ef6640d833c71a2c6c41ae1fc4a80bd546f664c4cd257a9f"
TURNOVER_CSV_SHA256 = "2774a9a291510b1ddc3b01bb8c0a5fd31eb1db7b8f1a966765c0880e1d1682dd"
RECOVERY_URL = "https://raw.githubusercontent.com/jaljala044/Nepse-master-data/2cdeda76fef100d95f3c6c6262321b37c00ca420/evidence/agent2_recovery/original_recovery_artifact_16026473973.zip"
SOCRATEAI_REPO = "socrateai-official/nepse-open-data"
SOCRATEAI_COMMIT = "cfa92493e93211c7019a5cd0b2cbe7d400d9c4e3"
OUT = Path("evidence/agent2_floorsheet_reconciliation")

def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

class StripAuthorizationOnExternalRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, original, fp, code, msg, headers, newurl):
        redirected = super().redirect_request(original, fp, code, msg, headers, newurl)
        if redirected and urllib.parse.urlsplit(newurl).netloc != urllib.parse.urlsplit(original.full_url).netloc:
            for key in list(redirected.headers):
                if key.lower() in ("authorization", "x-github-api-version"):
                    del redirected.headers[key]
        return redirected

def get_bytes(url: str, token: str | None = None, accept: str | None = None) -> bytes:
    headers = {"User-Agent": "agent2-floorsheet-turnover-reconciliation"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if accept:
        headers["Accept"] = accept
    req = urllib.request.Request(url, headers=headers)
    opener = urllib.request.build_opener(StripAuthorizationOnExternalRedirect())
    with opener.open(req, timeout=180) as response:
        return response.read()

def download_artifact() -> bytes:
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        raise RuntimeError("GH_TOKEN/GITHUB_TOKEN is required for the same-repository Actions artifact")
    data = get_bytes(
        f"https://api.github.com/repos/{REPO}/actions/artifacts/{ARTIFACT_ID}/zip",
        token=token, accept="application/vnd.github+json"
    )
    if len(data) != ARTIFACT_SIZE or sha(data) != ARTIFACT_SHA256:
        raise AssertionError(f"floorsheet artifact size/SHA mismatch: size={len(data)} sha={sha(data)}")
    return data

def write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)

def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    artifact_zip = download_artifact()
    recovery_zip = get_bytes(RECOVERY_URL)
    if sha(recovery_zip) != RECOVERY_ZIP_SHA256:
        raise AssertionError(f"recovery ZIP SHA mismatch: {sha(recovery_zip)}")

    with zipfile.ZipFile(io.BytesIO(recovery_zip)) as rz:
        sums = rz.read("SHA256SUMS.txt").decode("utf-8")
        for line in sums.splitlines():
            if not line.strip():
                continue
            expected, name = line.split("  ", 1)
            actual = sha(rz.read(name))
            if actual != expected:
                raise AssertionError(f"recovery archive member hash mismatch: {name}")
        turnover_bytes = rz.read("turnover_review_hold.csv")
    if sha(turnover_bytes) != TURNOVER_CSV_SHA256:
        raise AssertionError("turnover_review_hold.csv SHA mismatch")

    turnover = {}
    reader = csv.DictReader(io.StringIO(turnover_bytes.decode("utf-8"), newline=""))
    turnover_fields = list(reader.fieldnames or [])
    for row in reader:
        key = (row["trade_date"], row["symbol"])
        if key in turnover:
            raise AssertionError(f"duplicate turnover review key: {key}")
        turnover[key] = row

    with zipfile.ZipFile(io.BytesIO(artifact_zip)) as zf:
        names = zf.namelist()
        socrateai_names = sorted(
            n for n in names
            if "/socrateai-official/nepse-open-data/" in n
            and "/floorsheet/floorsheet_" in n and n.endswith(".csv")
        )
        urek_names = [
            n for n in names
            if "/urekmazino69/" in n and "/floorsheet/" in n and n.endswith(".csv.gz")
        ]
        if len(socrateai_names) != 120:
            raise AssertionError(f"expected 120 SocrateAI CSV files, got {len(socrateai_names)}")
        file_dates = set()
        aggregates = {}
        file_manifest = []
        total_rows = 0
        for member in socrateai_names:
            m = re.search(r"floorsheet_(\d{4}-\d{2}-\d{2})\.csv$", member)
            if not m:
                raise AssertionError(f"invalid SocrateAI filename: {member}")
            file_date = m.group(1)
            if file_date in file_dates:
                raise AssertionError(f"duplicate SocrateAI date file: {file_date}")
            file_dates.add(file_date)
            raw = zf.read(member)
            file_hash = sha(raw)
            symbols = set()
            seen_contracts = set()
            rows = 0
            invalid_numeric = 0
            arithmetic_mismatch = 0
            date_mismatch = 0
            missing_required = 0
            duplicate_contracts = 0
            file_amount = Decimal("0")
            file_quantity = Decimal("0")
            text = raw.decode("utf-8")
            csv_reader = csv.DictReader(io.StringIO(text, newline=""))
            required = {"date", "symbol", "transaction", "quantity", "rate", "amount"}
            if not required.issubset(set(csv_reader.fieldnames or [])):
                raise AssertionError(f"required fields missing from {member}: {csv_reader.fieldnames}")
            for row in csv_reader:
                rows += 1
                symbol = (row.get("symbol") or "").strip()
                transaction = (row.get("transaction") or "").strip()
                if not symbol or not transaction or not row.get("date"):
                    missing_required += 1
                if row.get("date") and row["date"] != file_date:
                    date_mismatch += 1
                if transaction in seen_contracts:
                    duplicate_contracts += 1
                else:
                    seen_contracts.add(transaction)
                symbols.add(symbol)
                try:
                    qty = Decimal(row["quantity"])
                    rate = Decimal(row["rate"])
                    amount = Decimal(row["amount"])
                    if amount != qty * rate:
                        arithmetic_mismatch += 1
                except (InvalidOperation, TypeError, KeyError):
                    invalid_numeric += 1
                    continue
                file_amount += amount
                file_quantity += qty
                key = (file_date, symbol)
                agg = aggregates.setdefault(key, {
                    "amount": Decimal("0"), "quantity": Decimal("0"),
                    "rows": 0, "transactions": 0, "duplicate_contracts": 0
                })
                agg["amount"] += amount
                agg["quantity"] += qty
                agg["rows"] += 1
                agg["transactions"] += 1
                if transaction in seen_contracts and transaction:
                    # The first occurrence is already in the set; duplicate count is
                    # recorded at file level and the source file itself remains HOLD.
                    pass
            total_rows += rows
            file_manifest.append({
                "trading_date": file_date, "source_file": member,
                "file_bytes": len(raw), "file_sha256": file_hash,
                "rows": rows, "unique_symbols": len(symbols),
                "quantity_total": str(file_quantity), "amount_total": str(file_amount),
                "missing_required_fields": missing_required, "date_mismatches": date_mismatch,
                "invalid_numeric_rows": invalid_numeric,
                "amount_quantity_rate_mismatches": arithmetic_mismatch,
                "duplicate_transaction_ids_within_file": duplicate_contracts,
            })

    if len(file_dates) != 120:
        raise AssertionError(f"expected 120 unique file dates, got {len(file_dates)}")
    if total_rows != 6407328:
        raise AssertionError(f"source row population changed: {total_rows}")
    # Do not silently promote anomalies; publish them as review-only exceptions.
    file_fields = list(file_manifest[0])
    write_csv(OUT / "floorsheet_120_file_manifest.csv", file_fields, file_manifest)

    full_rows = []
    for (date, symbol), agg in sorted(aggregates.items()):
        tr = turnover.get((date, symbol))
        delta = None
        if tr is None:
            status = "NO_TURNOVER_REVIEW_ROW"
        elif tr.get("turnover_status") == "MISSING" or not tr.get("turnover_value"):
            status = "TURNOVER_VALUE_MISSING"
        else:
            delta = agg["amount"] - Decimal(tr["turnover_value"])
            if delta == 0:
                status = "EXACT_AMOUNT_MATCH"
            elif abs(delta) <= Decimal("0.01"):
                status = "ROUNDING_MATCH"
            else:
                status = "AMOUNT_MISMATCH"
        full_rows.append({
            "trading_date": date, "symbol": symbol,
            "socrateai_rows": agg["rows"], "socrateai_transactions": agg["transactions"],
            "socrateai_quantity": str(agg["quantity"]), "socrateai_amount": str(agg["amount"]),
            "turnover_status": tr.get("turnover_status", "") if tr else "",
            "turnover_value": tr.get("turnover_value", "") if tr else "",
            "turnover_delta": str(delta) if delta is not None else "",
            "floorsheet_sources": tr.get("floorsheet_sources", "") if tr else "",
            "review_class": tr.get("review_class", "") if tr else "",
            "source_lineage_independence": tr.get("source_lineage_independence", "") if tr else "",
            "raw_source_authentication": tr.get("raw_source_authentication", "") if tr else "",
            "comparison_status": status,
            "action": "HOLD", "eligible": "false",
            "publication_authentication": "UNVERIFIED", "admitted_records": "0",
        })

    full_fields = list(full_rows[0])
    full_csv = io.StringIO(newline="")
    writer = csv.DictWriter(full_csv, fieldnames=full_fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(full_rows)
    with (OUT / "floorsheet_turnover_reconciliation_full.csv.gz").open("wb") as raw_out:
        with gzip.GzipFile(fileobj=raw_out, mode="wb", mtime=0) as gz:
            gz.write(full_csv.getvalue().encode("utf-8"))

    uncovered = [r for r in full_rows if r["comparison_status"] == "TURNOVER_VALUE_MISSING"]
    mismatches = [r for r in full_rows if r["comparison_status"] == "AMOUNT_MISMATCH"]
    no_review = [r for r in full_rows if r["comparison_status"] == "NO_TURNOVER_REVIEW_ROW"]
    exact = [r for r in full_rows if r["comparison_status"] == "EXACT_AMOUNT_MATCH"]
    rounding = [r for r in full_rows if r["comparison_status"] == "ROUNDING_MATCH"]
    if (len(aggregates), len(exact), len(uncovered), len(mismatches), len(no_review)) != (41994, 22663, 201, 2, 19128):
        raise AssertionError("turnover reconciliation population changed; inspect before publication")
    write_csv(OUT / "uncovered_turnover_candidate_register.csv", full_fields, uncovered)
    write_csv(OUT / "turnover_amount_conflict_register.csv", full_fields, mismatches)

    turnover_dates = {d for d, _ in turnover if d in file_dates}
    turnover_without_source = [
        {"trading_date": d, "symbol": s, "turnover_status": r.get("turnover_status", "")}
        for (d, s), r in turnover.items() if d in file_dates and (d, s) not in aggregates
    ]
    status_counts = Counter(r["comparison_status"] for r in full_rows)
    source_rows = sum(x["rows"] for x in file_manifest)
    summary = {
        "source": {
            "artifact_id": ARTIFACT_ID, "workflow_run_id": WORKFLOW_RUN_ID,
            "artifact_size_bytes": len(artifact_zip), "artifact_sha256": sha(artifact_zip),
            "socrateai_repo": SOCRATEAI_REPO, "socrateai_commit": SOCRATEAI_COMMIT,
            "socrateai_files": len(socrateai_names), "urek_overlap_files_present": len(urek_names),
            "date_count": len(file_dates), "first_date": min(file_dates), "last_date": max(file_dates),
            "rows": source_rows,
        },
        "turnover_input": {
            "repository": "jaljala044/Nepse-master-data",
            "recovery_zip_sha256": sha(recovery_zip),
            "turnover_review_hold_sha256": sha(turnover_bytes),
            "turnover_review_hold_rows": len(turnover),
            "overlapping_turnover_dates": len(turnover_dates),
        },
        "reconciliation": {
            "date_symbol_keys": len(aggregates),
            "matched_turnover_review_keys": len(aggregates) - len(no_review),
            "exact_amount_matches": len(exact),
            "rounding_matches": len(rounding),
            "uncovered_turnover_candidates": len(uncovered),
            "amount_conflicts": len(mismatches),
            "source_keys_without_turnover_review_row": len(no_review),
            "turnover_review_rows_without_source_key": len(turnover_without_source),
            "status_counts": dict(sorted(status_counts.items())),
            "uncovered_candidate_dates": sorted({r["trading_date"] for r in uncovered}),
            "mismatch_details": [
                {k:r[k] for k in ["trading_date","symbol","socrateai_amount","turnover_value","turnover_delta","turnover_status"]}
                for r in mismatches
            ],
        },
        "controls": {
            "all_outputs_action": "HOLD", "eligible": False,
            "publication_authentication": "UNVERIFIED",
            "source_lineage_independence": "UNVERIFIED",
            "admitted_records": 0, "production": "HOLD", "ai_buy": "DISABLED",
            "additional_expenditure_usd": 0,
        },
        "limitations": [
            "SocrateAI is an additional candidate source, not an official NEPSE source.",
            "Exact amount matches are not proof of independent source lineage.",
            "The 201 missing turnover values are candidate backfills only; the canonical turnover register is unchanged.",
            "The 2 mismatches remain conflicts and must not be overwritten.",
            "The 19,128 source keys without turnover-review rows require universe/scope classification.",
            "The 70-file Urek overlap was not reprocessed; its earlier 70-date cross-source comparison is preserved as prior work.",
        ],
    }
    summary_path = OUT / "floorsheet_turnover_reconciliation_summary.json"
    summary_path.write_text(json.dumps(summary, sort_keys=True, indent=2) + "\n", encoding="utf-8")

    output_hashes = {}
    for p in sorted(OUT.iterdir()):
        if p.is_file() and p.name != "SHA256SUMS.txt":
            output_hashes[p.name] = {"bytes": p.stat().st_size, "sha256": sha(p.read_bytes())}
    manifest = {
        "schema_version": 1,
        "producer": {"repository": REPO, "base_head": "4b4d840f3ca2dd26356d5dd4f221c9c7c4b48cbc",
                     "script": "tools/reconcile_agent2_floorsheet_turnover.py"},
        "input_sha256": {
            "floorsheet_artifact_zip": ARTIFACT_SHA256,
            "original_recovery_zip": RECOVERY_ZIP_SHA256,
            "turnover_review_hold_csv": TURNOVER_CSV_SHA256,
        },
        "methodology": {
            "aggregation_key": "trading_date + symbol",
            "aggregates": ["sum(quantity)", "sum(amount)", "count(rows)", "count(transactions)"],
            "comparison": "Exact Decimal comparison of SocrateAI sum(amount) against turnover_review_hold.turnover_value; missing turnover values remain candidate-only.",
            "no_source_mutation": True,
            "source_lineage_independence": "UNVERIFIED",
            "admission_rule": "No row admitted; all outputs HOLD / ineligible / unauthenticated.",
        },
        "summary": summary,
        "outputs": output_hashes,
    }
    manifest_path = OUT / "floorsheet_turnover_reconciliation_manifest.json"
    manifest_path.write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    sums = []
    for p in sorted(OUT.iterdir()):
        if p.is_file() and p.name != "SHA256SUMS.txt":
            sums.append(f"{sha(p.read_bytes())}  {p.name}")
    (OUT / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n", encoding="utf-8")
    (OUT / "README.md").write_text(
        "# Agent 2 — 120-file floorsheet / turnover reconciliation\n\n"
        "This is a review-only reconciliation of 120 pinned SocrateAI floorsheet files against "
        "the turnover HOLD register extracted from the original recovery archive. It does not "
        "change the canonical register or admit any records.\n\n"
        "The 201 missing turnover values are candidate backfills from a second repository; "
        "the 2 amount conflicts remain unresolved. The 19,128 source keys without a turnover "
        "review row require universe/scope classification. Source-lineage independence remains "
        "UNVERIFIED. Production HOLD; AI/BUY disabled; admitted records 0.\n",
        encoding="utf-8"
    )
    # Regenerate sums after README creation.
    sums = []
    for p in sorted(OUT.iterdir()):
        if p.is_file() and p.name != "SHA256SUMS.txt":
            sums.append(f"{sha(p.read_bytes())}  {p.name}")
    (OUT / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n", encoding="utf-8")
    print(json.dumps(summary, sort_keys=True, indent=2))

if __name__ == "__main__":
    main()
