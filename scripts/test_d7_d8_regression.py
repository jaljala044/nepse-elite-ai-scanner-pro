#!/usr/bin/env python3
"""Run the real isolated T05/T06 generation lifecycle qualification.

The former D7/D8 script compared storage.DATA before and after printing
hypothetical operations; it did not execute activation or rollback. Keep this
compatibility entrypoint, but delegate to the companion harness that performs
real isolated DuckDB import, activation, readback, rollback and restart checks.
"""
import subprocess
import sys
from pathlib import Path


def main() -> int:
    harness = Path(__file__).with_name("qualify_t05_t06.py")
    if not harness.is_file():
        print(f"FAIL qualification harness missing: {harness}", file=sys.stderr)
        return 2
    return subprocess.run(
        [sys.executable, str(harness), *sys.argv[1:]],
        check=False,
    ).returncode


if __name__ == "__main__":
    raise SystemExit(main())
