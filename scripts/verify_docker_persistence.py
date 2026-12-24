#!/usr/bin/env python3
"""Disposable Docker-volume persistence drill for the NEPSE API.

Run from the repository root against a disposable Compose deployment. This
writes one synthetic symbol and intentionally does not delete the imported row.
Do not run against a production database.
"""
from __future__ import annotations

import json
import os
import secrets
import subprocess
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:" + os.environ.get("NEPSE_API_PORT", "8000")
SYMBOL = "P4" + secrets.token_hex(4).upper()
CSV = (
    "symbol,date,open,high,low,close,volume\n"
    f"{SYMBOL},2025-01-02,100,105,99,103,1234\n"
)


def request(path: str, *, method: str = "GET", data: bytes | None = None,
            headers: dict[str, str] | None = None):
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=headers or {})
    with urllib.request.urlopen(req, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def wait_healthy(timeout_seconds: int = 60) -> None:
    deadline = time.monotonic() + timeout_seconds
    last_error = "health endpoint did not become ready"
    while time.monotonic() < deadline:
        try:
            if request("/health").get("status") == "ok":
                return
        except Exception as exc:  # service may be restarting
            last_error = str(exc)
        time.sleep(2)
    raise RuntimeError(f"API failed to become healthy: {last_error}")


def get_expected_row() -> dict:
    secret = os.environ.get("NEPSE_PROXY_SECRET", "")
    payload = request(f"/v1/data/{SYMBOL}", headers={
        "x-nepse-proxy-secret": secret,
        "x-nepse-subject": "ci-persistence-admin",
    })
    rows = payload.get("rows", [])
    if len(rows) != 1:
        raise AssertionError(f"expected exactly one stored row, got {len(rows)}")
    row = rows[0]
    expected = {
        "date": "2025-01-02", "open": 100.0, "high": 105.0,
        "low": 99.0, "close": 103.0, "volume": 1234,
    }
    normalized = dict(row)
    normalized["date"] = str(normalized.get("date", ""))[:10]
    if normalized != expected:
        raise AssertionError(f"stored row differs: {normalized!r}")
    return normalized


def private_request(path, *, headers, method="GET", payload=None):
    return request(path, method=method, headers={
        **headers, "Content-Type": "application/json",
    }, data=None if payload is None else json.dumps(payload).encode("utf-8"))


def verify_private_state(headers, other, portfolio_id, transaction, key):
    if private_request("/v1/account/watchlist", headers=headers) != {"symbols": [SYMBOL]}:
        raise AssertionError("owner watchlist was not preserved")
    if private_request("/v1/account/watchlist", headers=other) != {"symbols": []}:
        raise AssertionError("watchlist leaked across owners")
    ledger = private_request(f"/v1/portfolios/{portfolio_id}/transactions", headers=headers)
    if ledger.get("portfolio_id") != portfolio_id or ledger.get("transactions") != [transaction]:
        raise AssertionError("portfolio ledger changed")
    recovered = private_request("/v1/portfolios/transactions/reconcile-ledger",
                                headers=headers, method="POST",
                                payload={"idempotency_key": key})
    if recovered.get("transaction") != transaction or recovered.get("transactions") != [transaction]:
        raise AssertionError("retry identity was not preserved")
    for path, auth, method, payload, status in (
        (f"/v1/portfolios/{portfolio_id}/transactions", other, "GET", None, 404),
        ("/v1/portfolios/transactions/reconcile-ledger", other, "POST",
         {"idempotency_key": key}, 404),
        ("/v1/account/watchlist", {}, "GET", None, 401),
    ):
        try:
            private_request(path, headers=auth, method=method, payload=payload)
        except urllib.error.HTTPError as exc:
            if exc.code != status:
                raise AssertionError(f"expected HTTP {status}, got {exc.code}") from exc
        else:
            raise AssertionError(f"expected HTTP {status}")


def verify_disposable_volume():
    project = os.environ.get("COMPOSE_PROJECT_NAME", "")
    volume = os.environ.get("NEPSE_DATA_VOLUME", "")
    if not project.startswith("nepse-drill-") or volume != project:
        raise RuntimeError("explicit isolated drill project and volume required")
    if os.environ.get("NEPSE_DRILL_FRESH") != "1":
        raise RuntimeError("fresh-volume preflight required")
    config = json.loads(subprocess.check_output(
        ["docker", "compose", "config", "--format", "json"], text=True))
    if config["volumes"]["nepse-data"]["name"] != volume:
        raise RuntimeError("unexpected configured volume")
    container = subprocess.check_output(
        ["docker", "compose", "ps", "-q", "nepse-api"], text=True).strip()
    if not container:
        raise RuntimeError("drill container not running")
    details = json.loads(subprocess.check_output(
        ["docker", "inspect", container], text=True))[0]
    mounts = [m for m in details["Mounts"] if m["Destination"] == "/var/lib/nepse"]
    if len(mounts) != 1 or mounts[0].get("Name") != volume:
        raise RuntimeError("unexpected actual database volume")
    labels = json.loads(subprocess.check_output(
        ["docker", "volume", "inspect", volume], text=True))[0].get("Labels") or {}
    if labels.get("com.docker.compose.project") != project:
        raise RuntimeError("volume is not owned by drill project")


def main() -> None:
    verify_disposable_volume()
    secret = os.environ.get("NEPSE_PROXY_SECRET", "")
    if len(secret) < 32:
        raise RuntimeError("disposable Compose proxy credential is required")
    subprocess.run(["docker", "compose", "config", "--quiet"], check=True)
    wait_healthy()

    headers = {
        "x-nepse-proxy-secret": secret,
        "x-nepse-subject": "ci-persistence-admin",
    }
    boundary = "----nepse-p428-" + secrets.token_hex(12)
    body = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="file"; filename="persistence-smoke.csv"\r\n'
        "Content-Type: text/csv\r\n\r\n"
        f"{CSV}\r\n"
        f"--{boundary}--\r\n"
    ).encode("utf-8")
    imported = request(
        "/v1/ingest/csv", method="POST", data=body,
        headers={
            **headers,
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "X-Source-Label": "p4_29_synthetic_persistence_smoke",
        },
    )
    if imported.get("rows_accepted") != 1 or SYMBOL not in imported.get("symbols", []):
        raise AssertionError(f"unexpected ingest response: {imported!r}")

    headers = {**headers, "x-nepse-subject": "persistence-" + SYMBOL}
    other = {**headers, "x-nepse-subject": "other-" + SYMBOL}
    private_request("/v1/account/watchlist", headers=headers, method="PUT",
                    payload={"symbols": [SYMBOL]})
    portfolio = private_request("/v1/portfolios", headers=headers, method="POST",
                                payload={"name": "Synthetic persistence"})
    portfolio_id = portfolio["id"]
    key = secrets.token_hex(16)
    transaction = private_request(f"/v1/portfolios/{portfolio_id}/transactions",
        headers=headers, method="POST", payload={"symbol": SYMBOL, "side": "BUY",
        "quantity": "2", "price": "100", "fees": "1", "trade_date": "2025-01-02",
        "idempotency_key": key})
    verify_private_state(headers, other, portfolio_id, transaction, key)

    before = get_expected_row()
    subprocess.run(["docker", "compose", "restart", "nepse-api"], check=True)
    wait_healthy()
    after = get_expected_row()
    if before != after:
        raise AssertionError("stored row changed after container restart")

    verify_private_state(headers, other, portfolio_id, transaction, key)
    subprocess.run(["docker", "compose", "up", "--detach", "--force-recreate",
                    "nepse-api"], check=True)
    wait_healthy()
    if get_expected_row() != before:
        raise AssertionError("DuckDB row changed after container recreation")
    verify_private_state(headers, other, portfolio_id, transaction, key)

    print(json.dumps({
        "status": "restart_and_recreate_persistence_passed",
        "sqlite_portfolio_and_watchlist": "PASS",
        "owner_isolation": "PASS",
        "symbol": SYMBOL,
        "batch_id": imported.get("batch_id"),
        "rows_accepted": imported.get("rows_accepted"),
        "row_before_restart": before,
        "row_after_restart": after,
        "production_eligible": False,
        "note": "Synthetic single-container restart/recreation only; not host-loss or cloud durability.",
    }, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
