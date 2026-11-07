"""Measure request setup against a private backup; emit aggregate timings only.

Run this same script with PYTHONPATH pointing at each frozen source checkout.
Alternate two blocks of 10 samples per checkout, using the same input snapshot.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from functools import wraps
import hashlib
import json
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
    parser.add_argument("--database", required=True, type=Path)
    parser.add_argument("--club", required=True)
    parser.add_argument("--account-id", required=True, type=int)
    parser.add_argument("--runs", default=10, type=int)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be positive")
    from swimresults.platform import database, club_namespace, schema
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
    with tempfile.TemporaryDirectory(prefix="swimresults-setup-") as temporary:
        snapshot = Path(temporary) / "snapshot.sqlite"
        with sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True) as original:
            with sqlite3.connect(snapshot) as copied:
                original.backup(copied)
        snapshot.chmod(0o600)
        app, client = benchmark.application(SimpleNamespace(
            database=str(snapshot), club=args.club, account_id=args.account_id,
        ))
        prefix = f"/club/{args.club}"
        client.get(prefix + "/meets")
        with client.session_transaction() as session:
            csrf = session["csrf_token"]
        with sqlite3.connect(snapshot) as db:
            club_id = db.execute("SELECT club_id FROM clubs WHERE slug=?", (args.club,)).fetchone()[0]
            meet_id = db.execute("SELECT planned_meet_id FROM club_meets WHERE club_id=? ORDER BY planned_meet_id LIMIT 1", (club_id,)).fetchone()[0]
        mutation_url = prefix + f"/api/v1/meets/{meet_id}"
        fetched = client.get(mutation_url)
        assert fetched.status_code == 200
        revision = fetched.json["data"]["revision"]
        current = None

        def timed(label, function):
            @wraps(function)
            def wrapped(*values, **options):
                if current is None:
                    return function(*values, **options)
                start = time.perf_counter()
                try:
                    return function(*values, **options)
                finally:
                    current[label + ".ms"] += (time.perf_counter() - start) * 1000
                    current[label + ".calls"] += 1
            return wrapped

        class Connection(sqlite3.Connection):
            def execute(self, sql, *values, **options):
                label = None
                if current is not None:
                    if sql.startswith("PRAGMA main.table_info"):
                        label = "introspection"
                    elif sql.startswith("CREATE TEMP VIEW"):
                        label = "views"
                    elif sql.startswith("CREATE TEMP TRIGGER"):
                        label = "triggers"
                    elif sql.startswith("DROP "):
                        label = "drops"
                return timed(label, super().execute)(sql, *values, **options) if label else super().execute(sql, *values, **options)

        original_connect = sqlite3.connect

        def connect(*values, **options):
            options.setdefault("factory", Connection)
            return timed("file_open", original_connect)(*values, **options)

        sqlite3.connect = connect
        for module, name, label in (
            (database, "configure_sqlite_runtime", "runtime"),
            (database, "assert_schema_current", "schema"),
            (database, "install_club_namespace", "namespace"),
            (schema, "migration_files", "release_scan"),
        ):
            setattr(module, name, timed(label, getattr(module, name)))
        for name in ("_generic_write_triggers", "_results_write_triggers", "_legacy_results_write_triggers"):
            if hasattr(club_namespace, name):
                setattr(club_namespace, name, timed("trigger_builders", getattr(club_namespace, name)))
        app.config["CONNECT_RESULTS_DB"] = timed("connection", app.config["CONNECT_RESULTS_DB"])
        results = {}
        for label, url in (
            ("dashboard", prefix + "/api/v1/reports/dashboard"),
            ("meets", prefix + "/api/v1/meets?limit=100"),
            ("roster", prefix + "/api/v1/athletes"),
            ("mutation", mutation_url),
        ):
            def visit():
                nonlocal revision
                if label == "mutation":
                    response = client.patch(url, json={"notes": "Setup benchmark"}, headers={
                        "X-CSRF-Token": csrf, "Idempotency-Key": str(time.monotonic_ns()),
                        "If-Match": revision,
                    })
                    assert response.status_code == 200, response.status_code
                    revision = response.json["data"]["revision"]
                    assert response.json["data"]["notes"] == "Setup benchmark"
                    return response
                return client.get(url)

            warmup = visit()
            assert warmup.status_code == 200, (label, warmup.status_code)
            expected = warmup.json["data"]
            samples = []
            for _ in range(args.runs):
                current = defaultdict(float)
                start = time.perf_counter()
                response = visit()
                current["handler.ms"] = (time.perf_counter() - start) * 1000
                samples.append(dict(current))
                current = None
                assert response.status_code == 200
                assert "no-store" in response.headers["Cache-Control"]
                if label != "mutation":
                    assert response.json["data"] == expected
            keys = set().union(*samples)
            results[label] = {
                "samples": samples,
                "summary": {key: summary([sample.get(key, 0) for sample in samples]) for key in sorted(keys)},
            }
            if label != "mutation":
                results[label]["data_sha256"] = hashlib.sha256(json.dumps(expected, sort_keys=True).encode()).hexdigest()
        with sqlite3.connect(snapshot) as persisted:
            assert persisted.execute(
                "SELECT notes FROM club_meets WHERE club_id=? AND planned_meet_id=?",
                (club_id, meet_id),
            ).fetchone()[0] == "Setup benchmark"
        assert fingerprint() == source, "Source changed during measurement"
        args.output.write_text(json.dumps({"source_sha256": source, "runs": args.runs, "requests": results}, indent=2))
        sqlite3.connect = original_connect


if __name__ == "__main__":
    main()
