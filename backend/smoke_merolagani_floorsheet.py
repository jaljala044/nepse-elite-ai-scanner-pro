#!/usr/bin/env python3
"""Smoke-test Merolagani historical floorsheets against selected invalid OHLC rows.

Only four representative historical dates are requested. The output is a
research candidate report plus a filtered transaction CSV; no source is changed.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sqlite3
import sys
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from io import StringIO
from pathlib import Path
from typing import Any

MEROLAGANI_REPOSITORY = "vuwon/NEPSEAPI"
MEROLAGANI_COMMIT = "ae8c1ded3007d8105be6ba987734994ea7f56eac"
FLOORSHEET_URL = "https://merolagani.com/Floorsheet.aspx"
TARGETS = {
    "2019-09-04": ["AHPC"],
    "2020-01-16": ["AHPC"],
    "2017-03-20": ["MERO"],
    "2020-06-29": ["MERO", "SPDL", "UNHPL"],
}


def aggregate_transactions(rows: list[dict[str, Any]]) -> dict[str, Any]:
    ordered = sorted(rows, key=lambda row: str(row["transaction_no"]))
    if not ordered:
        raise ValueError("cannot aggregate an empty transaction list")
    rates = [float(row["rate"]) for row in ordered if row.get("rate") is not None]
    quantities = [float(row["quantity"]) for row in ordered if row.get("quantity") is not None]
    if len(rates) != len(ordered) or len(quantities) != len(ordered):
        raise ValueError("transaction contains missing rate or quantity")
    return {
        "open": rates[0],
        "high": max(rates),
        "low": min(rates),
        "close": rates[-1],
        "volume": sum(quantities),
        "trade_count": len(ordered),
        "first_transaction_no": str(ordered[0]["transaction_no"]),
        "last_transaction_no": str(ordered[-1]["transaction_no"]),
    }


def run_smoke(scraper_root: Path, output_dir: Path) -> dict[str, Any]:
    sys.path.insert(0, str(scraper_root))
    from merolagani.db import open_db
    from merolagani.scraper import scrape_day

    output_dir.mkdir(parents=True, exist_ok=True)
    transaction_rows: list[dict[str, Any]] = []
    results: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []

    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "merolagani-smoke.sqlite"
        conn = open_db(str(db_path))
        try:
            for day, symbols in TARGETS.items():
                try:
                    captured_out, captured_err = StringIO(), StringIO()
                    with redirect_stdout(captured_out), redirect_stderr(captured_err):
                        parsed_count = scrape_day(
                            conn, date.fromisoformat(day), delay=0.5,
                            max_retries=3, show_progress=False, verify=True,
                        )
                    warning_text = captured_out.getvalue() + captured_err.getvalue()
                    stored = conn.execute(
                        "SELECT row_count FROM scraped_days WHERE trade_date = ?", (day,)
                    ).fetchone()
                    daily_count_matches = stored is not None and int(stored[0]) == int(parsed_count)
                    page_count_warning = "[warn]" in warning_text
                    for symbol in symbols:
                        rows = conn.execute(
                            """SELECT transaction_no, trade_date, symbol,
                                      buyer_broker_code, seller_broker_code,
                                      quantity, rate, amount
                               FROM transactions
                               WHERE trade_date = ? AND symbol = ?
                               ORDER BY transaction_no""",
                            (day, symbol),
                        ).fetchall()
                        names = [
                            "transaction_no", "trade_date", "symbol",
                            "buyer_broker_code", "seller_broker_code",
                            "quantity", "rate", "amount",
                        ]
                        records = [dict(zip(names, row)) for row in rows]
                        transaction_rows.extend(records)
                        if not records:
                            results.append({
                                "date": day, "symbol": symbol,
                                "status": "no_transactions_returned",
                                "parsed_daily_rows": parsed_count,
                                "warning": warning_text[-2000:],
                            })
                            continue
                        aggregate = aggregate_transactions(records)
                        results.append({
                            "date": day, "symbol": symbol,
                            "status": ("candidate_reconstructed_incomplete" if page_count_warning or not daily_count_matches else "candidate_reconstructed"),
                            "parsed_daily_rows": parsed_count,
                            "database_daily_count_matches": daily_count_matches,
                            "page_count_warning": page_count_warning,
                            "symbol_trade_count": len(records),
                            "aggregate": aggregate,
                            "warning": warning_text[-2000:],
                            "source_url": FLOORSHEET_URL,
                        })
                except Exception as exc:
                    errors.append({"date": day, "error": f"{type(exc).__name__}: {exc}"})
        finally:
            conn.close()

    csv_path = output_dir / "merolagani-targeted-transactions.csv"
    fields = [
        "transaction_no", "trade_date", "symbol", "buyer_broker_code",
        "seller_broker_code", "quantity", "rate", "amount",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(sorted(transaction_rows, key=lambda r: (r["trade_date"], r["symbol"], r["transaction_no"])))
    csv_sha = hashlib.sha256(csv_path.read_bytes()).hexdigest()

    report = {
        "schema_version": "1.0",
        "mode": "targeted_historical_floorsheet_smoke_test",
        "source": {
            "repository": MEROLAGANI_REPOSITORY,
            "commit_sha": MEROLAGANI_COMMIT,
            "url": FLOORSHEET_URL,
            "tls_verification": True,
        },
        "targets": TARGETS,
        "results": results,
        "errors": errors,
        "filtered_transaction_count": len(transaction_rows),
        "filtered_transaction_csv_sha256": csv_sha,
        "limitations": [
            "This is a four-date connectivity and reconstruction smoke test, not a complete historical recovery.",
            "Open/close are derived from ascending transaction number; full date completeness must be established before accepting any row.",
            "No source OHLCV row is changed and no canonical, training, or production promotion is authorized.",
        ],
    }
    (output_dir / "merolagani-targeted-floorsheet-smoke.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps({
        "results": [{"date": r["date"], "symbol": r["symbol"], "status": r["status"],
                     "aggregate": r.get("aggregate")} for r in results],
        "errors": errors,
        "filtered_transaction_count": len(transaction_rows),
        "filtered_transaction_csv_sha256": csv_sha,
    }, indent=2))
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scraper-root", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    run_smoke(args.scraper_root, args.output_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
