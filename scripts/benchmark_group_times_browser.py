"""Measure uncached Group Times readiness in a running browser and server."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import platform
import sqlite3
import tempfile
import threading
from types import SimpleNamespace
from urllib.parse import urlencode

from playwright.sync_api import sync_playwright
from waitress import create_server

from benchmark_group_times import summary
from benchmark_individual_times import application


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--club", required=True)
    parser.add_argument("--account-id", type=int, required=True)
    parser.add_argument("--season", default="29:Y")
    parser.add_argument("--gender", default="M")
    parser.add_argument("--age-group", default="15-16")
    parser.add_argument("--runs", type=int, default=10)
    parser.add_argument("--expected", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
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
    expected = json.loads(args.expected.read_text())
    report = {
        "source_sha256": source,
        "dataset_sha256": hashlib.sha256(args.database.read_bytes()).hexdigest(),
        "host": platform.platform(), "python": platform.python_version(),
        "settings": {"width": 1440, "height": 1000, "latency_ms": 50, "cpu_rate": 1},
        "cache_limits": "Running browser/server; HTTP cache cleared and disabled; OS/SQLite/standards caches retained",
        "samples": [],
    }
    with tempfile.TemporaryDirectory(prefix="swimresults-group-browser-") as temporary:
        snapshot = Path(temporary) / "snapshot.sqlite"
        with sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True) as original:
            with sqlite3.connect(snapshot) as copy:
                original.backup(copy)
        snapshot.chmod(0o600)
        app, client = application(SimpleNamespace(database=str(snapshot), club=args.club, account_id=args.account_id))
        server = create_server(app, host="127.0.0.1", port=0, threads=8)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        origin = f"http://127.0.0.1:{server.effective_port}"
        query = urlencode({"season": args.season, "gender": args.gender, "age_group": args.age_group})
        target = f"{origin}/club/{args.club}/team-results/group-sheet?{query}"
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                report["browser"] = browser.version
                context = browser.new_context(viewport={"width": 1440, "height": 1000}, service_workers="block")
                context.add_cookies([{"name": "session", "value": client.get_cookie("session").value, "url": origin}])
                page = context.new_page()
                errors, responses = [], []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on("requestfailed", lambda request: errors.append(request.failure))
                page.on("response", lambda response: responses.append(response) if "/api/v1/" in response.url else None)
                page.add_init_script("""window.measurement = {marks: {}, csp: [], longTasks: []};
                  document.addEventListener('securitypolicyviolation', e => measurement.csp.push(e.violatedDirective));
                  new PerformanceObserver(list => measurement.longTasks.push(...list.getEntries()
                    .map(e => ({start: e.startTime, duration: e.duration}))))
                    .observe({type: 'longtask', buffered: true});
                  function check() {
                    const root = document.querySelector('.sheet-root');
                    const app = root && window.Alpine?.$data(root);
                    const marks = measurement.marks;
                    if (app?.sheet && !app.loading && !app.error && app.resultRows.length
                        && document.querySelectorAll('[data-result-row]').length
                        && !marks.dom) {
                      marks.dom = performance.now();
                      requestAnimationFrame(() => requestAnimationFrame(() => marks.frames = performance.now()));
                    }
                    if (!marks.frames) requestAnimationFrame(check);
                  }
                  requestAnimationFrame(check);""")
                cdp = context.new_cdp_session(page)
                cdp.send("Network.enable")
                cdp.send("Network.setCacheDisabled", {"cacheDisabled": True})
                cdp.send("Network.emulateNetworkConditions", {
                    "offline": False, "latency": 50, "downloadThroughput": -1, "uploadThroughput": -1,
                })
                cdp.send("Emulation.setCPUThrottlingRate", {"rate": 1})
                rendered_hash = None
                for index in range(args.runs + 1):
                    responses.clear()
                    cdp.send("Network.clearBrowserCache")
                    page.goto(target, wait_until="domcontentloaded")
                    page.wait_for_function("measurement.marks.frames")
                    state = page.evaluate("""() => {
                      const app = Alpine.$data(document.querySelector('.sheet-root'));
                      return {...measurement, sheet: app.sheet, rows: app.resultRows.length,
                        virtual: app.virtualResultsEnabled,
                        rendered: [...document.querySelectorAll('[data-result-row]')].map(e => e.outerHTML),
                        requests: performance.getEntriesByType('resource').filter(e => e.name.includes('/api/v1/'))
                          .map(e => ({path: new URL(e.name).pathname, start: e.startTime, end: e.responseEnd}))};
                    }""")
                    assert not errors and not state["csp"], "Browser/CSP errors"
                    assert state.pop("sheet") == expected["report"], "Complete browser report changed"
                    paths = [response.url.split("/api/v1/")[1].split("?")[0] for response in responses]
                    assert sorted(paths) == ["reports/group-times", "reports/group-times/options", "standards"], paths
                    for response in responses:
                        assert response.status == 200, (response.url.split("/api/v1/")[1], response.status)
                        if "reports/group-times" in response.url:
                            assert "no-store" in response.headers.get("cache-control", "")
                        if "group-times/options" in response.url:
                            assert response.json()["data"] == expected["options"]
                        elif "group-times?" in response.url:
                            assert response.json()["data"] == expected["report"]
                    rendered = state.pop("rendered")
                    state["rendered_rows"] = len(rendered)
                    if not state["virtual"]:
                        assert len(rendered) == state["rows"], "Incomplete grid DOM"
                    current_hash = hashlib.sha256(json.dumps(rendered).encode()).hexdigest()
                    if rendered_hash is None:
                        rendered_hash = current_hash
                    assert current_hash == rendered_hash, "Rendered grid changed"
                    if index:
                        report["samples"].append(state)
                report["rendered_sha256"] = rendered_hash
                report["readiness_ms"] = summary([sample["marks"]["frames"] for sample in report["samples"]])
                report["dom_ms"] = summary([sample["marks"]["dom"] for sample in report["samples"]])
                browser.close()
        finally:
            server.close()
            thread.join(timeout=5)
    assert fingerprint() == source, "Source changed during measurement"
    args.output.write_text(json.dumps(report, indent=2))
    print(report["readiness_ms"], flush=True)


if __name__ == "__main__":
    main()
