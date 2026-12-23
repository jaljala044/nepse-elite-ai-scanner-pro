"""Read-only source collectors. Raw payloads are preserved with hashes and provenance.

No credentials are hard-coded. Optional paid/private feeds must be configured using
environment variables and only through documented, provider-authorized endpoints.
"""
from __future__ import annotations
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

ROOT = Path(__file__).resolve().parents[2] / "data" / "raw"
TIMEOUT = httpx.Timeout(25.0, connect=10.0)
HEADERS = {"User-Agent": "NEPSE-ELITE-AI-SCANNER/0.2 (read-only research collector)"}

RIGHTS_MANIFEST_ENV = "NEPSE_PROVIDER_RIGHTS_MANIFEST"
RIGHTS_MANIFEST_SCHEMA = "nepse_provider_rights.v1"

def _provider_rights_gate(provider: str) -> dict[str, Any] | None:
    """Require written-rights evidence before provider HTTP requests or raw writes."""
    manifest_path = os.getenv(RIGHTS_MANIFEST_ENV, "").strip()
    blocked = {"status": "BLOCKED_RIGHTS", "reason": "provider_permission_artifact_missing_or_incomplete",
               "required": [f"{RIGHTS_MANIFEST_ENV}=path/to/provider-rights.json",
                            "schema=nepse_provider_rights.v1", "provider.status=approved",
                            "provider.automated_access=true", "provider.raw_retention=true",
                            "provider.processing=true", "provider.evidence_id and HTTPS provider.evidence_uri"]}
    if not manifest_path: return blocked
    try: manifest = json.loads(Path(manifest_path).expanduser().read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {**blocked, "reason": "provider_permission_artifact_unreadable_or_invalid"}
    if not isinstance(manifest, dict) or manifest.get("schema") != RIGHTS_MANIFEST_SCHEMA:
        return {**blocked, "reason": "provider_permission_artifact_schema_invalid"}
    providers = manifest.get("providers")
    if not isinstance(providers, dict): return {**blocked, "reason": "provider_permission_artifact_providers_invalid"}
    key = re.sub(r"[^a-z0-9]+", "_", provider.strip().casefold()).strip("_")
    grant = providers.get(key)
    if not isinstance(grant, dict): return {**blocked, "reason": "provider_permission_grant_missing", "provider": key}
    uri = grant.get("evidence_uri")
    valid = (grant.get("status") == "approved" and grant.get("automated_access") is True
             and grant.get("raw_retention") is True and grant.get("processing") is True
             and isinstance(grant.get("evidence_id"), str) and bool(grant["evidence_id"].strip())
             and isinstance(uri, str) and uri.startswith("https://") and bool(uri[8:].strip()))
    if not valid: return {**blocked, "reason": "provider_permission_grant_incomplete", "provider": key}
    return None

def _provider_rights_evidence(provider: str) -> dict[str, str]:
    path = Path(os.environ[RIGHTS_MANIFEST_ENV].strip()).expanduser()
    manifest = json.loads(path.read_text(encoding="utf-8"))
    key = re.sub(r"[^a-z0-9]+", "_", provider.strip().casefold()).strip("_")
    grant = manifest["providers"][key]
    return {"rights_evidence_id": grant["evidence_id"].strip(), "rights_evidence_uri": grant["evidence_uri"].strip(),
            "rights_manifest_schema": RIGHTS_MANIFEST_SCHEMA}

SOURCES: dict[str, list[str]] = {
    "sharesansar_archive": [
        "https://omitnomis.github.io/ShareSansarScraper/api/meta.json",
        "https://omitnomis.github.io/ShareSansarScraper/api/symbols.json",
        "https://omitnomis.github.io/ShareSansarScraper/api/latest.json",
    ],
}

GITHUB_REPOS = {
    "jaljala_history_starter": "jaljala044/nepse-history-starter",
    "jaljala_smc_data": "jaljala044/nepse-smc-data",
    "samirwagle_archive": "SamirWagle/Nepse-All-Scraper",
}
GITHUB_API = "https://api.github.com"


def _safe_name(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", value).strip("._")[:160] or "payload"


def _save(source: str, label: str, content: bytes, url: str, content_type: str = "") -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    folder = ROOT / _safe_name(source) / now.strftime("%Y-%m-%d")
    folder.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(content).hexdigest()
    path = folder / f"{now.strftime('%H%M%S')}_{_safe_name(label)}_{digest[:12]}.bin"
    path.write_bytes(content)
    return {
        "source": source, "label": label, "url": url,
        "retrieved_at_utc": now.isoformat(), "sha256": digest,
        "bytes": len(content), "content_type": content_type,
        "path": str(path.relative_to(ROOT.parent)),
    }


def collect_public_archives(client: httpx.Client, selected: set[str]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for source, urls in SOURCES.items():
        if source not in selected:
            continue
        rights_block = _provider_rights_gate("sharesansar") if source == "sharesansar_archive" else None
        if rights_block:
            records.extend({"source": source, "label": url.rsplit("/", 1)[-1],
                            "url": url, **rights_block} for url in urls)
            continue
        for url in urls:
            label = url.rsplit("/", 1)[-1]
            try:
                response = client.get(url)
                response.raise_for_status()
                if len(response.content) > 30 * 1024 * 1024:
                    raise ValueError("response exceeded 30 MiB safety limit")
                record = _save(source, label, response.content, url,
                               response.headers.get("content-type", ""))
                if source == "sharesansar_archive":
                    record.update(_provider_rights_evidence("sharesansar"))
                records.append(record)
            except Exception as exc:
                records.append({"source": source, "label": label, "url": url,
                                "error": f"{type(exc).__name__}: {exc}"} )
    return records


def collect_user_github_repos(client: httpx.Client, selected: set[str]) -> list[dict[str, Any]]:
    """Download selected data artifacts from the user's public repositories.

    The collector preserves raw files. It does not assume their schema or merge them
    into normalized OHLCV until a separate validator has inspected each format.
    """
    records: list[dict[str, Any]] = []
    for label, repo in GITHUB_REPOS.items():
        if label not in selected:
            continue
        if label == "samirwagle_archive":
            rights_block = _provider_rights_gate(label)
            if rights_block:
                records.append({"source": label, **rights_block})
                continue
        tree_url = f"{GITHUB_API}/repos/{repo}/git/trees/main?recursive=1"
        try:
            revision_response = client.get(f"{GITHUB_API}/repos/{repo}/commits/main", headers={"Accept": "application/vnd.github+json"})
            revision_response.raise_for_status()
            revision = revision_response.json().get("sha", "")
            if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{40}", revision):
                raise ValueError("Invalid immutable source revision")
            tree_url = f"{GITHUB_API}/repos/{repo}/git/trees/{revision}?recursive=1"
            response = client.get(tree_url, headers={"Accept": "application/vnd.github+json"})
            response.raise_for_status()
            tree_payload = response.json()
            if tree_payload.get("truncated") is not False:
                raise ValueError("Source tree completeness not established")
            tree = tree_payload["tree"]
            candidates = []
            for item in tree:
                path = item.get("path", "")
                if item.get("type") != "blob":
                    continue
                lower = path.lower()
                if label == "samirwagle_archive":
                    wanted = (
                        lower == "data/company_list.json"
                        or (lower.startswith("data/indices/") and lower.endswith(".csv"))
                        or (lower.startswith("data/floorsheet/") and lower.endswith((".csv", ".json")))
                    )
                else:
                    wanted = (
                        lower.endswith((".csv", ".json", ".txt", ".xlsx", ".parquet"))
                        and (
                            "scanner_inputs/" in lower
                            or "historical_imports/" in lower
                            or "03_stock_charts_ohlcv/" in lower
                            or "02_floorsheet_daily/" in lower
                            or "01_market_indices/" in lower
                            or "00_daily_eod_prices/" in lower
                            or lower in {
                                "ai_upload_package.txt",
                                "nepse_final_capital_safe_setups.csv",
                                "nepse_kheladi_20d_floorsheet_intel.csv",
                                "intraday_buy_alerts.txt",
                            }
                        )
                    )
                if wanted and int(item.get("size", 0)) <= 30 * 1024 * 1024:
                    candidates.append((path, item.get("size", 0), item.get("sha", "")))
            if label == "samirwagle_archive":
                floor_files = sorted((p, s, b) for p, s, b in candidates if "data/floorsheet/" in p)
                keep = {p for p, _, _ in floor_files[-10:]}
                candidates = [(p, s, b) for p, s, b in candidates
                              if "data/floorsheet/" not in p or p in keep]
            for path, size, blob in candidates:
                raw_url = f"https://raw.githubusercontent.com/{repo}/{revision}/{quote(path, safe='/')}"
                try:
                    file_response = client.get(raw_url)
                    file_response.raise_for_status()
                    if len(file_response.content) > 30 * 1024 * 1024:
                        raise ValueError("file exceeded 30 MiB safety limit")
                    content = file_response.content
                    git_blob = hashlib.sha1(f"blob {len(content)}\0".encode("ascii") + content).hexdigest()
                    if len(content) != size or git_blob != blob:
                        raise ValueError("Source blob identity or size mismatch")
                    record = _save(label, path, content, raw_url,
                                   file_response.headers.get("content-type", ""))
                    record.update(repository=repo, commit_sha=revision, source_file=path,
                                  source_file_sha256=record["sha256"], git_blob_sha=blob,
                                  canonical_training_allowed=False, eligibility_review_required=True)
                    if label == "samirwagle_archive":
                        record.update(_provider_rights_evidence(label))
                    records.append(record)
                except Exception as exc:
                    records.append({"source": label, "label": path, "url": raw_url,
                                    "error": f"{type(exc).__name__}: {exc}"})
        except Exception as exc:
            records.append({"source": label, "url": tree_url,
                            "error": f"{type(exc).__name__}: {exc}"})
    return records


def collect_configured_provider(
    client: httpx.Client, name: str, data_type: str, *,
    equities: list[dict] | None = None, session_dates: list[str] | None = None,
    period_start: str | None = None, period_end: str | None = None,
) -> list[dict[str, Any]]:
    """Capture provider-documented per-equity charts or per-session floorsheets.

    URL templates may use only {symbol}, {security_id}, {date}, {from}, {to}.
    A bulk archive URL can be supplied instead. No endpoint/query is invented.
    """
    if data_type not in {"floorsheet", "chart"}:
        raise ValueError("data_type must be floorsheet or chart")
    rights_block = _provider_rights_gate(name)
    if rights_block:
        return [{"source": name, "data_type": data_type, **rights_block}]
    prefix = re.sub(r"[^A-Z0-9]", "_", name.upper())
    template = os.getenv(f"{prefix}_{data_type.upper()}_URL_TEMPLATE", "").strip()
    bulk_url = os.getenv(f"{prefix}_{data_type.upper()}_DATA_URL", "").strip()
    if not template and not bulk_url:
        return [{"source": name, "data_type": data_type, "status": "BLOCKED_ACCESS",
                 "required": f"{prefix}_{data_type.upper()}_URL_TEMPLATE or {prefix}_{data_type.upper()}_DATA_URL"}]
    token = os.getenv(f"{prefix}_API_TOKEN", "").strip()
    api_key = os.getenv(f"{prefix}_API_KEY", "").strip()
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    if api_key:
        headers["X-Api-Key"] = api_key
    targets: list[tuple[str, dict[str, str]]] = []
    if template:
        fields = set(re.findall(r"\{([a-z_]+)\}", template))
        allowed = {"symbol", "security_id", "date", "from", "to"}
        if not fields <= allowed:
            return [{"source": name, "data_type": data_type, "status": "BLOCKED_ACCESS",
                     "error": "unsupported_url_template_placeholder"}]
        permitted_for_type = ({"symbol", "security_id", "from", "to"} if data_type == "chart"
                              else {"date", "symbol", "security_id", "from", "to"})
        if not fields <= permitted_for_type or (data_type == "floorsheet" and "date" in fields and "symbol" in fields):
            return [{"source": name, "data_type": data_type, "status": "BLOCKED_ACCESS",
                     "error": "template_placeholders_conflict_with_data_type"}]
        if data_type == "chart" and "symbol" in fields:
            if not equities:
                return [{"source": name, "data_type": data_type, "status": "BLOCKED_DEPENDENCY",
                         "error": "complete_equity_universe_required_for_per_symbol_chart_capture"}]
            for equity in equities:
                values = {"symbol": str(equity["symbol"]), "security_id": str(equity["security_id"]),
                          "from": period_start or "", "to": period_end or ""}
                targets.append((str(equity["symbol"]), values))
        elif data_type == "floorsheet" and "date" in fields:
            if not session_dates:
                return [{"source": name, "data_type": data_type, "status": "BLOCKED_DEPENDENCY",
                         "error": "exchange_verified_session_calendar_required_for_daily_floorsheet_capture"}]
            for day in session_dates:
                targets.append((day, {"date": day, "from": period_start or "", "to": period_end or ""}))
        elif "symbol" in fields:
            if not equities:
                return [{"source": name, "data_type": data_type, "status": "BLOCKED_DEPENDENCY",
                         "error": "complete_equity_universe_required_for_per_symbol_capture"}]
            for equity in equities:
                targets.append((str(equity["symbol"]), {
                    "symbol": str(equity["symbol"]), "security_id": str(equity["security_id"]),
                    "from": period_start or "", "to": period_end or "",
                }))
        else:
            targets.append(("bulk_archive", {"from": period_start or "", "to": period_end or ""}))
    else:
        targets.append(("bulk_archive", {"from": period_start or "", "to": period_end or ""}))

    records = []
    for label, values in targets:
        try:
            url = template.format(**values) if template else bulk_url
            if not url.startswith("https://"):
                raise ValueError("provider URL must use HTTPS")
            response = client.get(url, headers=headers)
            response.raise_for_status()
            if len(response.content) > 250 * 1024 * 1024:
                raise ValueError("response exceeded 250 MiB safety limit")
            saved = _save(name, f"{data_type}_{label}", response.content, url,
                          response.headers.get("content-type", ""))
            saved.update(_provider_rights_evidence(name))
            records.append({**saved, "data_type": data_type,
                            "equity_symbol": label if data_type == "chart" or "symbol" in values else None,
                            "session_date": label if data_type == "floorsheet" and "date" in values else None,
                            "status": "PARTIAL_EVIDENCED",
                            "note": "Raw payload captured; parsed coverage and completeness remain to be validated."})
        except Exception as exc:
            records.append({"source": name, "data_type": data_type, "target": label,
                            "status": "BLOCKED_ACCESS", "url": template or bulk_url,
                            "error": f"{type(exc).__name__}: {exc}"})
    return records



def collect_sharesansar_public_chart_archive(
    client: httpx.Client, equities: list[dict] | None,
) -> list[dict[str, Any]]:
    """Capture the documented public ShareSansar-derived per-symbol chart archive."""
    rights_block = _provider_rights_gate("sharesansar")
    if rights_block:
        return [{"source": "sharesansar", "data_type": "chart", **rights_block}]
    if not equities:
        return [{"source": "sharesansar", "data_type": "chart",
                 "status": "BLOCKED_DEPENDENCY",
                 "required": "complete equity universe with symbol and security_id"}]
    records = []
    base = "https://omitnomis.github.io/ShareSansarScraper/api/history/{symbol}.json"
    for equity in equities:
        symbol = str(equity["symbol"]).strip().upper()
        url = base.format(symbol=symbol)
        try:
            response = client.get(url)
            response.raise_for_status()
            if len(response.content) > 250 * 1024 * 1024:
                raise ValueError("response exceeded 250 MiB safety limit")
            saved = _save("sharesansar", f"chart_history_{symbol}", response.content, url,
                          response.headers.get("content-type", ""))
            saved.update(_provider_rights_evidence("sharesansar"))
            records.append({**saved, "data_type": "chart", "equity_symbol": symbol,
                            "security_id": str(equity["security_id"]),
                            "status": "PARTIAL_EVIDENCED",
                            "note": "Public ShareSansar-derived history captured; filter five-year period and validate coverage/fields."})
        except Exception as exc:
            records.append({"source": "sharesansar", "data_type": "chart",
                            "equity_symbol": symbol, "url": url,
                            "status": "BLOCKED_ACCESS",
                            "error": f"{type(exc).__name__}: {exc}"})
    return records


def collect(sources: list[str] | None = None, *, as_of_date: str | None = None,
            equities: list[dict] | None = None,
            session_dates: list[str] | None = None) -> dict[str, Any]:
    from app.historical_market_data_policy import (
        PROVIDERS, REFERENCE_PROVIDERS, DIAGNOSTIC_PROVIDERS,
        build_five_year_collection_plan,
    )
    available = set(SOURCES) | set(GITHUB_REPOS) | set(PROVIDERS) | set(REFERENCE_PROVIDERS) | set(DIAGNOSTIC_PROVIDERS) | {
        "hamroshare", "nepsepy", "nepse_client", "nepse_data_api", "nepse_link"
    }
    selected = set(sources or available)
    unknown = selected - available
    if unknown:
        raise ValueError("Unknown sources: " + ", ".join(sorted(unknown)))
    plan = None
    period_start = period_end = None
    if as_of_date is not None or equities is not None:
        if as_of_date is None or equities is None:
            raise ValueError("as_of_date and complete equities universe must be supplied together")
        plan = build_five_year_collection_plan(as_of_date=as_of_date, equities=equities,
                                               session_dates=session_dates)
        period_start, period_end = plan["period_start"], plan["period_end"]
    if session_dates is not None:
        if not isinstance(session_dates, list) or any(not isinstance(day, str) for day in session_dates):
            raise ValueError("session_dates must be a list of ISO dates")
        from datetime import date
        for day in session_dates:
            if date.fromisoformat(day).isoformat() != day:
                raise ValueError("session_dates must be zero-padded ISO dates")
        if len(session_dates) != len(set(session_dates)):
            raise ValueError("session_dates must not contain duplicates")
    records: list[dict[str, Any]] = []
    with httpx.Client(timeout=TIMEOUT, headers=HEADERS, follow_redirects=True) as client:
        records.extend(collect_public_archives(client, selected))
        records.extend(collect_user_github_repos(client, selected))
        if "sharesansar" in selected:
            records.extend(collect_sharesansar_public_chart_archive(client, equities))
        for name in (*PROVIDERS, *REFERENCE_PROVIDERS, *DIAGNOSTIC_PROVIDERS):
            if name in selected:
                for data_type in ("floorsheet", "chart"):
                    records.extend(collect_configured_provider(
                        client, name, data_type, equities=equities,
                        session_dates=session_dates, period_start=period_start,
                        period_end=period_end))
        for name in ("hamroshare", "nepsepy", "nepse_client", "nepse_data_api", "nepse_link"):
            if name in selected:
                for data_type in ("floorsheet", "chart"):
                    records.extend(collect_configured_provider(
                        client, name, data_type, equities=equities,
                        session_dates=session_dates, period_start=period_start,
                        period_end=period_end))
    manifest = {
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
        "mode": "read_only_five_year_raw_collection",
        "collection_plan": plan,
        "session_calendar_count": len(session_dates or []),
        "records": records,
        "note": "Raw snapshots only; five-year coverage, lineage and two-source matching must pass before COMPLETE_EVIDENCED.",
    }
    manifest_dir = ROOT / "manifests"
    manifest_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = manifest_dir / f"collection_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    manifest["manifest_path"] = str(manifest_path.relative_to(ROOT.parent))
    return manifest
