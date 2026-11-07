"""Compare complete Group Times downloads on an isolated private backup."""
from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import ExitStack
from functools import wraps
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

from openpyxl import load_workbook

from benchmark_group_times import summary
from benchmark_individual_times import application


def workbook_content(content):
    workbook = load_workbook(BytesIO(content), data_only=False)
    styles = {}

    def cell_content(cell):
        key = cell.style_id
        if key not in styles:
            styles[key] = hashlib.sha256(json.dumps([
                cell.number_format, str(cell.font), str(cell.fill), str(cell.border),
                str(cell.alignment), str(cell.protection),
            ]).encode()).hexdigest()
        return [cell.value, styles[key]]

    return [{
        "title": sheet.title,
        "rows": [[cell_content(cell) for cell in row] for row in sheet],
        "merged": [str(value) for value in sheet.merged_cells],
        "freeze": sheet.freeze_panes,
        "columns": {key: [value.width, value.hidden] for key, value in sheet.column_dimensions.items()},
    } for sheet in workbook]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--club", required=True)
    parser.add_argument("--account-id", type=int, required=True)
    parser.add_argument("--runs", type=int, default=10)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--expected", type=Path)
    parser.add_argument("--save-expected", type=Path)
    args = parser.parse_args()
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
              "runs": args.runs, "requests": {}}
    with tempfile.TemporaryDirectory(prefix="swimresults-export-benchmark-") as temporary:
        snapshot = Path(temporary) / "snapshot.sqlite"
        with sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True) as original:
            with sqlite3.connect(snapshot) as copy:
                original.backup(copy)
        snapshot.chmod(0o600)
        app, client = application(SimpleNamespace(database=str(snapshot), club=args.club, account_id=args.account_id))
        from swimresults.results.groups import service as groups, web
        from swimresults.results.exports import service as exports
        current = None

        def instrument(original, label):
            @wraps(original)
            def wrapped(*values, **kwargs):
                started = time.perf_counter()
                result = original(*values, **kwargs)
                if current is not None:
                    current[label + ".ms"] += (time.perf_counter() - started) * 1000
                    current[label + ".calls"] += 1
                    if isinstance(result, (list, tuple)):
                        current[label + ".rows"] += len(result)
                return result
            return wrapped

        with ExitStack() as stack:
            for module, name, label in (
                (web, "build_spreadsheet_payload", "ui_payload"),
                (exports, "build_spreadsheet_payload", "export_payload"),
                (exports, "fetch_export_tab_specs", "roster"),
                (exports, "load_group_times_data", "loader"),
                (exports, "project_group_times_payload", "projection"),
                (exports, "custom_standard_rows", "tab_custom_rows"),
                (exports, "_export_cut_rows", "tab_cut_rows"),
                (groups, "fetch_spreadsheet_rows", "current"),
                (groups, "fetch_previous_best_rows", "previous"),
                (groups, "fetch_spreadsheet_roster_rows", "group_roster"),
                (groups, "fetch_spreadsheet_planned_meets", "meets"),
                (groups, "fetch_spreadsheet_planned_entries", "entries"),
                (web, "render_xlsx_export", "render"),
                (groups, "group_metadata", "group_age"),
                (groups, "standards_age_for_contexts", "standards_age"),
            ):
                if hasattr(module, name):
                    stack.enter_context(patch.object(module, name, instrument(getattr(module, name), label)))
            client.get(f"/club/{args.club}/spreadsheet")
            with client.session_transaction() as session:
                token = session["csrf_token"]
            for label, requested in (("selected", True), ("all", False)):
                form = {"csrf_token": token, "season_id": "29", "course": "Y", "gender": "M", "age_group": "15-16"}
                if requested:
                    form["export_group"] = "M|15-16"
                url = f"/club/{args.club}/spreadsheet/export/results/"
                warm = client.post(url + "xlsx", data=form)
                assert warm.status_code == 200
                content = workbook_content(warm.data)
                # All-group CSV requires explicit tokens; absent groups retain current-view CSV.
                csv_form = dict(form)
                if not requested:
                    csv_form["export_group"] = [f"{gender}|{age}" for gender in ("M", "F") for age in exports.AGE_GROUPS]
                csv = client.post(url + "csv", data=csv_form)
                assert csv.status_code == 200
                with ZipFile(BytesIO(csv.data)) as archive:
                    csv_rows = {name: archive.read(name).decode("utf-8-sig") for name in archive.namelist()}
                complete = {"workbook": content, "csv": csv_rows}
                if label in expected:
                    assert complete == expected[label], "Workbook values/styles or CSV contents changed"
                else:
                    expected[label] = complete
                samples = []
                for _ in range(args.runs):
                    current = defaultdict(float)
                    started = time.perf_counter()
                    response = client.post(url + "xlsx", data=form)
                    current["handler.ms"] = (time.perf_counter() - started) * 1000
                    samples.append(dict(current))
                    current = None
                    assert response.status_code == 200
                    assert workbook_content(response.data) == content
                keys = set().union(*samples)
                report["requests"][label] = {
                    "samples": samples, "sheet_count": len(content),
                    "content_sha256": hashlib.sha256(json.dumps(complete, sort_keys=True).encode()).hexdigest(),
                    "summary": {key: summary([sample.get(key, 0) for sample in samples]) for key in sorted(keys)},
                }
                print(label, report["requests"][label]["summary"]["handler.ms"], flush=True)
        assert fingerprint() == source, "Source changed during measurement"
        args.output.write_text(json.dumps(report, indent=2))
        if args.save_expected:
            with os.fdopen(os.open(args.save_expected, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as stream:
                json.dump(expected, stream)


if __name__ == "__main__":
    main()
