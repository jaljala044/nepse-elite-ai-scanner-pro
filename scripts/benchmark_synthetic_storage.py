"""Paired synthetic storage benchmark, not a production workload qualification."""
import json
import platform
import sqlite3
import statistics
import tempfile
import time
from pathlib import Path

import duckdb

ROWS = 10000
ROUNDS = 5
DATA = [(i, i % 100, i * 3) for i in range(ROWS)]
EXPECTED = [(group, sum(row[2] for row in DATA if row[1] == group))
            for group in range(100)]
QUERY = "SELECT bucket, SUM(value) FROM records GROUP BY bucket ORDER BY bucket"


def trial(engine, path):
    connect = sqlite3.connect if engine == "sqlite" else duckdb.connect
    con = connect(str(path))
    try:
        con.execute("CREATE TABLE records (id BIGINT PRIMARY KEY, bucket INTEGER, value BIGINT)")
        con.commit()
        start = time.perf_counter()
        con.execute("BEGIN TRANSACTION")
        con.executemany("INSERT INTO records VALUES (?, ?, ?)", DATA)
        con.commit()
        write = time.perf_counter() - start
        assert con.execute(QUERY).fetchall() == EXPECTED
        start = time.perf_counter()
        for _ in range(20):
            assert con.execute(QUERY).fetchall() == EXPECTED
        read = (time.perf_counter() - start) / 20
    finally:
        con.close()
    con = connect(str(path))
    try:
        assert con.execute("SELECT COUNT(*) FROM records").fetchone()[0] == ROWS
        assert con.execute(QUERY).fetchall() == EXPECTED
    finally:
        con.close()
    return {"write_seconds": write, "read_seconds_per_query": read}


def main():
    samples = {"sqlite": [], "duckdb": []}
    with tempfile.TemporaryDirectory(prefix="nepse-synthetic-bench-") as tmp:
        for i in range(ROUNDS):
            order = ("sqlite", "duckdb") if i % 2 == 0 else ("duckdb", "sqlite")
            for engine in order:
                samples[engine].append(trial(engine, Path(tmp) / f"{engine}-{i}.db"))
    report = {engine: {"samples": values, "median": {
        metric: statistics.median(sample[metric] for sample in values)
        for metric in values[0]}} for engine, values in samples.items()}
    print(json.dumps({"scope": "synthetic single-process paired workload",
                      "rows": ROWS, "rounds": ROUNDS,
                      "python": platform.python_version(), "platform": platform.platform(),
                      "sqlite": sqlite3.sqlite_version, "duckdb": duckdb.__version__,
                      "results": report, "reopen_integrity": "PASS",
                      "production_eligible": False}, indent=2))


if __name__ == "__main__":
    main()
