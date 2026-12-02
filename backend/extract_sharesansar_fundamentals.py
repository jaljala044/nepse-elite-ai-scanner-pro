#!/usr/bin/env python3
"""Extract normalized financial observations from acquired
ShareSansar disclosure artifacts.

Reads ``manifest.json`` + ``raw/<SYM>/`` produced by
``acquire_sharesansar_fundamentals.py`` and emits:

  * ``fundamental_observations.jsonl`` — one record per symbol binding
    extracted metrics to the SHA-256 of the preserved source bytes,
    reporting period, publication metadata and units. Records are
    research evidence (caller_attested); they are NOT admitted.
  * ``acquisition_summary.json`` — coverage counts for delivery.

No figure is invented: only values literally present in the acquired
HTML/JSON are emitted, with their original labels preserved.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from html import unescape
from pathlib import Path
from typing import Any

NUM_RE = re.compile(r"^-?[\d,]+(?:\.\d+)?$")
BS_YEAR_RE = re.compile(r"(20\d{2})/(\d{2,4})")


def _num(text: str) -> float | None:
    text = text.strip().replace(",", "")
    if not NUM_RE.match(text):
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _rows(html: str, tab_id: str) -> dict[str, str]:
    """Extract label->value pairs from one tab's table(s)."""
    panes = list(re.finditer(
        r'<div[^>]*class="[^"]*\btab-pane\b[^"]*"[^>]*>', html))
    start = None
    for idx, m in enumerate(panes):
        if f'id="{tab_id}"' in m.group(0):
            start = m.end()
            end = panes[idx + 1].start() if idx + 1 < len(panes) else len(html)
            seg = html[start:end]
            break
    if start is None:
        return {}
    cells = re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", seg, re.S)
    out: dict[str, str] = {}
    j = 0
    while j + 1 < len(cells):
        label = unescape(re.sub(r"<[^>]+>|\s+", " ", cells[j])).strip()
        value = unescape(re.sub(r"<[^>]+>|\s+", " ", cells[j + 1])).strip()
        if label and label not in {"Particulars", "Particulars (Rs. in '000)"}:
            out[label] = value
        j += 2
    return out


def _period(html: str) -> str | None:
    m = re.search(r"(\d+(?:st|nd|rd|th)? Quarter \d{4}/\d{4})", html)
    return m.group(1) if m else None


def _bs_years(text: str) -> list[str]:
    return sorted(set(f"{a}/{b[-2:]}" for a, b in BS_YEAR_RE.findall(text)))


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def extract_symbol(sym_dir: Path, entry: dict[str, Any]) -> dict[str, Any] | None:
    qpath = sym_dir / "quarterly_report.html"
    if not qpath.exists():
        return None
    html = qpath.read_text(encoding="utf-8", errors="replace")
    period = _period(html)
    bs = _rows(html, "balance")
    pl = _rows(html, "profitloss")
    km = _rows(html, "keymetrics")
    kr = _rows(html, "keyratios")
    if not (bs or pl or km or kr):
        return None

    def metric(table: dict[str, str], label: str) -> float | None:
        for key, val in table.items():
            if key.strip().lower() == label.lower():
                return _num(val)
        return None

    metrics: dict[str, Any] = {
        "unit": "Rs. '000" if (bs or pl) else None,
        "reporting_period_label": period,
        "balance_sheet": {k: _num(v) for k, v in bs.items()},
        "profit_loss": {k: _num(v) for k, v in pl.items()},
        "key_metrics": {k: _num(v) for k, v in km.items()},
        "key_ratios": {k: _num(v) for k, v in kr.items()},
    }
    # Canonical bindings (values stay in source units; '000 -> actual
    # rupees conversion is left to consumers via the unit field). Both
    # bank/financial and industrial filing layouts are covered; a label
    # that never appears simply yields no canonical value — nothing is
    # imputed.
    canon: dict[str, Any] = {}
    provenance: dict[str, Any] = {}
    table_names = {"balance": "balance_sheet", "profitloss": "profit_loss",
                   "keymetrics": "key_metrics", "keyratios": "key_ratios"}
    aliases = (
        ("total_assets",
         ("Total Assets",)),
        ("total_liabilities",
         ("Total liabilities",)),
        ("total_equity",
         ("Total equity", "Total Shareholder's Equity (in Rs '000')")),
        ("shareholders_equity",
         ("Total equity", "Total Shareholder's Equity (in Rs '000')")),
        ("outstanding_shares",
         ("No. of Outstanding Shares",)),
        ("book_value_per_share",
         ("Net Worth Per Share", "Networth Per Share")),
        ("net_interest_income",
         ("Net interest income",)),
        ("total_operating_income",
         ("Total operating income", "Operating Income")),
        ("net_profit",
         ("Profit for the period", "Net Profit")),
        ("operating_income",
         ("Operating Income", "Total operating income")),
        ("eps_annualized",
         ("Basic Earnings Per Share(Annualized EPS)",
          "Earnings Per Share (EPS Annualized -Rs.)",
          "Earnings Per Share")),
        ("pe_ratio",
         ("P/E Ratio", "Price to Earning Ratio (PE ratio - times)")),
        ("pb_ratio",
         ("Price to Book (P/B) Ratio",
          "Price to Book Value Ratio (Pb ratio - times")),
        ("roe_pct",
         ("Return on Equity", "Return on Equity (ROE %)")),
        ("roa_pct",
         ("Return on Assets", "Return on Assets (ROA %)")),
        ("current_ratio",
         ("Current Ratio (Liquidity Ratio)",)),
        ("npl_ratio_pct",
         ("Non-Performing loan(NPL) to Total Loan",)),
        ("capital_adequacy_pct",
         ("Capital fund to RWA",)),
        ("credit_deposit_ratio_pct",
         ("Credit to Deposit Ratio",)),
    )
    for key, labels in aliases:
        for label in labels:
            found = None
            found_table = None
            for tname, table in (("balance", bs), ("profitloss", pl),
                                 ("keymetrics", km), ("keyratios", kr)):
                found = metric(table, label)
                if found is not None:
                    found_table = tname
                    break
            if found is not None:
                canon[key] = found
                provenance[key] = {
                    "table": table_names[found_table],
                    "row_label": label,
                    "units": metrics["unit"],
                }
                break

    # Interest-bearing debt = sum of explicitly identified debt
    # liability rows in the balance sheet (borrowings, amounts due to
    # banks/NRB, debt securities, leases, bonds payable). Total
    # liabilities are never substituted; asset-side rows containing
    # "investment" are excluded. Absence yields no value.
    _DEBT_ROW = re.compile(
        r"^(borrowing|due to |debt securities|lease|bonds? payable|"
        r"term loans?|notes? payable|government bonds|"
        r"bond and debenture)", re.I)
    debt_rows = []
    for label, raw in bs.items():
        low_label = label.strip().lower()
        if "investment" in low_label:
            continue
        is_debt = bool(_DEBT_ROW.search(low_label)) or (
            low_label.startswith("financial liabilit")
            and "borrow" in low_label)
        if is_debt:
            val = _num(raw)
            if val is not None:
                debt_rows.append((label.strip(), val))
    if debt_rows:
        canon["interest_bearing_debt"] = round(
            sum(v for _, v in debt_rows), 4)
        provenance["interest_bearing_debt"] = {
            "table": "balance_sheet",
            "row_label": "sum:" + "|".join(l for l, _ in debt_rows),
            "aggregation": "sum_of_matched_liability_rows",
            "units": metrics["unit"],
        }

    # Consolidated vs standalone basis: ShareSansar quarterly reports
    # are issuer standalone filings; detect any consolidated marker so
    # consumers can distinguish bases rather than assume.
    low = html.lower()
    if "consolidated" in low and "standalone" not in low:
        statement_basis = "consolidated"
    elif "standalone" in low:
        statement_basis = "standalone"
    else:
        statement_basis = "unspecified"

    # Dividends
    dividends: list[dict[str, Any]] = []
    dpath = sym_dir / "dividend_history.json"
    if dpath.exists():
        try:
            data = json.loads(dpath.read_text(encoding="utf-8",
                                              errors="replace"))
            for row in data.get("data", []):
                dividends.append({
                    "fiscal_year": row.get("year"),
                    "bonus_share_pct": _num(str(row.get("bonus_share") or "")),
                    "cash_dividend": _num(str(row.get("cash_dividend") or "")),
                    "total_dividend": _num(str(row.get("total_dividend") or "")),
                    "announcement_date": row.get("announcement_date"),
                    "bookclose_date": row.get("bookclose_date"),
                })
        except (ValueError, AttributeError):
            pass

    # Financial-report announcement metadata = publication timestamps.
    announcements: list[dict[str, Any]] = []
    apath = sym_dir / "financial_announcements.json"
    if apath.exists():
        try:
            data = json.loads(apath.read_text(encoding="utf-8",
                                              errors="replace"))
            for row in data.get("data", []):
                title = re.sub(r"<[^>]+>", "", row.get("title") or "")
                announcements.append({
                    "title": title.strip(),
                    "published_date": row.get("published_date"),
                    "slug": row.get("slug"),
                    "fiscal_years_mentioned": _bs_years(title),
                })
        except (ValueError, AttributeError):
            pass

    # Bind to preserved source bytes.
    artifact_sha = {
        "quarterly_report_sha256": sha256_file(qpath),
        "dividend_history_sha256": sha256_file(dpath) if dpath.exists() else None,
        "financial_announcements_sha256":
            sha256_file(apath) if apath.exists() else None,
    }
    fetched = entry.get("fetched_at")
    report_years = sorted({y for a in announcements
                           for y in a["fiscal_years_mentioned"]})
    return {
        "symbol": entry.get("symbol"),
        "company_name": entry.get("company_name"),
        "sector": entry.get("sector"),
        "reporting_period": period,
        "fiscal_years_in_announcements": report_years,
        "publication_dates": sorted({a["published_date"]
                                     for a in announcements
                                     if a.get("published_date")}),
        "unit": metrics["unit"],
        "statement_basis": statement_basis,
        "figures_basis": "quarterly_cumulative_as_reported",
        "canonical_metrics": canon,
        "metric_provenance": provenance,
        "reported_metrics": sorted(canon.keys()),
        "calculated_metrics": [],
        "statement_labels": metrics,
        "dividends": dividends,
        "announcement_count": len(announcements),
        "latest_announcement": announcements[0] if announcements else None,
        "source_sha256": artifact_sha,
        "fetched_at": fetched,
        "source": "https://www.sharesansar.com",
        "source_class": "third_party_republisher",
        "trust_tier": "caller_attested",
        "admitted": False,
        "extracted_at": datetime.now(timezone.utc).isoformat(),
    }


def authenticate_observation(obs: dict, sym_dir: Path,
                             entry: dict[str, Any]) -> dict[str, Any]:
    """Independently reproduce an observation's source binding (CASE D).

    Recomputes SHA-256 of every preserved source artifact and compares
    against ``obs['source_sha256']``, then re-runs ``extract_symbol``
    on the same bytes and compares ``canonical_metrics``. A financial
    value modified without changing the source hash — or vice versa —
    is reported as a mismatch, never silently accepted.
    """
    report = {"symbol": obs.get("symbol"),
              "source_hash_ok": True, "metrics_reproduced": True,
              "mismatches": []}
    for key, path_name in (("quarterly_report_sha256",
                            "quarterly_report.html"),
                           ("dividend_history_sha256",
                            "dividend_history.json"),
                           ("financial_announcements_sha256",
                            "financial_announcements.json")):
        expected = (obs.get("source_sha256") or {}).get(key)
        path = sym_dir / path_name
        if expected is None:
            continue
        if not path.exists():
            report["source_hash_ok"] = False
            report["mismatches"].append(f"{key}:file_missing")
            continue
        actual = sha256_file(path)
        if actual != expected:
            report["source_hash_ok"] = False
            report["mismatches"].append(
                f"{key}:hash_mismatch:{actual[:12]}")
    try:
        repro = extract_symbol(sym_dir, entry)
    except Exception as exc:  # noqa: BLE001
        repro = None
        report["mismatches"].append(
            f"reextract_failed:{type(exc).__name__}")
    if repro is None:
        report["metrics_reproduced"] = False
    else:
        a = obs.get("canonical_metrics") or {}
        b = repro.get("canonical_metrics") or {}
        diff = sorted(k for k in set(a) | set(b)
                      if a.get(k) != b.get(k))
        if diff:
            report["metrics_reproduced"] = False
            report["mismatches"].append(
                "canonical_metrics_diff:" + ",".join(diff[:10]))
    report["authenticated"] = (report["source_hash_ok"]
                               and report["metrics_reproduced"])
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--evidence-dir", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    ev = Path(args.evidence_dir)
    manifest = json.loads((ev / "manifest.json").read_text())

    records = []
    seen = set()
    for entry in manifest.get("artifacts", []):
        sym = entry.get("symbol")
        if not sym or sym in seen:
            continue
        seen.add(sym)
        rec = extract_symbol(ev / "raw" / sym, entry)
        if rec:
            records.append(rec)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with (out / "fundamental_observations.jsonl").open("w") as fh:
        for rec in records:
            fh.write(json.dumps(rec) + "\n")

    periods = sorted({r["reporting_period"] for r in records
                      if r.get("reporting_period")})
    years = sorted({y for r in records
                    for y in r.get("fiscal_years_in_announcements", [])})
    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "symbols_with_quarterly_report": len(records),
        "symbols_in_manifest": len(manifest.get("artifacts", [])),
        "acquisition_errors": len(manifest.get("errors", [])),
        "reporting_periods": periods,
        "announcement_fiscal_years": years,
        "dividend_records": sum(len(r["dividends"]) for r in records),
        "announcement_records": sum(r["announcement_count"]
                                    for r in records),
        "sectors": sorted({r["sector"] for r in records if r.get("sector")}),
        "source": "https://www.sharesansar.com",
        "source_class": "third_party_republisher",
        "admitted_records": 0,
        "note": "Research extraction only; metrics are bound to "
                "SHA-256 of preserved response bytes but remain "
                "caller_attested pending producer-manifest verification.",
    }
    (out / "acquisition_summary.json").write_text(
        json.dumps(summary, indent=1))
    print(json.dumps({k: summary[k] for k in
                      ("symbols_with_quarterly_report",
                       "acquisition_errors", "reporting_periods",
                       "dividend_records", "announcement_records")},
                     indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
