"""Measure complete Individual Times readiness with fresh app/browser processes."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import platform
from pathlib import Path
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import time


ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = {
    "desktop": (1440, 1000, 0, 1),
    "target": (1440, 1000, 50, 1),
    "mobile": (390, 844, 80, 4),
}


def fingerprint() -> str:
    digest = hashlib.sha256()
    for folder in ("src", "static", "templates"):
        for path in sorted((ROOT / folder).rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                digest.update(str(path.relative_to(ROOT)).encode())
                digest.update(path.read_bytes())
    return digest.hexdigest()


def projection(data: dict) -> dict:
    return {
        "results": sorted(
            [[r.get(key) for key in ("meet_id", "event_id", "round_name", "time_seconds", "flags")]
             for r in data["results"]], key=lambda row: json.dumps(row),
        ),
        "swimmers": sorted(r["swimmer_id"] for r in data["swimmers"]),
    }


def application(args):
    os.environ["SWIMRESULTS_LOCAL_DEV"] = "1"
    os.environ["SWIMRESULTS_SECRET_KEY"] = "isolated-performance-measurement"
    os.environ["SWIMRESULTS_ENV_FILE"] = str(Path(args.database).parent / "absent-env")
    from swimresults.runtime.factory import create_app

    app = create_app(Path(args.database))
    app.logger.setLevel(logging.ERROR)
    client = app.test_client()
    with sqlite3.connect(args.database) as connection:
        account = connection.execute(
            "SELECT auth_revision FROM coach_accounts WHERE coach_account_id = ?",
            (args.account_id,),
        ).fetchone()
    if account is None:
        raise ValueError("The supplied account does not exist in the isolated database")
    with client.session_transaction() as session:
        session.update(
            auth_role="coach", coach_account_id=args.account_id,
            auth_revision=account[0], tenant_slug=args.club,
        )
    return app, client


def reference(args) -> dict:
    _, client = application(args)
    prefix = f"/club/{args.club}/api/v1/athletes"
    roster = client.get(f"{prefix}?gender=&roster_key={args.roster}")
    detail = client.get(f"{prefix}/{args.athlete}?roster_key={args.roster}&season_key=&pb_only=")
    if roster.status_code != 200 or detail.status_code != 200:
        raise ValueError("The supplied account cannot read this roster and athlete")
    return projection({
        "swimmers": roster.json["data"]["swimmers"],
        "results": detail.json["data"]["results"],
    })


def visit(args) -> dict:
    from playwright.sync_api import sync_playwright
    from waitress import create_server

    app, client = application(args)
    server = create_server(app, host="127.0.0.1", port=0, threads=8)
    threading.Thread(target=server.run, daemon=True).start()
    origin = f"http://127.0.0.1:{server.effective_port}"
    width, height, latency, cpu = SCENARIOS[args.worker]
    errors, responses = [], []
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            context = browser.new_context(
                viewport={"width": width, "height": height}, service_workers="block",
            )
            context.add_cookies([{
                "name": "session", "value": client.get_cookie("session").value,
                "url": origin,
            }])
            page = context.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("requestfailed", lambda request: errors.append(request.failure))
            cdp = context.new_cdp_session(page)
            cdp.send("Network.enable")
            cdp.send("Network.setCacheDisabled", {"cacheDisabled": True})
            if latency:
                cdp.send("Network.emulateNetworkConditions", {
                    "offline": False, "latency": latency,
                    "downloadThroughput": 1.6e6 / 8 if cpu == 4 else -1,
                    "uploadThroughput": 750000 / 8 if cpu == 4 else -1,
                })
            cdp.send("Emulation.setCPUThrottlingRate", {"rate": cpu})
            cdp.send("Profiler.enable")
            cdp.send("Profiler.start")
            if args.trace:
                cdp.send("Tracing.start", {
                    "categories": "devtools.timeline", "transferMode": "ReturnAsStream",
                })
            def record(response):
                if "/api/v1/athletes" in response.url:
                    responses.append({
                        "status": response.status,
                        "private": "no-store" in response.headers.get("cache-control", ""),
                        "decoded_bytes": len(response.body()),
                    })
            page.on("response", record)
            page.add_init_script("""window.measurement = {longTasks: [], csp: [], marks: {}};
              new PerformanceObserver(list => measurement.longTasks.push(...list.getEntries()
                .map(entry => ({start: entry.startTime, duration: entry.duration}))))
                .observe({type: 'longtask', buffered: true});
              document.addEventListener('securitypolicyviolation', event =>
                measurement.csp.push(event.violatedDirective));
              function check() {
                const root = document.querySelector('.results-root');
                const app = root && window.Alpine?.$data(root);
                const marks = measurement.marks;
                if (app && !app.swimmersLoading && !marks.roster) marks.roster = performance.now();
                if (app && !app.swimmersLoading && !marks.allRoster
                    && document.querySelectorAll('.swimmer-card').length === app.swimmers.length) {
                  marks.allRoster = performance.now();
                  requestAnimationFrame(() => requestAnimationFrame(() => marks.allRosterPaint = performance.now()));
                }
                if (app?.detail && !app.detailLoading && !marks.results) {
                  const rows = document.querySelectorAll(
                    '.results-desktop-table tbody tr, .results-mobile-cards article');
                  if (rows.length === app.results.length && rows.length) {
                    marks.results = performance.now();
                    requestAnimationFrame(() => requestAnimationFrame(() => marks.paint = performance.now()));
                  }
                }
                if (!marks.paint || !marks.allRosterPaint) requestAnimationFrame(check);
              }
              requestAnimationFrame(check);""")
            page.goto(
                f"{origin}/club/{args.club}/team-results/swimmers?roster_key={args.roster}&swimmer_id={args.athlete}",
                wait_until="domcontentloaded",
            )
            page.wait_for_function("Boolean(measurement.marks.paint)")
            page.wait_for_function("Boolean(measurement.marks.allRosterPaint)")
            actual = page.evaluate("""() => {
              const app = Alpine.$data(document.querySelector('.results-root'));
              return {results: app.results.map(r =>
                  ['meet_id', 'event_id', 'round_name', 'time_seconds', 'flags'].map(key => r[key] ?? null)),
                swimmers: app.swimmers.map(r => r.swimmer_id)};
            }""")
            actual["results"].sort(key=lambda row: json.dumps(row))
            actual["swimmers"].sort()
            data = page.evaluate("""() => ({...measurement,
              navigation: performance.getEntriesByType('navigation').map(e => ({
                ttfb: e.responseStart, domContentLoaded: e.domContentLoadedEventEnd})),
              requests: performance.getEntriesByType('resource')
                .filter(e => e.name.includes('/api/v1/athletes')).map(e => ({
                  start: e.startTime, end: e.responseEnd, encoded_bytes: e.encodedBodySize})),
              dom_nodes: document.querySelectorAll('*').length,
              rendered_roster: document.querySelectorAll('.swimmer-card').length,
              rendered_results: document.querySelectorAll(
                '.results-desktop-table tbody tr, .results-mobile-cards article').length})""")
            profile = cdp.send("Profiler.stop")["profile"]
            frames = {n["id"]: n["callFrame"] for n in profile["nodes"]}
            costs = {}
            for node, delta in zip(profile.get("samples", []), profile.get("timeDeltas", [])):
                frame = frames[node]
                key = f"{frame['functionName']}:{frame['url'].split('/')[-1]}:{frame['lineNumber'] + 1}"
                costs[key] = costs.get(key, 0) + delta / 1000
            data["profile_self_ms"] = dict(sorted(costs.items(), key=lambda pair: -pair[1])[:25])
            if args.trace:
                streams = []
                cdp.on("Tracing.tracingComplete", lambda event: streams.append(event["stream"]))
                cdp.send("Tracing.end")
                deadline = time.monotonic() + 5
                while not streams:
                    if time.monotonic() >= deadline:
                        raise TimeoutError("Chrome did not finish its performance trace")
                    page.wait_for_timeout(10)
                chunks = []
                while True:
                    chunk = cdp.send("IO.read", {"handle": streams[0]})
                    chunks.append(chunk["data"])
                    if chunk["eof"]:
                        break
                cdp.send("IO.close", {"handle": streams[0]})
                timeline = {}
                for event in json.loads("".join(chunks))["traceEvents"]:
                    if event.get("ph") == "X" and event.get("name") in {
                        "FunctionCall", "Layout", "UpdateLayoutTree", "Paint", "ParseHTML",
                    }:
                        name = event["name"]
                        timeline[name] = timeline.get(name, 0) + event.get("dur", 0) / 1000
                data["timeline_ms"] = timeline
            data.update(errors=errors, responses=responses,
                        browser=browser.version,
                        exact_projection=actual == json.loads(Path(args.expected).read_text()))
            browser.close()
    finally:
        server.close()
    if errors or data["csp"] or not data["exact_projection"] or len(responses) != 2:
        raise RuntimeError("Readiness or authorized-data verification failed")
    if not all(row["status"] == 200 and row["private"] for row in responses):
        raise RuntimeError("Unexpected API status or cache policy")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", default=str(ROOT / "results/swimresults.sqlite"))
    parser.add_argument("--club", required=True)
    parser.add_argument("--roster", required=True)
    parser.add_argument("--athlete", type=int, required=True)
    parser.add_argument("--account-id", type=int, required=True)
    parser.add_argument("--runs", type=int, default=10)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--worker", choices=SCENARIOS)
    parser.add_argument("--expected", type=Path)
    parser.add_argument("--trace", action="store_true", help="Collect additional Chrome timeline costs")
    args = parser.parse_args()
    if args.worker:
        print(json.dumps(visit(args)))
        return
    if args.runs < 1:
        parser.error("--runs must be positive")
    source = fingerprint()
    with tempfile.TemporaryDirectory(prefix="swimresults-performance-") as temporary:
        snapshot = Path(temporary) / "snapshot.sqlite"
        with sqlite3.connect(Path(args.database).resolve().as_uri() + "?mode=ro", uri=True) as live:
            with sqlite3.connect(snapshot) as copy:
                live.backup(copy)
        args.database = str(snapshot)
        expected = reference(args)
        if not expected["results"]:
            raise ValueError("Select an athlete with results for a full-result benchmark")
        expected_path = Path(temporary) / "expected.json"
        expected_path.write_text(json.dumps(expected))
        report = {"source_sha256": source, "results": len(expected["results"]),
                  "swimmers": len(expected["swimmers"]), "runs": {},
                  "projection_sha256": hashlib.sha256(json.dumps(expected).encode()).hexdigest(),
                  "browser": None, "timeline_enabled": args.trace,
                  "host": platform.platform(), "python": platform.python_version(),
                  "cache_limits": "Fresh app/browser; HTTP cache disabled; OS caches retained"}
        for scenario in SCENARIOS:
            visits = []
            for _ in range(args.runs):
                command = [sys.executable, str(Path(__file__).resolve()),
                           "--database", str(snapshot), "--club", args.club,
                           "--roster", args.roster, "--athlete", str(args.athlete),
                           "--account-id", str(args.account_id), "--output", str(args.output),
                           "--worker", scenario, "--expected", str(expected_path)]
                if args.trace:
                    command.append("--trace")
                completed = subprocess.run(command, capture_output=True, text=True, check=True)
                visits.append(json.loads(completed.stdout))
                if fingerprint() != source:
                    raise RuntimeError("Source changed during measurement")
            times = sorted(visit["marks"]["paint"] for visit in visits)
            report["browser"] = visits[0]["browser"]
            report["runs"][scenario] = {"visits": visits,
                "median_ms": statistics.median(times), "range_ms": [min(times), max(times)],
                "p95_ms": times[max(0, int(len(times) * .95 + .999) - 1)],
                "settings": dict(zip(("width", "height", "latency_ms", "cpu_rate"), SCENARIOS[scenario]))}
            print(scenario, round(statistics.median(times)), flush=True)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
