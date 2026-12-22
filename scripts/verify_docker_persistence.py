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

BASE = "http://127.0.0.1:8000"
SYMBOL = "P4" + secrets.token_hex(4).upper()
CSV = (
    "symbol,date,open,high,low,close,volume\n"
    f"{SYMBOL},2025-01-02,100,105,99,103,1234\n"
)


def request(path: str, *, method: str = "GET", data: bytes | None = None,
            headers: dict[str, str] | None = None):
    request_headers = dict(headers or {})
    if path != "/health":
        request_headers["X-NEPSE-Proxy-Secret"] = os.environ["NEPSE_PERSISTENCE_PROXY_SECRET"]
        request_headers["X-NEPSE-Subject"] = os.environ["NEPSE_PERSISTENCE_SUBJECT"]
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=request_headers)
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
    payload = request(f"/v1/data/{SYMBOL}")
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




def compose_exec(command: str) -> str:
    result = subprocess.run(
        ["docker", "compose", "exec", "-T", "nepse-api", "sh", "-c", command],
        check=True, capture_output=True, text=True,
    )
    return result.stdout.strip()


def private_volume_identity() -> tuple[int, int]:
    """Require a fresh named volume to be private and service-owned."""
    uid, gid, mode, owner_uid, owner_gid = map(
        int, compose_exec(
            "printf '%s\\n' \"$(id -u)\" \"$(id -g)\"; "
            "stat -c '%a %u %g' /var/lib/nepse"
        ).split()
    )
    if uid != 10001 or gid != 10001:
        raise AssertionError(
            f"container must run as dedicated non-root UID/GID 10001; got {uid}:{gid}"
        )
    if (mode, owner_uid, owner_gid) != (700, uid, gid):
        raise AssertionError(
            f"volume directory must be service-owned mode 0700; "
            f"service={uid}:{gid} directory={owner_uid}:{owner_gid} mode={mode:o}"
        )
    return uid, gid


def assert_portfolio_store_private(uid: int, gid: int) -> None:
    mode, owner_uid, owner_gid = map(
        int, compose_exec(
            "stat -c '%a %u %g' /var/lib/nepse/portfolios.sqlite3"
        ).split()
    )
    if (mode, owner_uid, owner_gid) != (600, uid, gid):
        raise AssertionError(
            f"portfolio DB must be service-owned mode 0600; "
            f"service={uid}:{gid} file={owner_uid}:{owner_gid} mode={mode:o}"
        )


def assert_accounts_store_private(uid: int, gid: int) -> None:
    mode, owner_uid, owner_gid = map(
        int, compose_exec(
            "stat -c '%a %u %g' /var/lib/nepse/accounts.sqlite3"
        ).split()
    )
    if (mode, owner_uid, owner_gid) != (600, uid, gid):
        raise AssertionError(
            f"account DB must be service-owned mode 0600; "
            f"service={uid}:{gid} file={owner_uid}:{owner_gid} mode={mode:o}"
        )


def verify_existing_unsafe_volume_refused() -> None:
    """An existing shared volume must be refused, never silently chmodded."""
    subprocess.run(
        ["docker", "compose", "exec", "-T", "nepse-api",
         "chmod", "0755", "/var/lib/nepse"], check=True,
    )
    try:
        try:
            request("/v1/portfolios")
        except urllib.error.HTTPError as exc:
            if exc.code != 503:
                raise AssertionError(
                    f"unsafe existing volume should fail closed with 503, got {exc.code}"
                ) from exc
        else:
            raise AssertionError("unsafe existing volume unexpectedly allowed private DB access")
        mode = int(compose_exec("stat -c '%a' /var/lib/nepse"))
        if mode != 755:
            raise AssertionError(
                f"service silently changed existing volume mode: expected 755, got {mode:o}"
            )
    finally:
        # Restore only this disposable CI volume for the remaining restart drill.
        subprocess.run(
            ["docker", "compose", "exec", "-T", "nepse-api",
             "chmod", "0700", "/var/lib/nepse"], check=True,
        )


def main() -> None:
    subprocess.run(["docker", "compose", "config", "--quiet"], check=True)
    wait_healthy()

    # Fresh-volume security and authenticated SQLite bootstrap.
    service_uid, service_gid = private_volume_identity()
    portfolio = request(
        "/v1/portfolios", method="POST",
        data=json.dumps({"name": f"Persistence {SYMBOL}"}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    portfolio_id = portfolio.get("id")
    if not portfolio_id:
        raise AssertionError(f"portfolio bootstrap returned no id: {portfolio!r}")
    listed = request("/v1/portfolios").get("portfolios", [])
    if not any(item.get("id") == portfolio_id for item in listed):
        raise AssertionError("authenticated portfolio read did not return created portfolio")
    assert_portfolio_store_private(service_uid, service_gid)
    request("/v1/account/watchlist")  # initializes the authenticated private account store
    assert_accounts_store_private(service_uid, service_gid)
    verify_existing_unsafe_volume_refused()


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
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "X-Source-Label": "p4_29_synthetic_persistence_smoke",
        },
    )
    if imported.get("rows_accepted") != 1 or SYMBOL not in imported.get("symbols", []):
        raise AssertionError(f"unexpected ingest response: {imported!r}")

    before = get_expected_row()
    subprocess.run(["docker", "compose", "restart", "nepse-api"], check=True)
    wait_healthy()
    after = get_expected_row()
    persisted = request("/v1/portfolios").get("portfolios", [])
    if not any(item.get("id") == portfolio_id for item in persisted):
        raise AssertionError("authenticated portfolio row did not survive container restart")
    assert_portfolio_store_private(service_uid, service_gid)
    if before != after:
        raise AssertionError("stored row changed after container restart")

    print(json.dumps({
        "status": "restart_persistence_and_private_volume_passed",
        "portfolio_id": portfolio_id,
        "volume_owner": f"{service_uid}:{service_gid}",
        "volume_mode": "0700",
        "portfolio_db_mode": "0600",
        "symbol": SYMBOL,
        "batch_id": imported.get("batch_id"),
        "rows_accepted": imported.get("rows_accepted"),
        "row_before_restart": before,
        "row_after_restart": after,
        "production_eligible": False,
        "note": "Synthetic single-container restart test only; not a host-loss or cloud durability test.",
    }, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
