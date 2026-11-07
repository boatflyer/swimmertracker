"""Measure Group Times handlers/repositories on an isolated private backup."""
from __future__ import annotations

import argparse
from collections import defaultdict
from functools import wraps
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import statistics
import tempfile
import time
from types import SimpleNamespace

import benchmark_individual_times as benchmark


def summary(values):
    return {"median": statistics.median(values), "range": [min(values), max(values)]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--club", required=True)
    parser.add_argument("--account-id", type=int, required=True)
    parser.add_argument("--season", default="29:Y")
    parser.add_argument("--gender", default="M")
    parser.add_argument("--age-group", default="15-16")
    parser.add_argument("--runs", type=int, default=10)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--save-expected", type=Path)
    parser.add_argument("--expected", type=Path)
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be positive")
    from swimresults.shared.paths import PROJECT_ROOT

    def fingerprint():
        digest = hashlib.sha256()
        for folder in ("src", "static", "templates", "migrations"):
            for path in sorted((PROJECT_ROOT / folder).rglob("*")):
                if path.is_file() and "__pycache__" not in path.parts:
                    digest.update(str(path.relative_to(PROJECT_ROOT)).encode())
                    digest.update(path.read_bytes())
        return digest.hexdigest()

    source = fingerprint()
    expected = json.loads(args.expected.read_text()) if args.expected else {}
    with tempfile.TemporaryDirectory(prefix="swimresults-group-times-") as temporary:
        snapshot = Path(temporary) / "snapshot.sqlite"
        with sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True) as original:
            with sqlite3.connect(snapshot) as copy:
                original.backup(copy)
        snapshot.chmod(0o600)
        app, client = benchmark.application(SimpleNamespace(
            database=str(snapshot), club=args.club, account_id=args.account_id,
        ))
        from swimresults.results.groups import service, options
        current = None
        plans = {}

        def instrument(module, name, label):
            original = getattr(module, name)

            @wraps(original)
            def wrapped(connection, *values, **kwargs):
                if current is None and label not in plans:
                    statements = []
                    connection.set_trace_callback(statements.append)
                    try:
                        result = original(connection, *values, **kwargs)
                    finally:
                        connection.set_trace_callback(None)
                    plans[label] = []
                    for sql in statements:
                        if sql.lstrip().upper().startswith(("SELECT", "WITH")):
                            plan = [str(row[3]) for row in connection.execute("EXPLAIN QUERY PLAN " + sql)]
                            plans[label].append({"sql_sha256": hashlib.sha256(sql.encode()).hexdigest(), "nodes": plan})
                    return result
                started = time.perf_counter()
                result = original(connection, *values, **kwargs)
                if current is not None:
                    current[label + ".ms"] += (time.perf_counter() - started) * 1000
                    current[label + ".calls"] += 1
                    current[label + ".rows"] += len(result)
                return result

            setattr(module, name, wrapped)

        instrument(options, "fetch_spreadsheet_season_courses", "options")
        for name, label in (
            ("fetch_spreadsheet_rows", "current"),
            ("fetch_previous_best_rows", "previous"),
            ("fetch_spreadsheet_roster_rows", "roster"),
            ("fetch_spreadsheet_planned_meets", "meets"),
            ("fetch_spreadsheet_planned_entries", "entries"),
        ):
            instrument(service, name, label)
        report = {"source_sha256": source, "runs": args.runs, "requests": {}, "plans": plans}
        prefix = f"/club/{args.club}/api/v1/reports/group-times"
        for label, url in (("options", prefix + "/options"), ("report", prefix)):
            query = {} if label == "options" else {
                "season": args.season, "gender": args.gender, "age_group": args.age_group,
            }
            warm = client.get(url, query_string=query)
            assert warm.status_code == 200, (label, warm.status_code)
            data = warm.json["data"]
            if label in expected:
                assert data == expected[label], "Complete baseline projection changed"
            else:
                expected[label] = data
            samples = []
            for _ in range(args.runs):
                current = defaultdict(float)
                started = time.perf_counter()
                response = client.get(url, query_string=query)
                current["handler.ms"] = (time.perf_counter() - started) * 1000
                samples.append(dict(current))
                current = None
                assert response.status_code == 200
                assert "no-store" in response.headers["Cache-Control"]
                assert response.json["data"] == expected[label]
            keys = set().union(*samples)
            report["requests"][label] = {
                "samples": samples,
                "summary": {key: summary([sample.get(key, 0) for sample in samples]) for key in sorted(keys)},
                "data_sha256": hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest(),
                "rows": len(data["seasons"] if label == "options" else data["athletes"]),
            }
        with sqlite3.connect(snapshot) as connection:
            report["dataset"] = {table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in (
                "clubs", "result_facts", "result_sources", "rosters", "roster_members",
            )}
        assert fingerprint() == source, "Source changed during measurement"
        args.output.write_text(json.dumps(report, indent=2))
        if args.save_expected:
            with os.fdopen(os.open(args.save_expected, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as stream:
                json.dump(expected, stream)
        for label, item in report["requests"].items():
            print(label, item["summary"]["handler.ms"], flush=True)


if __name__ == "__main__":
    main()
