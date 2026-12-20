#!/usr/bin/env python3
"""Agent 12 Phase 7 — genuine foreign-UID isolation feasibility probe.

Writes a JSON record of what this host can actually prove. It never simulates
ownership: when a foreign UID cannot be created or adopted, the probe reports
``GENUINE_FOREIGN_UID_UNAVAILABLE`` with the exact reason so the limitation is
carried into the qualification report instead of being hidden.
"""
from __future__ import annotations

import json
import os
import pwd
import shutil
import subprocess
import tempfile
from pathlib import Path


def run(argv, **kwargs):
    try:
        completed = subprocess.run(argv, capture_output=True, text=True,
                                   timeout=30, **kwargs)
        return {"argv": argv, "returncode": completed.returncode,
                "stdout": completed.stdout.strip()[:2000],
                "stderr": completed.stderr.strip()[:2000]}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"argv": argv, "error": f"{type(exc).__name__}: {exc}"}


def subuid_ids(uid: int) -> bool:
    for path in ("/etc/subuid", "/etc/subgid"):
        try:
            lines = Path(path).read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            parts = line.split(":")
            if len(parts) != 3:
                continue
            owner, start, count = parts
            try:
                owner_uid = int(owner) if owner.isdigit() else pwd.getpwnam(owner).pw_uid
                start_id, range_count = int(start), int(count)
            except (KeyError, ValueError):
                continue
            if (owner_uid == uid and start_id >= 0 and range_count > 0
                    and start_id + range_count <= 2**32):
                return True
    return False


def main() -> int:
    uid = os.geteuid()
    capabilities = {}
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("Cap"):
                capabilities[line.split(":")[0]] = line.split(":")[1].strip()
    except OSError:
        capabilities = {"error": "no /proc/self/status"}

    record = {
        "euid": uid,
        "egid": os.getegid(),
        "capabilities": capabilities,
        "subuid_entry_for_euid": subuid_ids(uid),
        "newuidmap": shutil.which("newuidmap"),
        "unshare": shutil.which("unshare"),
        "attempts": {},
    }

    # A user namespace without a subordinate ID range can only map the caller
    # to root; a second, genuinely foreign UID cannot be adopted.
    record["attempts"]["user_namespace_id"] = run(["unshare", "-Ur", "id"])
    with tempfile.TemporaryDirectory() as base:
        target = Path(base) / "owner_probe"
        target.touch(mode=0o600)
        script = (
            "import os, subprocess, sys\n"
            "p = sys.argv[1]\n"
            "open(p, 'w').close()\n"
            "r = subprocess.run(['chown', '1:1', p], capture_output=True, text=True)\n"
            "print(r.returncode, r.stderr.strip())\n"
            "print(os.stat(p).st_uid)\n"
        )
        record["attempts"]["namespace_chown_foreign"] = run(
            ["unshare", "-Ur", "python3", "-c", script, str(target)])
        record["attempts"]["direct_chown_foreign"] = run(
            ["chown", "1:1", str(target)])

    # Filesystem ownership transfer needs CAP_CHOWN or a mapped subordinate
    # range. Both are absent, so genuine cross-account isolation cannot be
    # executed in this sandbox.
    blocked = (
        not record["subuid_entry_for_euid"]
        and "CapEff" in capabilities
        and int(capabilities["CapEff"], 16) == 0
    )
    record["conclusion"] = (
        "GENUINE_FOREIGN_UID_UNAVAILABLE" if blocked else
        "GENUINE_FOREIGN_UID_POSSIBLE_REQUIRES_OPERATOR_PROCEDURE"
    )
    record["limitation"] = (
        "Owner/permission checks for foreign accounts remain simulated in the "
        "unit suite; they must be executed on a host with CAP_CHOWN, a mapped "
        "subordinate range, or a real second account before this control is "
        "qualified as OS-isolation evidence."
    )
    print(json.dumps(record, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
