"""Compare Individual Times detail readiness with and without roster-card counts.

Experimental source changes exist only in temporary checkouts, never in the app.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import statistics
import subprocess
import sys
import tempfile

import benchmark_individual_times as benchmark


VARIANTS = ("with_counts", "hidden_counts", "without_totals", "without_history_summary")
COUNT_FIELDS = {"result_count", "event_count", "meet_count"}
HISTORY_FIELDS = COUNT_FIELDS | {"latest_meet_date", "courses", "status"}
HISTORY_TABLES = {"results", "result_facts", "result_sources", "result_grants", "swimmer_meets"}


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise RuntimeError(f"Benchmark source contract changed: {old!r}")
    return source.replace(old, new, 1)


def variant_sources(repository, javascript, variant):
    if variant not in VARIANTS:
        raise ValueError(f"Unknown count variant: {variant}")
    if variant == "with_counts":
        return repository, javascript
    for old, new in (
        ('<div class="swimmer-stats"><span></span><span></span><span></span></div>', ""),
        ('      const hideCounts = Boolean(this.contextMeetId);\n', ""),
        ('swimmer.name,\n          `${swimmer.result_count} results`, `${swimmer.event_count} events`, `${swimmer.meet_count} meets`',
         'swimmer.name'),
        ('const [meta, name, stats] = element.children;', 'const [meta, name] = element.children;'),
        ('fields: [...meta.children, name, ...stats.children]', 'fields: [...meta.children, name]'),
        ('        if (card.fields[4].hidden !== hideCounts) card.fields[4].hidden = hideCounts;\n', ""),
        ('        if (card.fields[5].hidden !== hideCounts) card.fields[5].hidden = hideCounts;\n', ""),
    ):
        javascript = replace_once(javascript, old, new)
    if variant == "without_totals":
        summary, remainder = repository.split("\ndef fetch_swimmer_detail_swimmer_row(", 1)
        for old, new in (
            ("COUNT(r.event_id) AS result_count",
             "MAX(CASE WHEN r.event_id IS NOT NULL THEN 1 ELSE 0 END) AS result_count"),
            ("COUNT(DISTINCT r.event_id) AS event_count", "0 AS event_count"),
            ("COUNT(DISTINCT r.meet_id) AS meet_count", "0 AS meet_count"),
        ):
            summary = replace_once(summary, old, new)
        repository = summary + "\ndef fetch_swimmer_detail_swimmer_row(" + remainder
    if variant == "without_history_summary":
        summary, remainder = repository.split("\ndef fetch_swimmer_detail_swimmer_row(", 1)
        start = summary.index("        ), selected_results AS MATERIALIZED (")
        end = summary.index("        ), swimmer_summary AS (", start)
        summary = summary[:start] + summary[end:]
        start = summary.index("                s.last_error,\n")
        end = summary.index("            FROM swimmers s\n", start)
        summary = summary[:start] + "                s.last_error\n" + summary[end:]
        summary = replace_once(summary, "            LEFT JOIN result_summary r ON r.swimmer_id = s.swimmer_id\n", "")
        start = summary.index("        ORDER BY\n")
        end = summary.index('    """', start)
        summary = summary[:start] + "        ORDER BY name ASC\n" + summary[end:]
        summary = replace_once(summary, "    params.extend((*meet_ids, season_id, course_type))",
                               "    params.extend((season_id, course_type))")
        summary = replace_once(summary, '    result_meet_sql = f" AND r.meet_id IN ({meet_placeholders})" if meet_ids else ""\n', "")
        repository = summary + "\ndef fetch_swimmer_detail_swimmer_row(" + remainder
    return repository, javascript


def lean_summary_service(source):
    before, summary = source.split("\ndef fetch_swimmer_summaries(", 1)
    summary, after = summary.split("\ndef fetch_swimmer_detail(", 1)
    summary = replace_once(summary, '''        summary["courses"] = sorted(
            filter(None, (summary.get("courses") or "").split(","))
        )
        summary["status"] = compute_status_fn(
            result_count=summary["result_count"], last_error=summary["last_error"]
        )
        if summary["status"] == "error":''', '''        if summary["last_error"]:''')
    return before + "\ndef fetch_swimmer_summaries(" + summary + "\ndef fetch_swimmer_detail(" + after


def comparable_data(roster, detail, omitted_fields=COUNT_FIELDS):
    return {"roster": {**roster, "swimmers": [
        {key: value for key, value in swimmer.items() if key not in omitted_fields}
        for swimmer in roster["swimmers"]]}, "detail": detail}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def verify_no_history_reads(app, client, url):
    from flask import request
    from swimresults.platform.request_db import get_results_db

    read_tables = set()

    def guard():
        if request.path != url.partition("?")[0]:
            return

        def authorize(action, table, _column, _database, _view):
            if action == sqlite3.SQLITE_READ:
                read_tables.add(table)
                if table in HISTORY_TABLES:
                    return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        get_results_db().set_authorizer(authorize)

    app.before_request_funcs[None].append(guard)
    try:
        response = client.get(url)
        if response.status_code != 200 or read_tables.intersection(HISTORY_TABLES):
            raise RuntimeError("History-free roster attempted to read result/participation data")
        return sorted(read_tables)
    finally:
        app.before_request_funcs[None].remove(guard)


def worker(args):
    benchmark.ROOT = args.worker_root
    sys.path.insert(0, str(args.worker_root / "src"))
    args.card_counts_visible = args.variant == "with_counts"
    args.expected = args.save_expected = None
    args.scenario = [args.scenario]
    app, client = benchmark.application(args)
    prefix = f"/club/{args.club}/api/v1/athletes"
    responses = [client.get(f"{prefix}?gender=&roster_key={args.roster}"),
                 client.get(f"{prefix}/{args.athlete}?roster_key={args.roster}&season_key=&pb_only=")]
    if any(response.status_code != 200 for response in responses):
        raise RuntimeError("Cannot read the requested authorized roster/detail")
    data = [response.json["data"] for response in responses]
    read_tables = None
    if args.variant == "without_history_summary":
        read_tables = verify_no_history_reads(app, client, f"{prefix}?gender=&roster_key={args.roster}")
    report = benchmark.warm_visits(args, benchmark.fingerprint())
    report.update(variant=args.variant, comparison_sha256=digest(comparable_data(*data)),
                  card_data_sha256=digest(comparable_data(*data, omitted_fields=HISTORY_FIELDS)),
                  detail_sha256=digest(data[1]), roster_read_tables=read_tables)
    args.output.write_text(json.dumps(report, indent=2))


def aggregate(reports):
    output = {}
    for variant in dict.fromkeys(report["variant"] for report in reports):
        batches = [report for report in reports if report["variant"] == variant]
        metrics = {}
        for name in ("reload", "selection"):
            visits = [visit for batch in batches for run in batch["runs"].values()
                      for visit in run[name]["visits"]]
            metrics[name] = summarize([visit["full_result_ms"] for visit in visits])
            metrics[name]["full_roster_dom"] = summarize([visit["full_roster_dom_ms"] for visit in visits])
        metrics["endpoints"] = {mode: {name: summarize([
            value for batch in batches for value in batch["endpoints"][mode][name]["samples_ms"]])
            for name in ("roster", "detail")} for mode in ("isolated", "concurrent")}
        output[variant] = metrics
    for variant in output.keys() - {"with_counts"}:
        for name in ("reload", "selection"):
            baseline = output["with_counts"][name]["median_ms"]
            measured = output[variant][name]["median_ms"]
            output[variant][name].update(saved_ms=baseline - measured,
                                        saved_percent=(baseline - measured) / baseline * 100)
    return output


def summarize(values):
    return {"samples": len(values), "median_ms": statistics.median(values),
            "range_ms": [min(values), max(values)]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--club", required=True)
    parser.add_argument("--roster", required=True)
    parser.add_argument("--athlete", type=int, required=True)
    parser.add_argument("--account-id", type=int, required=True)
    parser.add_argument("--runs", type=int, default=10, help="Measured reloads/selections per variant per block")
    parser.add_argument("--blocks", type=int, default=2, help="Alternate forward/reverse variant order")
    parser.add_argument("--scenario", choices=benchmark.SCENARIOS, default="target")
    parser.add_argument("--variants", choices=VARIANTS, nargs="+",
                        default=["with_counts", "without_history_summary"],
                        help="Default compares the current roster against a roster with no history-summary reads")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--worker-root", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--variant", choices=VARIANTS, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.runs < 1 or args.blocks < 1:
        parser.error("--runs and --blocks must be positive")
    if args.worker_root:
        if not args.variant:
            parser.error("Worker requires a variant")
        worker(args)
        return
    if args.variants[0] != "with_counts" or len(set(args.variants)) != len(args.variants):
        parser.error("--variants must start with with_counts and contain no duplicates")
    source = benchmark.fingerprint()
    reports = []
    with tempfile.TemporaryDirectory(prefix="swimresults-card-counts-") as temporary:
        private = Path(temporary)
        snapshot = private / "snapshot.sqlite"
        with sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True) as live:
            with sqlite3.connect(snapshot) as copy:
                live.backup(copy)
        snapshot.chmod(0o600)
        repository = (benchmark.ROOT / "src/swimresults/athletes/repository.py").read_text()
        javascript = (benchmark.ROOT / "static/results.js").read_text()
        for variant in args.variants:
            root = private / variant
            for folder in ("src", "static", "templates", "migrations"):
                shutil.copytree(benchmark.ROOT / folder, root / folder,
                                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            (root / "resources").mkdir()
            shutil.copy2(benchmark.ROOT / "resources/standards.sqlite", root / "resources/standards.sqlite")
            changed_repository, changed_javascript = variant_sources(repository, javascript, variant)
            (root / "src/swimresults/athletes/repository.py").write_text(changed_repository)
            (root / "static/results.js").write_text(changed_javascript)
            if variant == "without_history_summary":
                service = root / "src/swimresults/athletes/service.py"
                service.write_text(lean_summary_service(service.read_text()))
        for block in range(args.blocks):
            order = args.variants if block % 2 == 0 else tuple(reversed(args.variants))
            for variant in order:
                if benchmark.fingerprint() != source:
                    raise RuntimeError("Workspace source changed during comparison")
                destination = private / "worker-report.json"
                command = [sys.executable, str(Path(__file__).resolve()),
                           "--database", str(snapshot), "--club", args.club, "--roster", args.roster,
                           "--athlete", str(args.athlete), "--account-id", str(args.account_id),
                           "--runs", str(args.runs), "--scenario", args.scenario,
                           "--output", str(destination), "--worker-root", str(private / variant),
                           "--variant", variant]
                print(f"Block {block + 1}/{args.blocks}: {variant}", flush=True)
                subprocess.run(command, check=True, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
                report = json.loads(destination.read_text())
                report["block"] = block + 1
                reports.append(report)
                strict = [entry for entry in reports if entry["variant"] != "without_history_summary"]
                if len({entry["comparison_sha256"] for entry in strict}) > 1:
                    raise RuntimeError("Details or roster metadata other than the three counts changed")
                if len({entry["card_data_sha256"] for entry in reports}) != 1:
                    raise RuntimeError("Details or roster identity/age/membership/order changed")
                if len({run["rendered_sha256"] for entry in reports for run in entry["runs"].values()}) != 1:
                    raise RuntimeError("Rendered swimmer results changed between count variants")
                if benchmark.fingerprint() != source:
                    raise RuntimeError("Workspace source changed during comparison")
    report = {"metric": "Selected swimmer complete-result readiness, milliseconds (lower is faster)",
              "source_sha256": source, "benchmark_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "scenario": args.scenario, "runs_per_block": args.runs, "blocks": args.blocks,
              "variant_definitions": {
                  "with_counts": "Unchanged app: calculate and display roster result/event/meet totals",
                  "hidden_counts": "Same API and SQL; omit the three totals from roster card DOM",
                  "without_totals": "Omit totals from cards and skip roster numeric COUNT aggregates; retain result presence for status, latest meet and courses; detail API unchanged",
                  "without_history_summary": "Roster reads only identity/profile/membership data; omit counts, latest meet, courses and ready/empty status, which cards do not use; retain last_error filtering. Complete detail API unchanged. Untimed SQLite authorizer denies result/participation reads to verify the roster query."},
              "measurement_limits": "Warm browser/server within each batch; new processes between batches; HTTP cache cleared/disabled; standards cache warmed; OS/SQLite caches and host scheduling uncontrolled. Result readiness is complete rows plus two frames; no off-screen paint claim. without_history_summary intentionally changes the experimental list API by omitting unused history-derived fields/status; it is not a production API change. The selected-swimmer detail request still reads all authorized history.",
              "comparison": aggregate(reports), "batches": reports}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2))
    for variant, metrics in report["comparison"].items():
        print(f"{variant}: reload {metrics['reload']['median_ms']:.1f} ms; selection {metrics['selection']['median_ms']:.1f} ms")


if __name__ == "__main__":
    main()
