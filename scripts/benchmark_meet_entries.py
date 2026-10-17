"""Compare scoped meet-entry requests and uncached readiness on a private backup."""
from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import ExitStack
from functools import wraps
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import sqlite3
import statistics
import tempfile
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

from bs4 import BeautifulSoup

from benchmark_individual_times import application


def summary(values):
    return {"median": statistics.median(values), "range": [min(values), max(values)]}


def normalized_html(content):
    root = BeautifulSoup(content, "html.parser").select_one(".app-main")
    for node in root.select('input[name="csrf_token"]'):
        node["value"] = "TOKEN"
    return re.sub(r"([?&]v=)[a-f0-9]+", r"\1BUILD", str(root))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--club", required=True)
    parser.add_argument("--account-id", type=int, required=True)
    parser.add_argument("--runs", type=int, default=10)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--expected", type=Path)
    parser.add_argument("--save-expected", type=Path)
    parser.add_argument("--browser", action="store_true")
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
    report = {"source_sha256": source, "database_sha256": hashlib.sha256(args.database.read_bytes()).hexdigest(),
              "host": platform.platform(), "python": platform.python_version(), "runs": args.runs, "requests": {}, "plans": {}}
    with tempfile.TemporaryDirectory(prefix="swimresults-entry-benchmark-") as temporary:
        snapshot = Path(temporary) / "snapshot.sqlite"
        with sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True) as original:
            with sqlite3.connect(snapshot) as backup:
                original.backup(backup)
        snapshot.chmod(0o600)
        app, client = application(SimpleNamespace(database=str(snapshot), club=args.club, account_id=args.account_id))
        from swimresults.platform.database import connect_results_db
        from swimresults.meets import service, web, application as meet_app
        with connect_results_db(snapshot, club_slug=args.club) as connection:
            meet = connection.execute("""SELECT m.planned_meet_id, m.public_id, COUNT(l.imported_meet_id)
                FROM planned_meets m LEFT JOIN planned_meet_result_links l USING(planned_meet_id)
                GROUP BY m.planned_meet_id ORDER BY COUNT(l.imported_meet_id) DESC, m.planned_meet_id LIMIT 1""").fetchone()
        connection.close()
        meet_id, public_id, link_count = meet
        report["linked_sources"] = link_count
        prefix = f"/club/{args.club}"
        urls = {"entry_api": f"{prefix}/api/v1/meets/{meet_id}/entry-sheet", "meet_page": f"{prefix}/meets/{public_id}"}
        current = None

        def instrument(original, label, query_plans=False):
            @wraps(original)
            def wrapped(*values, **kwargs):
                statements = []
                capture = query_plans and label not in report["plans"]
                if capture:
                    values[0].set_trace_callback(statements.append)
                started = time.perf_counter()
                try:
                    result = original(*values, **kwargs)
                finally:
                    if capture:
                        values[0].set_trace_callback(None)
                if current is not None:
                    current[label + ".ms"] += (time.perf_counter() - started) * 1000
                    current[label + ".calls"] += 1
                    if isinstance(result, list):
                        current[label + ".rows"] += len(result)
                if capture:
                    report["plans"][label] = [{"statement_sha256": hashlib.sha256(statement.encode()).hexdigest(),
                        "details": [row[3] for row in values[0].execute("EXPLAIN QUERY PLAN " + statement)]}
                        for statement in statements if statement.lstrip().upper().startswith(("SELECT", "WITH"))]
                return result
            return wrapped

        with ExitStack() as stack:
            for module, name, label, plans in (
                (service,"fetch_planned_meet","meet",True), (web,"fetch_planned_meet","page_meet",True),
                (service,"list_meet_entry_swimmers","roster",True),
                (service,"list_planned_meet_entries","coach_entries",True),
                (service,"list_planned_meet_result_entries","linked_events",True),
                (service,"list_linked_meet_participation","linked_participation",True),
                (service,"individual_event_catalog","catalog",False),
                (meet_app,"build_meet_entry_sheet","sheet",False),
                (web,"meet_deletion_summary","deletion_summary",True),
            ):
                if hasattr(module, name):
                    stack.enter_context(patch.object(module, name, instrument(getattr(module,name),label,plans)))
            for label, url in urls.items():
                warm = client.get(url)
                assert warm.status_code == 200
                content = warm.json["data"] if warm.is_json else normalized_html(warm.data)
                if label in expected:
                    assert content == expected[label], f"Complete {label} changed"
                else:
                    expected[label] = content
                samples = []
                for _ in range(args.runs):
                    current = defaultdict(float)
                    started = time.perf_counter()
                    response = client.get(url)
                    current["handler.ms"] = (time.perf_counter()-started)*1000
                    samples.append(dict(current))
                    current = None
                    assert response.status_code == 200
                    actual = response.json["data"] if response.is_json else normalized_html(response.data)
                    assert actual == content
                    if response.is_json:
                        assert "no-store" in response.headers.get("Cache-Control", "")
                keys = set().union(*samples)
                report["requests"][label] = {"samples":samples,
                    "content_sha256": hashlib.sha256(json.dumps(content,sort_keys=True).encode()).hexdigest(),
                    "summary":{key:summary([sample.get(key,0) for sample in samples]) for key in sorted(keys)}}
                print(label, report["requests"][label]["summary"]["handler.ms"], flush=True)
        if args.browser:
            from playwright.sync_api import sync_playwright
            from waitress import create_server
            server = create_server(app, host="127.0.0.1", port=0, threads=8)
            thread = threading.Thread(target=server.run, daemon=True)
            thread.start()
            origin = f"http://127.0.0.1:{server.effective_port}"
            report["browser"] = {"settings":{"width":1440,"height":1000,"latency_ms":50,"cpu_rate":1},"pages":{}}
            try:
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch()
                    report["browser"]["version"] = browser.version
                    context = browser.new_context(viewport={"width":1440,"height":1000},service_workers="block")
                    context.add_cookies([{"name":"session","value":client.get_cookie("session").value,"url":origin}])
                    page = context.new_page()
                    errors, responses = [], []
                    page.on("pageerror",lambda error:errors.append(str(error)))
                    page.on("requestfailed",lambda request:errors.append(request.failure))
                    page.on("response",lambda response:responses.append(response) if "/api/v1/" in response.url else None)
                    page.add_init_script("""window.measurement={marks:{},csp:[]};
                      addEventListener('securitypolicyviolation',e=>measurement.csp.push(e.violatedDirective));
                      function check(){const root=document.querySelector('.sheet-root');
                        const app=root && window.Alpine?.$data(root);
                        const detail=document.querySelector('.meet-detail-page');
                        if (!measurement.marks.dom && ((detail && window.Alpine?.$data(detail)) ||
                          (app?.entrySheet && !app.entryLoading && app.entryEditMode &&
                           document.querySelectorAll('.sheet-entry-row').length===app.entryVisibleSwimmers.length))){
                          measurement.marks.dom=performance.now();
                          requestAnimationFrame(()=>requestAnimationFrame(()=>measurement.marks.frames=performance.now()));
                        } if(!measurement.marks.frames)requestAnimationFrame(check);
                      } requestAnimationFrame(check);""")
                    cdp=context.new_cdp_session(page)
                    cdp.send("Network.enable")
                    cdp.send("Network.setCacheDisabled",{"cacheDisabled":True})
                    cdp.send("Network.emulateNetworkConditions",{"offline":False,"latency":50,"downloadThroughput":-1,"uploadThroughput":-1})
                    cdp.send("Emulation.setCPUThrottlingRate",{"rate":1})
                    for label,url in {"meet_page":urls["meet_page"],"entry_grid":f"{prefix}/team-results/group-sheet?planned_meet_id={meet_id}"}.items():
                        samples=[]
                        for index in range(args.runs+1):
                            responses.clear()
                            cdp.send("Network.clearBrowserCache")
                            page.goto(origin+url,wait_until="domcontentloaded")
                            page.wait_for_function("measurement.marks.frames")
                            state=page.evaluate("""()=>{const root=document.querySelector('.sheet-root');const app=root&&Alpine.$data(root);
                              return {...measurement,rows:document.querySelectorAll('.sheet-entry-row').length,
                                sheet:app?.entrySheet,rendered:[...document.querySelectorAll('.sheet-entry-row')].map(e=>e.outerHTML),
                                requests:performance.getEntriesByType('resource').filter(e=>e.name.includes('/api/v1/'))
                                  .map(e=>({path:new URL(e.name).pathname,start:e.startTime,end:e.responseEnd}))};}""")
                            assert not errors and not state["csp"]
                            sheet=state.pop("sheet",None)
                            if label=="entry_grid":
                                assert sheet==expected["entry_api"]
                                assert state["rows"]==len(sheet["swimmers"])
                            for response in responses:
                                assert response.status==200
                                if "/entry-sheet" in response.url:
                                    assert response.json()["data"]==expected["entry_api"]
                                    assert "no-store" in response.headers.get("cache-control","")
                            rendered=state.pop("rendered")
                            content_hash=hashlib.sha256(json.dumps(rendered).encode()).hexdigest() if label=="entry_grid" else hashlib.sha256(normalized_html(page.content()).encode()).hexdigest()
                            key=label+"_rendered_sha256"
                            if key in expected:
                                assert content_hash==expected[key], "Rendered content changed"
                            else:
                                expected[key]=content_hash
                            request_paths=sorted(row["path"] for row in state["requests"])
                            key=label+"_request_paths"
                            if key in expected:
                                assert request_paths==expected[key], "Request counts changed"
                            else:
                                expected[key]=request_paths
                            if index:
                                samples.append(state)
                        report["browser"]["pages"][label]={"samples":samples,"rendered_sha256":content_hash,
                            "readiness_ms":summary([sample["marks"]["frames"] for sample in samples])}
                        print(label,report["browser"]["pages"][label]["readiness_ms"],flush=True)
                    browser.close()
            finally:
                server.close()
                thread.join(timeout=5)
    assert fingerprint()==source,"Source changed during measurement"
    args.output.write_text(json.dumps(report,indent=2)+"\n")
    if args.save_expected:
        with os.fdopen(os.open(args.save_expected,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"w") as stream:
            json.dump(expected,stream)


if __name__=="__main__":
    main()
