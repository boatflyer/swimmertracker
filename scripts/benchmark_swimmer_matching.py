from __future__ import annotations

import argparse
from dataclasses import replace
import json
from pathlib import Path
import platform
import random
import sqlite3
import statistics
import string
import time

from swimresults.imports.models import ParsedAthlete
from swimresults.imports.normalization import build_member_key
from swimresults.imports.repository import create_import_swimmer, save_identity_alias, upsert_identity_profile
from swimresults.imports.service import preview_meet_file
from tests._test_data import init_db


def make_workload(roster_size: int, incoming_count: int):
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    init_db(connection)
    randomizer = random.Random(20260906)
    athletes = []
    for index in range(roster_size):
        first, last = ["".join(randomizer.choices(string.ascii_lowercase, k=8)).title() for _ in range(2)]
        athlete = ParsedAthlete(
            source_file="synthetic.hy3", line_number=index + 1,
            gender="F" if index % 2 else "M", source_member_number=str(index + 1),
            first_name=first, last_name=last, preferred_name="", middle_initial="",
            age=12, usaswimming_id=f"S{index:013d}", dob=None, team_code="FMC", raw_record="",
        )
        swimmer_id = create_import_swimmer(connection, athlete, source_url=f"synthetic://{index}", imported_at="2026-09-06")[0]
        upsert_identity_profile(connection, swimmer_id, first_name=first, last_name=last,
                                preferred_name="", birth_date=None, updated_at="2026-09-06")
        saved = replace(athlete, usaswimming_id=None, source_member_number=f"saved-{index}")
        save_identity_alias(connection, source_kind="hy3", source_key=build_member_key(saved),
                            decision="match", swimmer_id=swimmer_id, source_name=f"{first} {last}",
                            source_gender=athlete.gender, source_birth_date=None, source_team_code="FMC",
                            created_at="2026-09-06", created_by="benchmark")
        athletes.append(athlete)
    connection.commit()
    incoming = athletes[:incoming_count]
    cases = {
        "saved": [replace(a, usaswimming_id=None, source_member_number=f"saved-{i}") for i, a in enumerate(incoming)],
        "usa_id": incoming,
        "exact_name": [replace(a, usaswimming_id=None) for a in incoming],
        "fuzzy_only": [replace(a, usaswimming_id=None, first_name=a.first_name[:-1] + "zz") for a in incoming],
    }
    cases["mixed"] = [cases[("saved", "usa_id", "exact_name", "fuzzy_only")[i % 4]][i] for i in range(incoming_count)]
    return connection, cases


def main():
    parser = argparse.ArgumentParser(description="Benchmark import preview CPU using synthetic data and isolated SQLite.")
    parser.add_argument("--roster", type=int, default=500)
    parser.add_argument("--incoming", type=int, default=300)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not 0 < args.incoming <= args.roster or args.runs < 1:
        parser.error("Require 0 < incoming <= roster and runs >= 1")
    connection, cases = make_workload(args.roster, args.incoming)
    report = {"python": platform.python_version(), "platform": platform.platform(),
              "roster": args.roster, "incoming": args.incoming, "runs": args.runs, "cases": {}}
    try:
        for name, athletes in cases.items():
            cpu, elapsed = [], []
            for run in range(args.runs + 1):
                wall_start, cpu_start = time.perf_counter_ns(), time.process_time_ns()
                preview = preview_meet_file(Path("synthetic.hy3"), connection, allowed_team_codes={"FMC"},
                                            parsed=(athletes, None, []), source_hash="synthetic")
                cpu_ms = (time.process_time_ns() - cpu_start) / 1_000_000
                wall_ms = (time.perf_counter_ns() - wall_start) / 1_000_000
                assert len(preview["review_rows"]) == args.incoming
                assert preview["matched_count"] == (0 if name == "fuzzy_only" else
                                                      args.incoming - args.incoming // 4 if name == "mixed" else args.incoming)
                if run:
                    cpu.append(round(cpu_ms, 3))
                    elapsed.append(round(wall_ms, 3))
            report["cases"][name] = {"cpu_ms": cpu, "elapsed_ms": elapsed,
                                      "median_cpu_ms": statistics.median(cpu),
                                      "median_elapsed_ms": statistics.median(elapsed)}
            print(f"{name}: CPU {statistics.median(cpu):.3f} ms; elapsed {statistics.median(elapsed):.3f} ms", flush=True)
    finally:
        connection.close()
    args.output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
