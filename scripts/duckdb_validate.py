#!/usr/bin/env python3
"""Validate a DuckDB database file without PRAGMA integrity_check.

Checks: file exists/non-empty, opens read-only, schema is queryable,
every table is accessible, and every table is fully scannable.
With --counts, emits JSON {table: row_count} for pre/post-restore
logical-equivalence comparison.

Usage: duckdb_validate.py <path> [--counts]
Exit 0 on success, 2 on any failure.
"""
import json, sys
from pathlib import Path

def fail(msg):
    print(f"DUCKDB-INVALID: {msg}", file=sys.stderr)
    sys.exit(2)

def main():
    if len(sys.argv) < 2:
        fail("usage: duckdb_validate.py <path> [--counts]")
    path = Path(sys.argv[1])
    want_counts = "--counts" in sys.argv
    if not path.is_file() or path.stat().st_size == 0:
        fail(f"missing or empty: {path}")
    try:
        import duckdb
    except ImportError:
        fail("duckdb module unavailable")
    try:
        con = duckdb.connect(str(path), read_only=True)
    except Exception as e:
        fail(f"cannot open read-only: {e}")
    try:
        tables = [r[0] for r in con.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema='main' ORDER BY table_name").fetchall()]
        if not tables:
            fail("no tables in main schema")
        counts = {}
        for t in tables:
            # Explicit column list — COLUMNS(*) expansion is unreliable.
            cols = [r[0] for r in con.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema='main' AND table_name=? "
                "ORDER BY ordinal_position", [t]).fetchall()]
            if not cols:
                fail(f"table {t} has no columns")
            collist = ",".join(f'"{c}"' for c in cols)
            # sum-of-hash mod two primes preserves duplicate multiplicity
            # (bit_xor would cancel identical rows); count catches appends.
            n, s1, s2 = con.execute(
                f'SELECT count(*), '
                f'coalesce(sum(hash({collist}) % 1000000007),0), '
                f'coalesce(sum(hash({collist}) % 1000000009),0) '
                f'FROM "{t}"').fetchone()
            con.execute(f'SELECT * FROM "{t}" LIMIT 0').fetchall()
            counts[t] = {"count": n, "digest": f"{s1}:{s2}"}
        con.close()
    except SystemExit:
        raise
    except Exception as e:
        fail(f"scan failed: {e}")
    if want_counts:
        print(json.dumps(counts, sort_keys=True))
    else:
        print(f"DUCKDB-OK tables={len(tables)} rows={sum(v['count'] for v in counts.values())}")

if __name__ == "__main__":
    main()
