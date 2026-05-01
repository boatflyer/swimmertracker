# HY3-Only Migration Plan

> Historical migration log: status bullets and phase notes in this document reflect checkpoints from the migration window and may not match the latest runtime behavior.

**Status:** paused mid-Phase 2 (Phase 1 complete, Phase 2 partial — see §12).

## Status checklist (2026-04-27)

- [x] Phase 1 archive legacy files
- [ ] Phase 2 remove /test/ sandbox fully and switch to /upload/ only
- [ ] Phase 3 add `intake/hy3_parser.py`
- [ ] Phase 4 add `intake/hy3_importer.py` + schema extraction
**Started:** 2026-04-22
**Authorizing request:** archive legacy SQLite DBs, remove /test/ sandbox, make system HY3-only (no dependencies on Swimcloud DB), improve HY3 intake (zip + .hy3 mixed multiselect, dedup). Sample files in `resources/`.

---

## 1. Objective

Make the HY3 file format the single source of truth for FMC swim results. After this migration:

- Legacy `results/fmc_swimcloud.sqlite`, CSV dumps, and the D1-only `results/hy3_swimmers.sqlite` are archived under `archives/`.
- `intake/fmc.py` (Swimcloud scraper) and `intake/gomotion.py` (GoMotion CSV merger) are deleted.
- A new `intake/hy3_parser.py` + `intake/hy3_importer.py` pipeline parses meet HY3 files and populates **the same `swimmers`/`swimmer_meets`/`results` tables** the view layer already reads from.
- `/test/` sandbox routes are removed; coaches use a single `/upload/` page that accepts both `.hy3` and `.zip` uploads, multi-select, with SHA-256 content dedup.

## 2. Non-goals / explicit limits

- **Historical Swimcloud data is discarded.** The archived `fmc_swimcloud.sqlite` held 18,058 results from scraping. None of that is restored by re-importing HY3 (HY3 files only contain the meets they exported). User accepted this.
- **Relay support is deferred.** F1/F2/F3 records are parsed but **not persisted to `results`** in v1 (the stroke/num_legs encoding is confirmed only for individual events; relays warrant their own validation pass). We count them and report `relays_skipped` in the import report.
- **Splits (G1 records) are parsed but not persisted.** The existing `results` schema has no splits column. Adding one is out of scope.
- **No schema reshape.** We keep `swimmers`/`swimmer_meets`/`results` column lists identical to today, populating Swimcloud-only columns with safe stubs (see §4). A later cleanup PR can drop the unused columns.
- **No GoMotion / scraper fallback.** Once deleted, they're deleted. The archive is the only rollback.

## 3. Architectural decisions

### 3.1 Two databases, same split as today
- `results/fmc.sqlite` (new default name; legacy `fmc_swimcloud.sqlite` is archived) — `swimmers`, `swimmer_meets`, `results`, `share_links`, `schema_migrations`. **Populated from HY3.**
- `results/fmc_hy3.sqlite` — bookkeeping: `hy3_imports` (with sha256), `hy3_members` (D1 roster, retained for the /upload/ result table), `hy3_swimmer_records` (raw audit). We keep this DB so the importer has a cheap dedup lookup and a place to stash raw records without bloating the results DB.
- `infra/database.migrate_hy3_tables` is deleted (cross-DB migration is obsolete).

### 3.2 Stable synthetic IDs
- `swimmer_id` (INTEGER) — derived from D1.hy3_member_number (always 5 digits in observed files). Cast to int. Fallback (missing/zero): CRC32 of `gender|last_name|first_name|dob` (stable across imports).
- `meet_id` (INTEGER) — CRC32 of `normalized_meet_name|start_date_YYYYMMDD`. Stable across re-imports.
- `season_id` (INTEGER) — derived from meet start_date using the existing convention `start_year = 1996 + season_id` (verified in `shared/time_utils.py:99-105` and `auth/web.py:332-333`). Sep-Aug season boundary: dates ≥ Sept 1 belong to the season starting that year; dates ≤ Aug 31 belong to the previous year's season. **TODO confirm** whether the app uses Sept 1 or Sept 15 boundary — check `shared/time_utils` or a Swimcloud fixture before coding.
- `result_url` (TEXT, NOT NULL — in PK) — synthetic stable key: `"hy3://{swimmer_id}/{meet_id}/{event_id}/{round_name}"`. Deterministic per-swim so `INSERT OR REPLACE` is idempotent.

### 3.3 Event ID and naming (verified against current code)
Reading `shared/time_utils.py:52-66` and `relays/service.py:84-95`, the canonical form is:

- `event_id` string = `"{stroke_int}|{distance_int}|{course}|{num_legs}"` e.g. `"1|200|Y|1"`.
- `event_stroke` TEXT: `"1"=FR, "2"=BK, "3"=BR, "4"=FL, "5"=IM, "6"=FR-R, "7"=MED-R`.
- `event_course` TEXT: `"Y"=SCY, "L"=LCM, "S"=SCM, "M"=SCM`.
- `event_name` TEXT: `"{distance} {stroke_code}"` where stroke_code is the 2-letter abbreviation (`FR`/`BK`/`BR`/`FL`/`IM`), e.g. `"200 FR"`. This is the format `shared/time_utils.standards_event_name` produces and what `relays/service._build_swimmer_entries` expects to decode.
- `num_legs` INTEGER: 1 for individual, 4 for relay.

HY3 → app stroke map: `A→1 (Free), B→2 (Back), C→3 (Breast), D→4 (Fly), E→5 (IM)`.
HY3 → app course map (time suffix letter): `Y→Y, L→L, S→S, M→M`.
HY3 → app round map (E2/F2 position 2): `P→"Prelims", F→"Finals", S→"Swim-off"`, other → `"TIM"` (time-trial).

### 3.4 Existing schema (quoted verbatim from `intake/fmc.py:523-574`)
```sql
CREATE TABLE swimmers (
    swimmer_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    gender TEXT NOT NULL,
    hometown TEXT,
    swimmer_age INTEGER,
    roster_page INTEGER NOT NULL,
    roster_url TEXT NOT NULL,
    swimmer_url TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    last_synced_at TEXT,
    last_error TEXT
);

CREATE TABLE swimmer_meets (
    swimmer_id INTEGER NOT NULL,
    meet_id INTEGER NOT NULL,
    meet_name TEXT NOT NULL,
    meet_date TEXT,
    meet_url TEXT NOT NULL,
    source_url TEXT NOT NULL,
    PRIMARY KEY (swimmer_id, meet_id)
);

CREATE TABLE results (
    swimmer_id INTEGER NOT NULL,
    meet_id INTEGER NOT NULL,
    season_id INTEGER,
    swimmer_age INTEGER,
    event_age TEXT,
    event_id TEXT NOT NULL,
    event_name TEXT NOT NULL,
    event_course TEXT,
    event_distance INTEGER,
    event_stroke TEXT,
    num_legs INTEGER,
    round_name TEXT,
    time_text TEXT NOT NULL,
    time_seconds REAL,
    place_text TEXT,
    improvement_text TEXT,
    flags TEXT,
    result_url TEXT,
    source_url TEXT NOT NULL,
    PRIMARY KEY (swimmer_id, meet_id, event_id, round_name, time_text, result_url)
);
```

This SQL moves to `infra/results_schema.py` in Phase 6.

## 4. HY3 → SQL column mapping

### 4.1 What the view layer actually reads (grep-verified)

**`swimmers/repository.py:13-49`** (swimmer summary — spreadsheet/list pages):
reads `swimmer_id, name, gender, swimmer_age, last_synced_at, last_error`.

**`spreadsheet/repository.py:20-45`** (spreadsheet by age group):
filters on `s.last_error IS NULL` and `s.swimmer_age IS NOT NULL`. Reads `r.event_*, r.time_*, r.season_id`.

**`relays/service.py:74-95`** (relay builder):
filters `r.event_course='Y'`, `COALESCE(r.num_legs,1)=1`, `r.event_stroke IN ('1','2','3','4')`, `r.time_seconds IS NOT NULL`.

**`swimmers/repository.py:117`** (swimmer detail results):
optional PB filter: `INSTR(',' || COALESCE(r.flags,'') || ',', ',PB,') > 0`. PB flag is off by default.

### 4.2 Mapping table — `swimmers` row (one per D1 across all imports for a swimmer)

| Column | Source | Notes |
|---|---|---|
| `swimmer_id` | `int(D1.hy3_member_number)` | Unique per swimmer. |
| `name` | `f"{preferred or first} {last}"` | Match existing display form. |
| `gender` | `D1.gender` ("M"/"F") | Single letter, matches existing data. |
| `hometown` | `NULL` | Unused by views. |
| `swimmer_age` | `max(D1.age across all imports)` | Latest-seen age wins. Views filter on IS NOT NULL. |
| `roster_page` | `0` | NOT NULL in schema, never read. |
| `roster_url` | `""` | NOT NULL in schema, never read. |
| `swimmer_url` | `""` | NOT NULL in schema, never read. |
| `last_seen_at` | `import_timestamp (ISO)` | NOT NULL. |
| `last_synced_at` | `import_timestamp (ISO)` | Read by swimmers summary (informational). |
| `last_error` | `NULL` | **Critical:** spreadsheet/relays filter requires NULL. |

### 4.3 Mapping table — `swimmer_meets` row (one per swimmer × meet)

| Column | Source | Notes |
|---|---|---|
| `swimmer_id` | From D1 | |
| `meet_id` | CRC32(normalized_meet_name \| start_date) | Stable synthetic. |
| `meet_name` | `B1.meet_name` | |
| `meet_date` | `B1.start_date` as `YYYY-MM-DD` | Format matches existing data. |
| `meet_url` | `""` | NOT NULL, unused. |
| `source_url` | `"hy3://{source_file_basename}"` | NOT NULL. Stable per file. |

### 4.4 Mapping table — `results` row (one per E1/E2 pair, individual only)

| Column | Source | Notes |
|---|---|---|
| `swimmer_id` | From E1 member_number | |
| `meet_id` | From B1 (§4.3) | |
| `season_id` | Derived from meet start_date (§3.2) | |
| `swimmer_age` | `D1.age` for this swimmer | Age at time of meet. |
| `event_age` | `NULL` | We don't decode the age-range field yet; event_age is optional. |
| `event_id` | `f"{stroke_int}\|{distance}\|{course}\|1"` | See §3.3. |
| `event_name` | `f"{distance} {stroke_code}"` | See §3.3. |
| `event_course` | From E2 time suffix letter | `Y`/`L`/`S`/`M`. |
| `event_distance` | E1 distance field (see §5 on encoding) | |
| `event_stroke` | Mapped from E1 stroke letter | `"1"`..`"5"` string. |
| `num_legs` | `1` | |
| `round_name` | From E2 position 2 (P/F/S) | `"Prelims"`/`"Finals"`/`"Swim-off"`/`"TIM"`. |
| `time_text` | Canonical `MM:SS.hh` or `SS.hh` | Deterministic format (see §4.5). |
| `time_seconds` | Float parsed from E2 time | |
| `place_text` | `NULL` | HY3 has a place field but v1 skips it. |
| `improvement_text` | `NULL` | Swimcloud-specific. |
| `flags` | `NULL` | PB computation deferred. |
| `result_url` | `f"hy3://{swimmer_id}/{meet_id}/{event_id}/{round_name}"` | NOT NULL in PK. |
| `source_url` | `"hy3://{source_file_basename}"` | NOT NULL. |

### 4.5 `time_text` canonical format
- If seconds < 60: `"{seconds:.2f}"` → `"58.47"`.
- If seconds ≥ 60: `"{minutes}:{seconds:05.2f}"` → `"2:12.18"`.
- Verify format against a sample existing row: `{'time_text': '649.71', 'time_seconds': 649.71}` (from original summary). Hmm — 649.71 is stored un-split. That suggests the Swimcloud format sometimes stored raw seconds. We should match whichever the *view layer* displays correctly; grep for `time_text` consumers before finalizing.

**Action:** in Phase 3, add a test that imports a fixture, reads a known swim (e.g. IHSA sample D1F28852 200 IM, expected 1:32.18 or 132.18), and asserts the spreadsheet/swimmer-detail page renders it correctly.

## 5. HY3 record format reference

### 5.1 Verified offsets (from `intake/hy3tosqlite.py:154-174`, existing D1 parser)
Lines are padded to 130 chars (trailing 2 chars = checksum, ignored). Python slicing (0-indexed).

**D1** (swimmer):
- `[2:3]` gender
- `[3:8]` hy3_member_number (5 chars, digits)
- `[8:28]` last_name (20 chars)
- `[28:48]` first_name (20 chars)
- `[48:68]` preferred_name (20 chars)
- `[68:69]` middle_initial
- `[69:71]` age
- `[71:85]` or `[69:83]` USA-Swimming ID (inconsistent)
- `[87:95]` dob MMDDYYYY
- `[95:100]` team_code (5 chars, first 4 significant)

### 5.2 Offsets inferred from sample IHSA file (⚠ verify with fixture test)
From `resources/Meet Results-IHSA Girls State Championships-14Nov2025-001.hy3`:

**A1** (file header, 1 occurrence): ignore entirely.

**B1** (meet info, 1 occurrence):
- `[2:47]` meet_name (45 chars)
- `[47:92]` facility (45 chars)
- `[92:100]` start_date MMDDYYYY
- `[100:108]` end_date MMDDYYYY
- `[108:116]` age_up_date MMDDYYYY

**B2** (meet config, 1 occurrence):
- `[92:93]` or similar: course letter. ⚠ inspect fixture.

**C1** (team, one per team in file):
- `[2:6]` team_code (4 chars, e.g. `"ALTH"`, `"FMC "`, `"ARGO"`)
- `[7:47]` team_name

**E1** (individual event declaration):
- `[2:3]` swimmer gender
- `[3:8]` hy3_member_number
- `[8:13]` last_name first-5
- `[13:14]` event gender (F/M/X)
- `[14:15]` event type (G=age group, O=open)
- `[18:21]` distance (3 chars right-justified, e.g. `"200"`, `"500"`, `"100"`)
- `[21:22]` stroke letter (A/B/C/D/E/F)
- `[24:28]` age range code (e.g. `"0109"`) — we skip decoding
- **Mile (1650yd / 1500m) anomaly:** sample shows `"  11F"` at `[17:22]` where stroke "F" and distance " 11" appear together (e.g. `E1F29276StaniFG    11F  0109`). Hy-Tek encodes mile events with stroke code "F" and distance code "11". Mapping: stroke "F" + code "11" + course Y → 1650 Free; stroke "F" + code "10" + course Y → 1000 Free; stroke "F" + code "15" + course L → 1500 Free.
  - In `event_stroke` we still emit `"1"` (Free).
  - In `event_distance` we expand: `{"11": 1650, "10": 1000, "15": 1500, "16": 1650}` — ⚠ verify all variants against both sample files.

**E2** (individual event time, 1-1 with preceding E1):
- `[2:3]` round (P/F/S)
- `[3:11]` time (8 chars right-justified, decimal seconds)
- `[11:12]` course (Y/L/S/M)
- `[~92:100]` swim_date MMDDYYYY — ⚠ verify exact offset; in sample the date appears in a column block separated by spaces.

**F1/F2/F3** (relay declaration/time/legs): parsed but not persisted in v1.

**G1** (splits): skipped in v1.

**Parser strategy:** write the parser with **named offset constants** + unit tests that load the fixture and assert known counts (92 × C1, 517 × D1, 555 × E1/E2, 153 × F1/F2/F3 for IHSA file). Any offset error shows up immediately.

## 6. Tenant team-code configuration

Add `team_codes: frozenset[str]` to `app/tenants.Tenant`. Default for FMC tenant: `frozenset({"FMC"})`. The importer filters E1 rows by the current C1 team's code. Rows outside the set are counted as `excluded_count` but not imported.

`infra/bootstrap.py` passes `tenant.team_codes` into `app.config["HY3_TEAM_CODES"]`. `hy3/web.py.hy3_upload` reads it and passes to the importer.

## 7. Module layout (target state)

```
intake/
  hy3_parser.py       # pure functions: parse_hy3_bytes() -> ParsedFile
  hy3_importer.py     # persistence: import_hy3_file() -> ImportReport
  standards.py        # UNCHANGED (standards PDF loader)

infra/
  results_schema.py   # init_results_db() — moved from intake/fmc.init_db
  hy3_schema.py       # init_hy3_db() — moved from intake/hy3tosqlite.init_db
  database.py         # connect_results_db, connect_hy3_db (migrate_hy3_tables deleted)
  ...

hy3/
  service.py          # save_uploaded_hy3_files (accepts .hy3+.zip), hy3_display_name, hy3_summary_counts, expand_zip_uploads
  web.py              # hy3_upload route (GET/POST), hy3_import JSON API

app/
  factory.py          # imports from infra.results_schema, infra.hy3_schema
  tenants.py          # Tenant gains team_codes
  # compat.py DELETED (callers import from *.service directly)

templates/
  hy3_upload.html     # (renamed from test_upload.html)
  # test.html DELETED

# deleted:
intake/fmc.py
intake/gomotion.py
intake/hy3tosqlite.py  (replaced by parser + importer)
app/compat.py
```

## 8. Phase-by-phase plan

Each phase ends with **one commit**. Commits are **not auto-run** — ask the user before `git commit`. The commit messages here are proposals.

### Phase 1 — archive legacy files ✅ DONE
Moved: `results/fmc_swimcloud.sqlite`, `results/fmc_swim_times.csv`, `results/gomotion_myrecords.csv`, `results/hy3_swimmers.sqlite` → `archives/2026-04-22-legacy-swimcloud/`.
**Commit proposal:** `archive: move legacy Swimcloud/HY3-roster DBs to archives/`.

### Phase 2 — remove /test/ sandbox, rename route ⏳ IN PROGRESS

Done so far:
- [x] `templates/test.html` deleted
- [x] `templates/test_upload.html` renamed to `hy3_upload.html`
- [x] `templates/base.html` sidebar updated to call `hy3_upload` endpoint
- [x] `auth/web.py:46` coach_only_endpoints updated

Remaining:
- [ ] `hy3/web.py`: delete `test_sandbox` (`/test/`) view; rename `test_upload` → `hy3_upload` with route `/upload/`; delete the hy3_import unused params (`fetch_import_rows_fn`, `fetch_member_summaries_fn`, `fetch_member_records_fn`, `hy3_display_name_fn`, `hy3_summary_counts_fn`) since the sandbox is the only caller.
- [ ] `templates/hy3_upload.html`: update form `action="{{ url_for('hy3_upload') }}"`; `accept=".hy3,.HY3,.zip,.ZIP"`; remove "Back To Sandbox" button; add columns for `status`, `meet_name`, `excluded_count` in the results table.
- [ ] `app/factory.py`: stop passing the sandbox-only dependencies into `register_hy3_routes`.

**Commit proposal:** `feat(hy3): replace /test/ sandbox with /upload/ route`.

### Phase 3 — write `intake/hy3_parser.py`
Pure-function parser, zero DB access. Returns dataclasses:

```python
@dataclass(frozen=True) class ParsedMeet:
    name: str; facility: str; start_date: date; end_date: date; course: str

@dataclass(frozen=True) class ParsedSwimmerRoster:
    hy3_member_number: int; gender: str; last_name: str; first_name: str
    preferred_name: str; middle_initial: str; age: int | None
    dob: date | None; team_code: str

@dataclass(frozen=True) class ParsedIndividualResult:
    hy3_member_number: int; team_code: str
    event_stroke: str; event_distance: int; event_course: str
    round_name: str; time_seconds: float; swim_date: date

@dataclass(frozen=True) class ParsedRelayResult:
    team_code: str; relay_stroke: str; event_distance: int; event_course: str
    round_name: str; time_seconds: float; swim_date: date
    leg_member_numbers: list[int]

@dataclass(frozen=True) class ParsedFile:
    meet: ParsedMeet
    roster: list[ParsedSwimmerRoster]
    individual_results: list[ParsedIndividualResult]
    relay_results: list[ParsedRelayResult]

def parse_hy3_bytes(raw: bytes, *, source_name: str) -> ParsedFile: ...
```

Parser reads latin-1 decoded lines (matches `intake/hy3tosqlite.py:188`). Each record padded to 130 chars. State machine: C1 → current_team_code; D1 → roster + current_swimmer; E1 → current_event; E2 → emit ParsedIndividualResult.

**Test:** `tests/test_hy3_parser.py` imports IHSA fixture and asserts:
- `len(parsed.roster) == 517`
- `len(parsed.individual_results) == 555`
- `len(parsed.relay_results) == 153`
- `parsed.meet.name == "IHSA Girls State Championships"`
- A specific swimmer (`28852 Emalee Fruechte`) is present with 200 IM at 132.18Y Prelims.

**Commit proposal:** `feat(intake): add HY3 parser with fixture tests`.

### Phase 4 — write `intake/hy3_importer.py` + `infra/results_schema.py`
First, extract the `init_results_db` SQL from `intake/fmc.py:523-574` verbatim into a new `infra/results_schema.py`:
```python
def init_results_db(connection: sqlite3.Connection) -> None:
    connection.executescript("""<same SQL as §3.4>""")
    connection.commit()
```
Update `app/factory.py:55` to import from there.

Then `intake/hy3_importer.py`:

```python
def import_hy3_file(
    *, results_conn, hy3_conn, path: Path,
    team_codes: frozenset[str],
    imported_at: str | None = None,
) -> ImportReport:
    sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
    existing = hy3_conn.execute("SELECT 1 FROM hy3_imports WHERE sha256=?", (sha256,)).fetchone()
    if existing:
        return ImportReport(status="skipped-duplicate", ...)

    parsed = parse_hy3_bytes(path.read_bytes(), source_name=path.name)
    meet_id = crc32_meet(parsed.meet)
    season_id = season_id_for_date(parsed.meet.start_date)

    kept_roster = [s for s in parsed.roster if s.team_code in team_codes]
    kept_indivs = [r for r in parsed.individual_results if r.team_code in team_codes]

    upsert_swimmers(results_conn, kept_roster, imported_at)
    upsert_swimmer_meets(results_conn, kept_roster, meet_id, parsed.meet, source_file=path.name)
    upsert_results(results_conn, kept_indivs, meet_id=meet_id, season_id=season_id,
                   swimmer_ages_by_id=..., source_file=path.name)

    record_hy3_import(hy3_conn, path, sha256, counts=..., imported_at=imported_at)
    record_hy3_members(hy3_conn, kept_roster, imported_at)  # keep existing hy3_members table

    return ImportReport(status="ok", meet_name=..., imported_count=..., excluded_count=...,
                        relays_skipped=len(parsed.relay_results))
```

`upsert_results` uses `INSERT OR REPLACE` so re-importing the same file (different path) updates in-place. Since `sha256` dedup at the file level already blocks the common case, INSERT OR REPLACE is just a safety net for re-parses.

The `hy3_imports` table gains `sha256 TEXT UNIQUE` via a new migration (`migrations/hy3/002-add-sha256.sql`).

**Test:** `tests/test_hy3_importer.py` — end-to-end against a temp DB:
- Import IHSA fixture with `team_codes={"FMC"}`. Assert row counts in swimmers/swimmer_meets/results.
- Re-import same file → `status=="skipped-duplicate"`, counts unchanged.
- Import IHSA fixture with `team_codes={"ALTH"}` into a fresh DB → different swimmer count.
- Spreadsheet query over imported data returns the expected swimmer listing (smoke check that the view layer still works).

**Commit proposal:** `feat(intake): add HY3 importer writing to shared results tables`.

### Phase 5 — upload UX (zips + dedupe feedback)
- `hy3/service.py`:
  - Rewrite `save_uploaded_hy3_files`: accept `.hy3` and `.zip`. For zips: open in-memory with `zipfile`, extract `.hy3` members, persist each as its own file under `upload_dir` (so we still have audit trail), return the list of extracted `.hy3` paths. Reject archives containing no `.hy3` members.
  - Add `import_uploaded_hy3_files(results_conn, hy3_conn, paths, team_codes)` that loops `import_hy3_file`.
- `hy3/web.py::hy3_upload`: call `import_uploaded_hy3_files`, pass the result list to the template.
- `templates/hy3_upload.html`: per-file result row with status badge (`ok`/`skipped-duplicate`/`error`), meet name, imported count, excluded count, relays skipped.
- `POST /api/hy3/import` endpoint: update response schema to include the same fields.

**Test:**
- Unit: `test_save_uploaded_hy3_files_accepts_zip_and_hy3`, `test_zip_without_hy3_rejected`.
- Integration: upload via Flask test client (multipart) a zip containing the IHSA .hy3; assert 1 import, N rows.

**Commit proposal:** `feat(hy3): accept .zip uploads and surface dedup/exclusion counts`.

### Phase 6 — delete legacy modules
- Delete: `intake/fmc.py`, `intake/gomotion.py`, `intake/hy3tosqlite.py` (after confirming no tests import it outside the rewritten ones), `app/compat.py`.
- Delete: `infra/database.migrate_hy3_tables`.
- `app/factory.py`:
  - Line 55 import now comes from `infra.results_schema` (done in Phase 4).
  - Line 85 `DEFAULT_DB_PATH = Path("results/fmc.sqlite")`.
  - Remove all references to the deleted sandbox-only callables.
- `app/config.py:14` `results_db_path: Path = Path("results/fmc.sqlite")`.
- `webapp.py`: drop `from app.compat import *` style re-exports. Any external script importing from `webapp` gets updated to import from the canonical package.

**Test:** run full pytest suite; adjust any import that still references deleted modules.

**Commit proposal:** `refactor: delete Swimcloud/GoMotion intake and compat shim`.

### Phase 7 — rewrite tests
- Delete `tests/test_fmc.py`, `tests/test_gomotion.py`.
- Rewrite `tests/test_hy3tosqlite.py` → `tests/test_hy3_parser.py` + `tests/test_hy3_importer.py` (see phases 3/4).
- `tests/test_infra_database.py`: remove `migrate_hy3_tables` cases; add coverage for `results_schema.init_results_db` and `hy3_schema.init_hy3_db`.
- `tests/test_routes_auth_matrix.py`: replace `test_sandbox` references (delete), rename `test_upload` matrix → `hy3_upload`.
- `tests/test_webapp.py`: update `test_hy3_import_route` / `test_hy3_test_routes` to point at the new `/upload/` route and new dataclass-based importer.
- New: `tests/test_hy3_end_to_end.py` — spin up a Flask test client, upload zipped fixture, assert spreadsheet endpoint serves rendered HTML containing a known swimmer.

**Commit proposal:** `test: rewrite intake tests against new HY3 pipeline`.

### Phase 8 — update docs
Edit (don't rewrite from scratch):
- `docs/README.md`: data source paragraph.
- `docs/coach-guide.md`: "uploading results" walkthrough → new /upload/ page, zip support, dedupe behavior. Screenshots may need re-taking.
- `docs/implementation.md`: architecture diagram / pipeline description.
- `docs/handoff.md`: drop Swimcloud scraper sections; add HY3 pipeline notes.
- `docs/Plan.md`: mark the migration done and link this plan.
- `docs/hosting.md`: remove any Swimcloud cron / Playwright install notes.
- `docs/multi-club.md`: add per-tenant `team_codes` config note.

**Commit proposal:** `docs: update for HY3-only pipeline`.

### Phase 9 — prune `pyproject.toml`
- Remove scripts: `sync-fmc-times`, `sync-gomotion-results`.
- Verify usage then remove deps: `beautifulsoup4`, `playwright`. **Keep** `pypdf` if `standards/loader.py` or `intake/standards.py` still uses it (they do — `intake/standards.py:24,29` references PDFs but pypdf usage is elsewhere — grep before deleting).

**Commit proposal:** `chore: drop Swimcloud/GoMotion dependencies and scripts`.

## 9. Test plan summary

| Phase | New / touched tests | Gate |
|---|---|---|
| 3 | `tests/test_hy3_parser.py` | Record counts + known swimmer from fixture. |
| 4 | `tests/test_hy3_importer.py`, `test_infra_database.py` updates | Idempotent re-import; team filter; spreadsheet smoke. |
| 5 | `tests/test_hy3_web.py` | Zip + .hy3 multipart upload, dedup response. |
| 6 | full `pytest` | No import errors after module deletions. |
| 7 | routes matrix, end-to-end | Auth boundaries intact with renamed routes. |

Gate for "migration complete": `pytest` green + manual smoke test — start dev server, upload both sample HY3 files via the UI, verify swimmer list / spreadsheet / relay pages all render with data.

## 10. Risk register

| Risk | Likelihood | Mitigation |
|---|---|---|
| Offset error in E1/E2 parser silently drops rows | High | Record-count assertions in `test_hy3_parser.py`; verify known-swimmer time end-to-end. |
| Mile (1650/1500) distance encoding is wrong | Medium | Fixture test covers a mile entry; plan doc §5.2 tracks the decoding table. |
| Season-id boundary (Sep 1 vs Sep 15) differs from existing data | Medium | Read `shared/time_utils` + inspect an archived row's season_id before coding importer. |
| `time_text` format divergence from view expectations | Medium | Smoke test renders a known swimmer's detail page. |
| `last_error IS NULL` filter excludes all imported swimmers | Low | Mapping table §4.2 pins last_error=NULL; covered by spreadsheet smoke. |
| HY3 samples don't cover all record variants | Medium | Log unknown records in parser; warn on import. User has 2 samples; can add more. |
| Deleting `intake/hy3tosqlite.py` breaks an unknown external caller | Low | Phase 6 greps for all callers before deletion. |

## 11. Rollback

- **Phase 1:** `git revert <phase1-commit>` + `mv archives/2026-04-22-legacy-swimcloud/* results/`.
- **Phases 2–9:** each is its own commit — `git revert` the range, restore archived DB into `results/`, restart app.
- **Full rollback to pre-migration:** `git reset --hard 5d3aed1` (user-only — ask first).

## 12. Current state at plan write-time (2026-04-22)

- ✅ Phase 1 archive complete on disk (untracked in git).
- 🟡 Phase 2 partial: `base.html` + `auth/web.py` + template rename done; **`hy3/web.py` route handlers still named `test_sandbox`/`test_upload`** — the app is currently broken because `base.html` calls `url_for('hy3_upload')` but that endpoint doesn't exist yet. `templates/hy3_upload.html` still contains old `url_for('test_upload')` / `url_for('test_sandbox')` references.
- Phases 3–9 not started.

**Next action after plan review:** resume Phase 2 by editing `hy3/web.py` + `templates/hy3_upload.html` so the app boots. Then gate on user confirmation before moving to Phase 3.

---

*Reference files: `intake/fmc.py:523-574` (schema), `intake/hy3tosqlite.py:154-174` (D1 offsets), `shared/time_utils.py:52-66` (event coding), `swimmers/repository.py:13-49` + `spreadsheet/repository.py:20-45` + `relays/service.py:74-95` (column reads). Sample fixtures: `resources/Meet Results-IHSA Girls State Championships-14Nov2025-001.hy3`, `resources/Meet Results-2025 SC Illinois Senior Championships-06Mar2025-001.hy3`.*
