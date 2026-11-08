"""Build the published-edition archive offline; existing editions cannot be replaced."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
import sqlite3

from swimresults.results.standards.importer import (
    fetch_pdf_text, normalize_illinois_event_for_lookup, normalize_time,
    parse_illinois_senior_text, parse_illinois_text, parse_legacy_national_text,
    TIME_FINDER, time_to_seconds,
)
from swimresults.shared.season import SEASON_EPOCH_YEAR
from swimresults.shared.paths import DEFAULT_STANDARDS_DB_PATH, HISTORICAL_STANDARDS_PATH


ROW_COLUMNS = ("age_group", "gender", "event", "course", "standard", "meet_level", "time", "seconds")


def combined_illinois(text):
    text = text.split("2023-2024 ISI Age Group Time Standards", 1)[1].split("WOMEN", 1)[0]
    rows = []
    age_group = None
    for line in text.splitlines():
        for heading, group in (("10&Under", "10 & under"), ("11&12", "11-12"), ("13&14", "13-14")):
            if heading in line:
                age_group = group
        event = re.search(r"\d+(?:/\d+)?\s+(?:[Ff]ree|Back|Breast|Fly|IM)\b", line)
        if not event or "Relay" in line or age_group is None:
            continue
        left = TIME_FINDER.findall(line[:event.start()])
        right = TIME_FINDER.findall(line[event.end():])
        if len(left) not in (4, 6) or len(left) != len(right):
            continue
        courses = ("SCM", "SCY") if len(left) == 4 else ("LCM", "SCM", "SCY")
        for gender, values, ordered_courses in (("Female", left, courses), ("Male", right, tuple(reversed(courses)))):
            for index, time in enumerate(values):
                course = ordered_courses[index // 2]
                event_name = event[0].replace("free", "Free")
                if "/" in event_name:
                    distances, stroke = event_name.split(" ", 1)
                    event_name = f"{distances.split('/')[1 if course == 'SCY' else 0]} {stroke}"
                rows.append({"age_group": age_group, "gender": gender, "course": course,
                             "event": normalize_illinois_event_for_lookup(event_name),
                             "meet_level": "age_group_champs" if index % 2 == 0 else "regional",
                             "time": normalize_time(time), "seconds": time_to_seconds(time)})
    return rows


def build_archive(source_dir=None):
    editions = []

    def append(source, family, season, url, first_season, last_season, rows, expected_count=None):
        if expected_count is not None and len(rows) != expected_count:
            raise ValueError(f"Incomplete historical edition {source}: expected {expected_count} cuts, got {len(rows)}")
        encoded = sorted(
            ([row.get(key) if key != "seconds" else float(row[key]) for key in ROW_COLUMNS] for row in rows),
            key=lambda row: tuple(str(value) for value in row[:6]),
        )
        keys = [tuple(row[:6]) for row in encoded]
        if not encoded or len(set(keys)) != len(keys):
            raise ValueError(f"Empty or duplicate edition: {source}")
        editions.append({"source": source, "family": family, "source_season": season,
                         "source_url": url, "applies_from_season": first_season, "applies_through_season": last_season,
                         "sha256": hashlib.sha256(json.dumps(encoded).encode()).hexdigest(), "rows": encoded})

    def text(name, url):
        path = source_dir / f"{name}.txt" if source_dir else None
        return path.read_text() if path and path.exists() else fetch_pdf_text(url, layout=name.startswith("illinois"))

    for start in (2012, 2016, 2020):
        end = start + 4
        url = f"https://www.files.pvswim.org/time_stds/{end}MotivationalTimes.pdf"
        name = f"national_{start}_{end}"
        if start == 2012:
            url = "https://www.usaswimming.org/docs/default-source/governance/governance-lsc-website/rules_policies/rulebooks/2013-rulebook.pdf"
            name += "_traditional"
            path = source_dir / f"{name}.txt" if source_dir else None
            source_text = path.read_text() if path and path.exists() else fetch_pdf_text(url, layout=True)
            source_text = source_text.split("Traditional Age Groups", 1)[1].split("2013-2016 National Age Group Motivational Times — Single Year", 1)[0]
        else:
            source_text = text(name, url)
        append(name, "national", f"{start + 1}-{end}", url, start - SEASON_EPOCH_YEAR, end - SEASON_EPOCH_YEAR - 1,
               parse_legacy_national_text(source_text), expected_count=2568)

    for start, urls in (
        (2024, {
            "age_group": "https://www.gomotionapp.com/ilslsc/UserFiles/File/Times/Time%20Standards/2025-isi-14u-champ-time-standards_041478.pdf",
            "regional": "https://www.gomotionapp.com/ilslsc/UserFiles/File/Times/Time%20Standards/2025-isi-14u-reg-time-standards_078401.pdf",
            "winter": "https://www.gomotionapp.com/ilslsc/UserFiles/File/Times/Time%20Standards/2024-2025-senior-time-standards---winter_063352.pdf",
            "summer": "https://www.gomotionapp.com/ilslsc/UserFiles/File/Times/Time%20Standards/2024-2025-senior-time-standards---summer_059324.pdf",
        }),
        (2025, {
            "age_group": "https://www.gomotionapp.com/ilsyp/UserFiles/Image/QuickUpload/time-standards-25-26-age-group-champs-027998_064043.pdf",
            "regional": "https://www.gomotionapp.com/ilsyp/UserFiles/Image/QuickUpload/time-standards-25-26-regional-035896_047630.pdf",
            "winter": "https://www.gomotionapp.com/ilslsc/UserFiles/File/Times/Time%20Standards/2025-2026-senior-time-standards---winter_063330.pdf",
            "summer": "https://www.gomotionapp.com/ilccyh/UserFiles/Image/QuickUpload/2025-2026-senior-time-standards-summer_053324.pdf",
        }),
    ):
        for kind, url in urls.items():
            name = f"illinois_{start}_{start+1}_{kind}"
            args = {"source_name": name, "source_url": url, "source_season": f"{start}-{start+1}"}
            source_text = text(name, url).replace("10 & Under", "10 and Under")
            source_text = re.sub(r"(11|13)\s*&\s*(12|14)", r"\1&\2", source_text)
            source_text = source_text.replace("11-12", "11&12").replace("13-14", "13&14")
            if kind in {"winter", "summer"}:
                rows = parse_illinois_senior_text(source_text, **args, season=kind)
            else:
                rows = parse_illinois_text(source_text, **args, meet_level="regional" if kind == "regional" else "age_group_champs")
            for row in rows:
                row["event"] = normalize_illinois_event_for_lookup(row["event"])
            append(name, "illinois", args["source_season"], url, start - SEASON_EPOCH_YEAR, start - SEASON_EPOCH_YEAR, rows,
                   expected_count={"age_group": 508, "regional": 520, "winter": 168, "summer": 168}[kind])

    url = "https://www.gomotionapp.com/ilscs/UserFiles/Image/QuickUpload/2023-scst-speedo-fall-classic-psych-sheet-ver-1-101223_029040.pdf"
    rows = combined_illinois(text("illinois_2023_2024_combined", url))
    append("illinois_2023_2024_youth", "illinois", "2023-2024", url, 27, 27, rows, expected_count=508)

    connection = sqlite3.connect(DEFAULT_STANDARDS_DB_PATH.resolve().as_uri() + "?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    current = defaultdict(list)
    for row in connection.execute("SELECT * FROM time_standards"):
        current[row["source"]].append(dict(row))
    connection.close()
    for source, rows in current.items():
        row = rows[0]
        append(source, row["family"], row["source_season"], row["source_url"], row["applies_from_season"], row["applies_through_season"], rows)
    return {"columns": ROW_COLUMNS, "editions": editions}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path)
    parser.add_argument("--output", type=Path, default=HISTORICAL_STANDARDS_PATH)
    args = parser.parse_args()
    archive = build_archive(args.source_dir)
    if args.output.exists():
        old = json.loads(args.output.read_text())
        known = {edition["source"]: edition for edition in archive["editions"]}
        for edition in old["editions"]:
            if edition["source"] in known and known[edition["source"]] != edition:
                raise ValueError(f"Published editions are immutable: {edition['source']}")
        archive["editions"] = old["editions"] + [edition for edition in archive["editions"]
                                                  if edition["source"] not in {item["source"] for item in old["editions"]}]
    args.output.write_text(json.dumps(archive, separators=(",", ":")) + "\n")
    print(f"Archived {len(archive['editions'])} editions / {sum(len(edition['rows']) for edition in archive['editions'])} cuts")


if __name__ == "__main__":
    main()
