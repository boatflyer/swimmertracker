from __future__ import annotations

import argparse
import csv
import json
import random
import re
import sqlite3
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from typing import Iterable
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urljoin, urlparse
from urllib.request import Request, urlopen

from bs4 import BeautifulSoup

BASE_URL = "https://www.swimcloud.com"
DEFAULT_TEAM_ID = 8756
DEFAULT_SEASON_ID = 29
DEFAULT_GENDERS = ("M", "F")
DEFAULT_USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36"
DEFAULT_MAX_REQUESTS_PER_SECOND = 10
DEFAULT_WORKERS = 2
DEFAULT_MAX_RETRIES = 5
DEFAULT_COOLDOWN_SECONDS = 5.0
DEFAULT_MIN_SEASON_ID = 29
DEFAULT_REQUEST_SLEEP_SECONDS = 0.25
DEFAULT_ROSTER_AGEGROUPS = ("1518", "1314", "1112", "0910", "UN08")
TIME_RE = re.compile(r"^(?:(?P<minutes>\d+):)?(?P<seconds>\d{1,2}\.\d{2})$")


class RequestScheduler:
    def __init__(
        self,
        *,
        max_requests: int,
        per_seconds: float,
        request_sleep_seconds: float,
        cooldown_seconds: float,
        max_retries: int,
    ) -> None:
        self.max_requests = max_requests
        self.per_seconds = per_seconds
        self.request_sleep_seconds = request_sleep_seconds
        self.cooldown_seconds = cooldown_seconds
        self.max_retries = max_retries
        self.timestamps: deque[float] = deque()
        self.cooldown_until = 0.0
        self.lock = Lock()

    def acquire(self) -> None:
        while True:
            wait_time = 0.0
            with self.lock:
                now = time.monotonic()
                if now < self.cooldown_until:
                    wait_time = self.cooldown_until - now
                else:
                    while self.timestamps and now - self.timestamps[0] >= self.per_seconds:
                        self.timestamps.popleft()
                    if len(self.timestamps) < self.max_requests:
                        self.timestamps.append(now)
                        return
                    wait_time = self.per_seconds - (now - self.timestamps[0])
            time.sleep(max(wait_time, 0.001))

    def cooldown(self, delay: float) -> None:
        with self.lock:
            now = time.monotonic()
            self.cooldown_until = max(self.cooldown_until, now + delay)
            self.timestamps.clear()

    def retry_delay(self, error: HTTPError, attempt: int) -> float:
        retry_after = error.headers.get("Retry-After")
        if retry_after:
            try:
                return max(float(retry_after), self.cooldown_seconds) + random.uniform(0.0, 0.5)
            except ValueError:
                pass
        return min(self.cooldown_seconds * (attempt + 1), 60.0) + random.uniform(0.0, 0.5)

    def fetch(self, url: str, headers: dict[str, str]) -> str:
        for attempt in range(self.max_retries + 1):
            self.acquire()
            request = Request(url, headers=headers)
            try:
                with urlopen(request) as response:
                    return response.read().decode("utf-8")
            except HTTPError as error:
                if error.code != 429 or attempt >= self.max_retries:
                    raise
                delay = self.retry_delay(error, attempt)
                self.cooldown(delay)
                debug(f"[http] 429 global cooldown attempt={attempt + 1} wait={delay:.1f}s url={url}")
            finally:
                time.sleep(self.request_sleep_seconds)


REQUEST_SCHEDULER = RequestScheduler(
    max_requests=DEFAULT_MAX_REQUESTS_PER_SECOND,
    per_seconds=1.0,
    request_sleep_seconds=DEFAULT_REQUEST_SLEEP_SECONDS,
    cooldown_seconds=DEFAULT_COOLDOWN_SECONDS,
    max_retries=DEFAULT_MAX_RETRIES,
)
PRINT_LOCK = Lock()


def debug(message: str, *, enabled: bool = True) -> None:
    if not enabled:
        return
    with PRINT_LOCK:
        print(message, flush=True)


@dataclass(frozen=True)
class Swimmer:
    swimmer_id: int
    name: str
    gender: str
    hometown: str | None
    roster_page: int
    roster_url: str
    swimmer_url: str


@dataclass(frozen=True)
class MeetReference:
    swimmer_id: int
    meet_id: int
    meet_name: str
    meet_date: str | None
    meet_url: str
    source_url: str


@dataclass(frozen=True)
class SwimResult:
    swimmer_id: int
    meet_id: int
    meet_name: str
    meet_date: str | None
    season_id: int | None
    swimmer_age: int | None
    event_age: str | None
    event_id: str
    event_name: str
    event_course: str | None
    event_distance: int | None
    event_stroke: str | None
    num_legs: int | None
    round_name: str | None
    time_text: str
    time_seconds: float | None
    place_text: str | None
    improvement_text: str | None
    flags: str | None
    result_url: str | None
    source_url: str


def latest_swimmer_age(rows: Iterable[dict[str, object]]) -> int | None:
    latest_date: str | None = None
    latest_age: int | None = None
    for row in rows:
        swimmer_age_raw = row.get("swimmerage")
        if swimmer_age_raw in (None, ""):
            continue
        try:
            swimmer_age = int(swimmer_age_raw)
        except (TypeError, ValueError):
            continue
        swim_date = normalize_meet_date(str(row.get("dateofswim") or ""))
        if latest_date is None or (swim_date is not None and swim_date >= latest_date):
            latest_date = swim_date or latest_date
            latest_age = swimmer_age
    return latest_age


def filter_results_by_min_season(results: Iterable[SwimResult], min_season_id: int) -> list[SwimResult]:
    return [
        result
        for result in results
        if result.season_id is not None and result.season_id >= min_season_id
    ]


def fetch_html(url: str, *, ajax: bool = False) -> str:
    headers = {"User-Agent": DEFAULT_USER_AGENT}
    if ajax:
        headers["X-Requested-With"] = "XMLHttpRequest"
    return REQUEST_SCHEDULER.fetch(url, headers)


def fetch_json(url: str) -> list[dict[str, object]]:
    return json.loads(fetch_html(url))


def parse_time_to_seconds(value: str | None) -> float | None:
    if not value:
        return None
    text = value.strip()
    match = TIME_RE.match(text)
    if not match:
        try:
            return float(text)
        except ValueError:
            return None
    minutes = int(match.group("minutes") or 0)
    seconds = float(match.group("seconds"))
    return minutes * 60 + seconds


def normalize_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = " ".join(value.replace("\xa0", " ").split())
    return cleaned or None


def normalize_meet_date(value: str | None) -> str | None:
    text = normalize_text(value)
    if not text:
        return None
    candidate = text.replace(".", "")
    candidate = candidate.replace("Sept ", "Sep ")
    for fmt in ("%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(candidate, fmt).date().isoformat()
        except ValueError:
            continue
    return text


def build_event_id(payload: dict[str, object]) -> str:
    pieces: list[str] = []
    for key in ("eventstroke", "eventdistance", "eventcourse", "numlegs"):
        value = payload.get(key)
        if value in (None, "", 0, "0"):
            continue
        pieces.append(str(value))
    return "|".join(pieces)


def display_event_name(payload: dict[str, object]) -> str:
    stroke_names = {
        "1": "Free",
        "2": "Back",
        "3": "Breast",
        "4": "Fly",
        "5": "IM",
        "6": "Free Relay",
        "7": "Medley Relay",
        "H": "Diving",
    }
    course_names = {
        "Y": "Y",
        "L": "L",
        "S": "S",
        "M": "M",
    }
    distance = payload.get("eventdistance")
    stroke = stroke_names.get(str(payload.get("eventstroke")), str(payload.get("eventstroke") or ""))
    course = course_names.get(str(payload.get("eventcourse")), str(payload.get("eventcourse") or ""))
    parts = [str(part) for part in (distance, course, stroke) if part not in (None, "", "None")]
    return " ".join(parts).strip()


def roster_page_url(*, team_id: int, gender: str, season_id: int, page: int, agegroup: str | None = None) -> str:
    query = {
        "page": page,
        "gender": gender,
        "season_id": season_id,
        "sort": "name",
    }
    if agegroup:
        query["agegroup"] = agegroup
    return f"{BASE_URL}/team/{team_id}/roster/?{urlencode(query)}"


def parse_roster_page(html: str, *, gender: str, page: int, roster_url: str) -> list[Swimmer]:
    soup = BeautifulSoup(html, "html.parser")
    swimmers: list[Swimmer] = []
    seen_ids: set[int] = set()
    for row in soup.select("table tbody tr"):
        cells = row.find_all("td")
        if len(cells) < 2:
            continue
        link = cells[1].find("a", href=re.compile(r"^/swimmer/\d+/?$"))
        if link is None:
            continue
        swimmer_id = int(link["href"].strip("/").split("/")[-1])
        if swimmer_id in seen_ids:
            continue
        seen_ids.add(swimmer_id)
        swimmers.append(
            Swimmer(
                swimmer_id=swimmer_id,
                name=normalize_text(link.get_text(" ", strip=True)) or f"swimmer-{swimmer_id}",
                gender=gender,
                hometown=None,
                roster_page=page,
                roster_url=roster_url,
                swimmer_url=urljoin(BASE_URL, link["href"]),
            )
        )
    return swimmers


def parse_swimmer_meets(html: str, *, swimmer_id: int, source_url: str) -> list[MeetReference]:
    soup = BeautifulSoup(html, "html.parser")
    meets: list[MeetReference] = []
    seen_ids: set[int] = set()
    for link in soup.select('a[href*="/times/latest/?meet_id="]'):
        href = link.get("href")
        if not href:
            continue
        parsed = urlparse(href)
        meet_values = parse_qs(parsed.query).get("meet_id")
        if not meet_values:
            continue
        meet_id = int(meet_values[0])
        if meet_id in seen_ids:
            continue
        seen_ids.add(meet_id)
        divs = link.find_all("div")
        meet_name = normalize_text(divs[0].get_text(" ", strip=True) if divs else link.get_text(" ", strip=True))
        meet_date = normalize_meet_date(divs[1].get_text(" ", strip=True) if len(divs) > 1 else None)
        meets.append(
            MeetReference(
                swimmer_id=swimmer_id,
                meet_id=meet_id,
                meet_name=meet_name or f"meet-{meet_id}",
                meet_date=meet_date,
                meet_url=f"{BASE_URL}/results/{meet_id}",
                source_url=urljoin(BASE_URL, href),
            )
        )
    return meets


def parse_times_page_metadata(html: str) -> tuple[int, list[int]]:
    soup = BeautifulSoup(html, "html.parser")
    container = soup.find(id="swimmer-profile-times")
    if container is None:
        raise ValueError("Missing swimmer-profile-times container.")
    swimmer_id = int(container["data-swimmer-id"])
    season_ids = json.loads(container.get("data-season-ids", "[]"))
    return swimmer_id, [int(season_id) for season_id in season_ids]


def parse_meet_results(
    html: str,
    *,
    swimmer_id: int,
    meet_id: int,
    meet_name: str,
    meet_date: str | None,
    source_url: str,
) -> list[SwimResult]:
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table", class_=re.compile(r"\bc-table-clean\b"))
    if table is None:
        return []

    results: list[SwimResult] = []
    for row in table.select("tbody tr"):
        cells = row.find_all("td")
        if len(cells) < 5:
            continue
        event_cell = cells[0]
        event_name = normalize_text(event_cell.find("strong").get_text(" ", strip=True) if event_cell.find("strong") else event_cell.get_text(" ", strip=True))
        round_name = None
        round_tag = event_cell.find("span")
        if round_tag is not None:
            round_name = normalize_text(round_tag.get_text(" ", strip=True))

        time_link = cells[1].find("a")
        time_text = normalize_text(time_link.get_text(" ", strip=True) if time_link else cells[1].get_text(" ", strip=True))
        if not event_name or not time_text:
            continue

        flags = ",".join(
            flag
            for flag in (
                normalize_text(item.get_text(" ", strip=True))
                for item in cells[2].find_all(["span", "a"])
            )
            if flag
        )
        improvement_text = normalize_text(cells[3].get_text(" ", strip=True))
        if improvement_text in {"-", "–"}:
            improvement_text = None
        place_text = normalize_text(cells[4].get_text(" ", strip=True))

        results.append(
            SwimResult(
                swimmer_id=swimmer_id,
                meet_id=meet_id,
                meet_name=meet_name,
                meet_date=meet_date,
                season_id=None,
                swimmer_age=None,
                event_age=None,
                event_id=f"legacy|{event_name}",
                event_name=event_name,
                event_course=None,
                event_distance=None,
                event_stroke=None,
                num_legs=None,
                round_name=round_name,
                time_text=time_text,
                time_seconds=parse_time_to_seconds(time_text),
                place_text=place_text,
                improvement_text=improvement_text,
                flags=flags or None,
                result_url=urljoin(BASE_URL, time_link["href"]) if time_link and time_link.get("href") else None,
                source_url=source_url,
            )
        )
    return results


def parse_api_results(
    payload: Iterable[dict[str, object]],
    *,
    swimmer_id: int,
    source_url: str,
) -> list[SwimResult]:
    results: list[SwimResult] = []
    for row in payload:
        meet_id = int(row["meet_id"])
        meet_name = normalize_text(str(row.get("name") or row.get("meet_name") or "")) or f"meet-{meet_id}"
        meet_date = normalize_meet_date(str(row.get("dateofswim") or ""))
        time_text = normalize_text(str(row.get("eventtime") or ""))
        if not time_text:
            continue
        round_name = normalize_text(str(row.get("eventround") or ""))
        place_text = normalize_text(str(row.get("place") or ""))
        flags_payload = row.get("flags") or []
        flag_labels = [
            normalize_text(str(item.get("label") or ""))
            for item in flags_payload
            if isinstance(item, dict)
        ]
        results.append(
            SwimResult(
                swimmer_id=swimmer_id,
                meet_id=meet_id,
                meet_name=meet_name,
                meet_date=meet_date,
                season_id=int(row["season_id"]) if row.get("season_id") is not None else None,
                swimmer_age=int(row["swimmerage"]) if row.get("swimmerage") not in (None, "") else None,
                event_age=normalize_text(str(row.get("eventage") or "")),
                event_id=build_event_id(row),
                event_name=display_event_name(row),
                event_course=normalize_text(str(row.get("eventcourse") or "")),
                event_distance=int(row["eventdistance"]) if row.get("eventdistance") is not None else None,
                event_stroke=normalize_text(str(row.get("eventstroke") or "")),
                num_legs=int(row["numlegs"]) if row.get("numlegs") is not None else None,
                round_name=round_name,
                time_text=time_text,
                time_seconds=parse_time_to_seconds(time_text),
                place_text=place_text,
                improvement_text=None,
                flags=",".join(flag for flag in flag_labels if flag) or None,
                result_url=urljoin(BASE_URL, str(row.get("url") or "")) if row.get("url") else None,
                source_url=source_url,
            )
        )
    return results


def results_to_meets(results: Iterable[SwimResult], *, swimmer_id: int) -> list[MeetReference]:
    deduped: dict[int, MeetReference] = {}
    for result in results:
        deduped[result.meet_id] = MeetReference(
            swimmer_id=swimmer_id,
            meet_id=result.meet_id,
            meet_name=result.meet_name,
            meet_date=result.meet_date,
            meet_url=f"{BASE_URL}/results/{result.meet_id}",
            source_url=result.source_url,
        )
    return list(deduped.values())


def fetch_team_roster(
    *,
    team_id: int,
    season_id: int,
    genders: Iterable[str],
    delay_seconds: float,
    verbose: bool,
) -> list[Swimmer]:
    swimmers: list[Swimmer] = []
    seen_ids: set[int] = set()
    for gender in genders:
        page = 1
        url = roster_page_url(team_id=team_id, gender=gender, season_id=season_id, page=page)
        debug(f"[roster] fetching gender={gender} page={page}", enabled=verbose)
        page_swimmers = parse_roster_page(fetch_html(url), gender=gender, page=page, roster_url=url)
        new_page_swimmers = [swimmer for swimmer in page_swimmers if swimmer.swimmer_id not in seen_ids]
        swimmers.extend(new_page_swimmers)
        seen_ids.update(swimmer.swimmer_id for swimmer in new_page_swimmers)
        debug(
            f"[roster] gender={gender} page={page} added={len(new_page_swimmers)} total={len(swimmers)}",
            enabled=verbose,
        )
        if delay_seconds:
            time.sleep(delay_seconds)
    return swimmers


def init_db(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS swimmers (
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

        CREATE TABLE IF NOT EXISTS swimmer_meets (
            swimmer_id INTEGER NOT NULL,
            meet_id INTEGER NOT NULL,
            meet_name TEXT NOT NULL,
            meet_date TEXT,
            meet_url TEXT NOT NULL,
            source_url TEXT NOT NULL,
            PRIMARY KEY (swimmer_id, meet_id)
        );

        CREATE TABLE IF NOT EXISTS results (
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
        """
    )
    existing_columns = {row[1] for row in connection.execute("PRAGMA table_info(results)")}
    if "swimmer_age" not in existing_columns:
        connection.execute("ALTER TABLE results ADD COLUMN swimmer_age INTEGER")
    if "event_age" not in existing_columns:
        connection.execute("ALTER TABLE results ADD COLUMN event_age TEXT")
    swimmer_columns = {row[1] for row in connection.execute("PRAGMA table_info(swimmers)")}
    if "swimmer_age" not in swimmer_columns:
        connection.execute("ALTER TABLE swimmers ADD COLUMN swimmer_age INTEGER")
    connection.commit()


def upsert_swimmers(connection: sqlite3.Connection, swimmers: Iterable[Swimmer], *, synced_at: str) -> None:
    connection.executemany(
        """
        INSERT INTO swimmers (
            swimmer_id, name, gender, hometown, swimmer_age, roster_page, roster_url, swimmer_url, last_seen_at, last_synced_at, last_error
        ) VALUES (?, ?, ?, ?, NULL, ?, ?, ?, ?, NULL, NULL)
        ON CONFLICT(swimmer_id) DO UPDATE SET
            name = excluded.name,
            gender = excluded.gender,
            hometown = excluded.hometown,
            roster_page = excluded.roster_page,
            roster_url = excluded.roster_url,
            swimmer_url = excluded.swimmer_url,
            last_seen_at = excluded.last_seen_at
        """,
        [
            (
                swimmer.swimmer_id,
                swimmer.name,
                swimmer.gender,
                swimmer.hometown,
                swimmer.roster_page,
                swimmer.roster_url,
                swimmer.swimmer_url,
                synced_at,
            )
            for swimmer in swimmers
        ],
    )
    connection.commit()


def prune_non_roster_swimmers(connection: sqlite3.Connection, swimmer_ids: Iterable[int]) -> int:
    swimmer_ids = list(swimmer_ids)
    if not swimmer_ids:
        return 0
    placeholders = ",".join("?" for _ in swimmer_ids)
    stale_ids = [
        row[0]
        for row in connection.execute(
            f"SELECT swimmer_id FROM swimmers WHERE swimmer_id NOT IN ({placeholders})",
            swimmer_ids,
        ).fetchall()
    ]
    if not stale_ids:
        return 0
    stale_placeholders = ",".join("?" for _ in stale_ids)
    connection.execute(f"DELETE FROM results WHERE swimmer_id IN ({stale_placeholders})", stale_ids)
    connection.execute(f"DELETE FROM swimmer_meets WHERE swimmer_id IN ({stale_placeholders})", stale_ids)
    connection.execute(f"DELETE FROM swimmers WHERE swimmer_id IN ({stale_placeholders})", stale_ids)
    connection.commit()
    return len(stale_ids)


def replace_swimmer_results(
    connection: sqlite3.Connection,
    *,
    swimmer_id: int,
    swimmer_age: int | None,
    meets: Iterable[MeetReference],
    results: Iterable[SwimResult],
    synced_at: str,
    error: str | None = None,
) -> None:
    connection.execute("DELETE FROM swimmer_meets WHERE swimmer_id = ?", (swimmer_id,))
    connection.execute("DELETE FROM results WHERE swimmer_id = ?", (swimmer_id,))
    connection.executemany(
        """
        INSERT INTO swimmer_meets (swimmer_id, meet_id, meet_name, meet_date, meet_url, source_url)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        [
            (
                meet.swimmer_id,
                meet.meet_id,
                meet.meet_name,
                meet.meet_date,
                meet.meet_url,
                meet.source_url,
            )
            for meet in meets
        ],
    )
    connection.executemany(
        """
        INSERT INTO results (
            swimmer_id, meet_id, season_id, swimmer_age, event_age, event_id, event_name, event_course, event_distance,
            event_stroke, num_legs, round_name, time_text, time_seconds, place_text,
            improvement_text, flags, result_url, source_url
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                result.swimmer_id,
                result.meet_id,
                result.season_id,
                result.swimmer_age,
                result.event_age,
                result.event_id,
                result.event_name,
                result.event_course,
                result.event_distance,
                result.event_stroke,
                result.num_legs,
                result.round_name,
                result.time_text,
                result.time_seconds,
                result.place_text,
                result.improvement_text,
                result.flags,
                result.result_url,
                result.source_url,
            )
            for result in results
        ],
    )
    connection.execute(
        "UPDATE swimmers SET swimmer_age = COALESCE(?, swimmer_age), last_synced_at = ?, last_error = ? WHERE swimmer_id = ?",
        (swimmer_age, synced_at, error, swimmer_id),
        )
    connection.commit()


def mark_swimmer_error(connection: sqlite3.Connection, *, swimmer_id: int, synced_at: str, error: str) -> None:
    connection.execute(
        "UPDATE swimmers SET last_synced_at = ?, last_error = ? WHERE swimmer_id = ?",
        (synced_at, error, swimmer_id),
    )
    connection.commit()


def export_csv(connection: sqlite3.Connection, output_path: Path) -> int:
    rows = connection.execute(
        """
        SELECT
            s.swimmer_id,
            s.name,
            s.gender,
            s.swimmer_age,
            s.last_synced_at,
            s.last_error,
            m.meet_id,
            m.meet_name,
            m.meet_date,
            r.season_id,
            r.swimmer_age,
            r.event_age,
            r.event_id,
            r.event_name,
            r.event_course,
            r.event_distance,
            r.event_stroke,
            r.num_legs,
            r.round_name,
            r.time_text,
            r.time_seconds,
            r.place_text,
            r.improvement_text,
            r.flags,
            r.result_url,
            r.source_url
        FROM swimmers s
        LEFT JOIN results r ON s.swimmer_id = r.swimmer_id
        LEFT JOIN swimmer_meets m ON m.swimmer_id = r.swimmer_id AND m.meet_id = r.meet_id
        ORDER BY s.gender, s.name, m.meet_date DESC, m.meet_id DESC, r.time_seconds, r.event_name
        """
    ).fetchall()

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "swimmer_id",
                "name",
                "gender",
                "swimmer_age",
                "last_synced_at",
                "last_error",
                "meet_id",
                "meet_name",
                "meet_date",
                "season_id",
                "swimmer_age",
                "event_age",
                "event_id",
                "event_name",
                "event_course",
                "event_distance",
                "event_stroke",
                "num_legs",
                "round_name",
                "time_text",
                "time_seconds",
                "place_text",
                "improvement_text",
                "flags",
                "result_url",
                "source_url",
            ]
        )
        writer.writerows(rows)
    return len(rows)


def sync_swimmer(
    *,
    swimmer: Swimmer,
    min_season_id: int,
    delay_seconds: float,
    verbose: bool,
) -> tuple[int | None, list[MeetReference], list[SwimResult]]:
    debug(f"[swimmer {swimmer.swimmer_id}] start {swimmer.name}", enabled=verbose)
    times_page_url = f"{swimmer.swimmer_url.rstrip('/')}/times/"
    times_page_html = fetch_html(times_page_url)
    parse_times_page_metadata(times_page_html)
    event_catalog_url = f"{BASE_URL}/api/swimmers/{swimmer.swimmer_id}/profile_fastest_times/"
    all_time_event_rows = fetch_json(event_catalog_url)
    swimmer_age = latest_swimmer_age(all_time_event_rows)
    event_ids = sorted({build_event_id(row) for row in all_time_event_rows if build_event_id(row)})
    debug(
        f"[swimmer {swimmer.swimmer_id}] discovered {len(event_ids)} events age={swimmer_age}",
        enabled=verbose,
    )
    results: list[SwimResult] = []
    for index, event_id in enumerate(event_ids, start=1):
        query = urlencode({"event": event_id})
        source_url = f"{BASE_URL}/api/swimmers/{swimmer.swimmer_id}/times_by_event/?{query}"
        event_results = parse_api_results(fetch_json(source_url), swimmer_id=swimmer.swimmer_id, source_url=source_url)
        kept_results = filter_results_by_min_season(event_results, min_season_id)
        results.extend(kept_results)
        debug(
            f"[swimmer {swimmer.swimmer_id}] event {index}/{len(event_ids)} {event_id} rows={len(kept_results)}/{len(event_results)} kept season>={min_season_id}",
            enabled=verbose,
        )
        if delay_seconds:
            time.sleep(delay_seconds)
    meets = results_to_meets(results, swimmer_id=swimmer.swimmer_id)
    debug(
        f"[swimmer {swimmer.swimmer_id}] done meets={len(meets)} results={len(results)}",
        enabled=verbose,
    )
    return swimmer_age, meets, results


def run_sync(args: argparse.Namespace) -> int:
    if args.max_requests_per_second < 1 or args.max_requests_per_second > DEFAULT_MAX_REQUESTS_PER_SECOND:
        raise ValueError(f"--max-requests-per-second must be between 1 and {DEFAULT_MAX_REQUESTS_PER_SECOND}.")
    if args.cooldown_seconds < 0:
        raise ValueError("--cooldown-seconds must be non-negative.")
    if args.min_season_id < 1:
        raise ValueError("--min-season-id must be at least 1.")

    global REQUEST_SCHEDULER
    REQUEST_SCHEDULER = RequestScheduler(
        max_requests=args.max_requests_per_second,
        per_seconds=1.0,
        request_sleep_seconds=DEFAULT_REQUEST_SLEEP_SECONDS,
        cooldown_seconds=args.cooldown_seconds,
        max_retries=DEFAULT_MAX_RETRIES,
    )

    synced_at = datetime.now(UTC).isoformat(timespec="seconds")
    swimmers = fetch_team_roster(
        team_id=args.team_id,
        season_id=args.season_id,
        genders=args.gender,
        delay_seconds=args.delay,
        verbose=args.verbose,
    )
    if not swimmers:
        raise RuntimeError("Roster sync returned zero swimmers; refusing to clear existing data.")
    if args.limit_swimmers is not None:
        swimmers = swimmers[: args.limit_swimmers]
        debug(f"[run] limiting to first {len(swimmers)} swimmers", enabled=args.verbose)

    db_path = Path(args.db)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
    init_db(connection)
    upsert_swimmers(connection, swimmers, synced_at=synced_at)
    pruned_swimmers = prune_non_roster_swimmers(connection, [swimmer.swimmer_id for swimmer in swimmers])

    meet_total = 0
    result_total = 0
    error_count = 0
    completed_swimmers = 0
    debug(
        f"[run] syncing swimmers={len(swimmers)} pruned={pruned_swimmers} workers={args.workers} max_rps={args.max_requests_per_second} cooldown={args.cooldown_seconds:.1f}s min_season_id={args.min_season_id}",
        enabled=args.verbose,
    )
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = {
            executor.submit(
                sync_swimmer,
                swimmer=swimmer,
                min_season_id=args.min_season_id,
                delay_seconds=args.delay,
                verbose=args.verbose,
            ): swimmer
            for swimmer in swimmers
        }
        for future in as_completed(futures):
            swimmer = futures[future]
            try:
                swimmer_age, meets, results = future.result()
                replace_swimmer_results(
                    connection,
                    swimmer_id=swimmer.swimmer_id,
                    swimmer_age=swimmer_age,
                    meets=meets,
                    results=results,
                    synced_at=synced_at,
                )
                meet_total += len(meets)
                result_total += len(results)
                completed_swimmers += 1
                debug(
                    f"[run] stored swimmer={swimmer.swimmer_id} meets={len(meets)} results={len(results)} completed={completed_swimmers}/{len(swimmers)}",
                    enabled=args.verbose,
                )
            except Exception as exc:  # pragma: no cover - exercised in live sync only.
                error_count += 1
                mark_swimmer_error(connection, swimmer_id=swimmer.swimmer_id, synced_at=synced_at, error=str(exc))
                debug(
                    f"[run] error swimmer={swimmer.swimmer_id} name={swimmer.name} error={exc}",
                    enabled=args.verbose,
                )

    csv_path = Path(args.csv)
    exported_rows = export_csv(connection, csv_path)
    connection.close()

    print(f"Swimmers synced: {len(swimmers)}")
    print(f"Meets synced: {meet_total}")
    print(f"Results synced: {result_total}")
    print(f"Swimmer sync errors: {error_count}")
    print(f"SQLite database: {db_path.resolve()}")
    print(f"CSV export: {csv_path.resolve()} ({exported_rows} rows)")
    return 0 if error_count == 0 else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Sync FMC swimmer times from public Swimcloud pages.")
    parser.add_argument("--team-id", type=int, default=DEFAULT_TEAM_ID)
    parser.add_argument("--season-id", type=int, default=DEFAULT_SEASON_ID)
    parser.add_argument("--gender", action="append", choices=DEFAULT_GENDERS, default=list(DEFAULT_GENDERS))
    parser.add_argument("--limit-swimmers", type=int, default=None)
    parser.add_argument("--delay", type=float, default=0.1, help="Delay in seconds between requests.")
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS)
    parser.add_argument("--max-requests-per-second", type=int, default=DEFAULT_MAX_REQUESTS_PER_SECOND)
    parser.add_argument("--cooldown-seconds", type=float, default=DEFAULT_COOLDOWN_SECONDS)
    parser.add_argument("--min-season-id", type=int, default=DEFAULT_MIN_SEASON_ID)
    parser.add_argument("--quiet", dest="verbose", action="store_false")
    parser.set_defaults(verbose=True)
    parser.add_argument("--db", default="results/fmc_swimcloud.sqlite")
    parser.add_argument("--csv", default="results/fmc_swim_times.csv")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return run_sync(args)


if __name__ == "__main__":
    raise SystemExit(main())
