from __future__ import annotations

import argparse
import csv
import statistics
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path


def source_node_id(classname: str, name: str, project_root: Path) -> tuple[str, str]:
    parts = classname.split(".")
    for end in range(len(parts), 0, -1):
        candidate = project_root.joinpath(*parts[:end]).with_suffix(".py")
        if not candidate.exists():
            continue
        relative = candidate.relative_to(project_root).as_posix()
        class_parts = parts[end:]
        suffix = "::".join((*class_parts, name))
        return relative, f"{relative}::{suffix}"
    return classname, f"{classname}::{name}"


def timing_label(seconds: float) -> str:
    if seconds < 0.005:
        return "<0.01s"
    if seconds < 0.1:
        return "~0.01-0.10s"
    if seconds < 0.5:
        return "~0.1-0.5s"
    if seconds < 1:
        return "~0.5-1s"
    if seconds < 3:
        return "~1-3s"
    return ">3s"


def status_for(testcase: ET.Element) -> str:
    if testcase.find("failure") is not None:
        return "failed"
    if testcase.find("error") is not None:
        return "error"
    if testcase.find("skipped") is not None:
        return "skipped"
    return "passed"


def main() -> int:
    parser = argparse.ArgumentParser(description="Convert pytest JUnit XML into per-test timing reports.")
    parser.add_argument("junit_xml", type=Path)
    parser.add_argument("--csv", type=Path, required=True, dest="csv_path")
    parser.add_argument("--summary", type=Path, required=True, dest="summary_path")
    args = parser.parse_args()

    project_root = Path(__file__).resolve().parents[1]
    root = ET.parse(args.junit_xml).getroot()
    suite = root.find("testsuite") if root.tag == "testsuites" else root
    if suite is None:
        raise ValueError("JUnit XML does not contain a testsuite element.")

    rows: list[dict[str, str | float]] = []
    for testcase in suite.iter("testcase"):
        seconds = float(testcase.attrib.get("time", "0") or 0)
        source_file, node_id = source_node_id(
            testcase.attrib.get("classname", ""),
            testcase.attrib.get("name", ""),
            project_root,
        )
        rows.append(
            {
                "node_id": node_id,
                "source_file": source_file,
                "seconds": seconds,
                "estimate": timing_label(seconds),
                "status": status_for(testcase),
            }
        )

    args.csv_path.parent.mkdir(parents=True, exist_ok=True)
    with args.csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=("node_id", "source_file", "seconds", "estimate", "status"))
        writer.writeheader()
        for row in rows:
            writer.writerow({**row, "seconds": f"{float(row['seconds']):.3f}"})

    durations = [float(row["seconds"]) for row in rows]
    by_file: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        by_file[str(row["source_file"])].append(float(row["seconds"]))

    bucket_limits = (
        ("Under 0.01s", 0.01),
        ("0.01-0.10s", 0.10),
        ("0.10-0.50s", 0.50),
        ("0.50-1.00s", 1.00),
        ("1.00-3.00s", 3.00),
        ("Over 3.00s", float("inf")),
    )
    bucket_rows: list[tuple[str, int]] = []
    lower = 0.0
    for label, upper in bucket_limits:
        count = sum(lower <= value < upper for value in durations)
        bucket_rows.append((label, count))
        lower = upper

    slowest = sorted(rows, key=lambda row: float(row["seconds"]), reverse=True)[:20]
    file_rows = sorted(
        (
            (source_file, len(values), sum(values), statistics.median(values), max(values))
            for source_file, values in by_file.items()
        ),
        key=lambda row: row[2],
        reverse=True,
    )

    timestamp = suite.attrib.get("timestamp", "unknown")
    total_time = float(suite.attrib.get("time", "0") or 0)
    reported_tests = int(suite.attrib.get("tests", len(rows)) or len(rows))
    nested_subtests = max(0, reported_tests - len(rows))
    skipped = sum(row["status"] == "skipped" for row in rows)
    passed = sum(row["status"] == "passed" for row in rows)
    summary_lines = [
        "# Test timing snapshot",
        "",
        f"Measured `{timestamp}` with `uv run pytest tests/ -q --durations=0 --junitxml=/tmp/swimresults-pytest-timings.xml`.",
        "Timings are machine-specific estimates and include setup, test execution, and teardown for each collected top-level test.",
        "`unittest` subtests are included in their parent test's duration because pytest's JUnit output does not time them separately.",
        "",
        f"- Total wall time: **{total_time:.2f}s**",
        f"- Recorded top-level test rows: **{len(rows)}** ({passed} passed, {skipped} skipped)",
        f"- Nested `unittest` subtests included in parent timings: **{nested_subtests}**",
        f"- Median row: **{statistics.median(durations):.3f}s**",
        f"- 95th percentile row: **{statistics.quantiles(durations, n=20)[18]:.3f}s**",
        f"- Complete per-test data: [`test_timings.csv`](test_timings.csv)",
        "",
        "## Timing distribution",
        "",
        "| Duration | Top-level tests |",
        "| --- | ---: |",
        *(f"| {label} | {count} |" for label, count in bucket_rows),
        "",
        "## Slowest tests",
        "",
        "| Test | Seconds |",
        "| --- | ---: |",
        *(f"| `{row['node_id']}` | {float(row['seconds']):.3f} |" for row in slowest),
        "",
        "## Time by test file",
        "",
        "File totals overlap in wall-clock terms only when pytest runs concurrently; this suite currently runs serially.",
        "",
        "| File | Rows | Total seconds | Median | Slowest |",
        "| --- | ---: | ---: | ---: | ---: |",
        *(f"| `{source_file}` | {count} | {total:.3f} | {median:.3f} | {maximum:.3f} |" for source_file, count, total, median, maximum in file_rows),
        "",
        "## Regenerate",
        "",
        "```bash",
        "uv run pytest tests/ -q --durations=0 --junitxml=/tmp/swimresults-pytest-timings.xml",
        "uv run python scripts/report_pytest_timings.py /tmp/swimresults-pytest-timings.xml --csv docs/test_timings.csv --summary docs/test_timing_summary.md",
        "```",
    ]
    args.summary_path.write_text("\n".join(summary_lines) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
