from copy import deepcopy
from dataclasses import replace
from functools import lru_cache
import hashlib
import json
from threading import Lock
from types import MappingProxyType

from swimresults.athletes.profiles.ages.repository import fetch_season_age_assignments
from swimresults.shared.historical_standards import HistoricalAgeGroup, HistoricalSwimContext, StandardsEdition
from swimresults.shared.paths import HISTORICAL_STANDARDS_PATH
from swimresults.shared.result_flags import is_disqualified
from swimresults.shared.season import meet_season_id_for_date
from swimresults.shared.time_utils import age_matches_group, illinois_age_label, standards_course, standards_event_name, standards_gender


def add_historical_swim_contexts(connection, rows, *, swimmer_id, birth_date):
    contexts, seasons = [], set()
    for row in rows:
        if row.get("is_manual_pb"):
            continue
        context = HistoricalSwimContext.from_result(row)
        season = context.course_season
        if season is not None:
            seasons.add(season)
        contexts.append((row, context, season))
    saved = fetch_season_age_assignments(connection, {(swimmer_id, season) for season in seasons})
    groups = {
        season: HistoricalAgeGroup.resolve(season, saved.get((swimmer_id, season)), birth_date)
        for season in seasons
    }
    for row, context, season in contexts:
        row["_historical_context"] = replace(context, age_group=groups.get(season))


_archive_lock = Lock()


def published_editions():
    with _archive_lock:
        return _load_published_editions()


@lru_cache(maxsize=1)
def _load_published_editions():
    from swimresults.results.standards.service import standard_series_key

    archive = json.loads(HISTORICAL_STANDARDS_PATH.read_text())
    editions = []
    shared_text = {}
    for item in archive["editions"]:
        if hashlib.sha256(json.dumps(item["rows"]).encode()).hexdigest() != item["sha256"]:
            raise ValueError(f"Historical standards edition checksum mismatch: {item['source']}")
        edition = StandardsEdition(
            item["source"], item["family"], item["source_season"], item["source_url"],
            item["applies_from_season"], item["applies_through_season"],
        )
        for existing, existing_dimensions in editions:
            if existing.source == edition.source:
                raise ValueError(f"Duplicate historical edition: {edition.source}")
            if existing.family == edition.family and existing.applicability.overlaps(edition.applicability):
                existing_keys = {(row["age_group"], row["gender"], row["event"], row["course"], row.get("standard"), row.get("meet_level"))
                                 for rows in existing_dimensions.values() for row in rows}
                if any(tuple(values[:6]) in existing_keys for values in item["rows"]):
                    raise ValueError(f"Overlapping standards editions: {existing.source}, {edition.source}")
        metadata = {
            "family": edition.family, "source": edition.source, "source_season": edition.source_season,
            "source_url": edition.source_url, "scope": "global", **edition.applicability.as_dict(),
        }
        dimensions = {}
        for values in item["rows"]:
            row = {
                column: shared_text.setdefault(value, value) if isinstance(value, str) else value
                for column, value in zip(archive["columns"], values)
            }
            row.update(metadata)
            row["_series"] = standard_series_key(row)
            dimensions.setdefault((row["gender"], row["event"], row["course"]), []).append(MappingProxyType(row))
        editions.append((edition, MappingProxyType({key: tuple(rows) for key, rows in dimensions.items()})))
    return tuple(editions)


@lru_cache(maxsize=32)
def published_season_rows(season_id):
    return tuple(row for edition, dimensions in published_editions() if edition.applicability.contains(season_id)
                 for rows in dimensions.values() for row in rows)


@lru_cache(maxsize=1024)
def published_context_rows(season_id, age, gender, event, course):
    rows = []
    basis = {"national": None, "illinois": []}
    if season_id is not None and age is not None:
        illinois_age = illinois_age_label(age)
        for edition, dimensions in published_editions():
            if not edition.applicability.contains(season_id):
                continue
            matching = [row for row in dimensions.get((gender, event, course), ())
                        if age_matches_group(age, row["age_group"])]
            if edition.family == "national":
                basis["national"] = edition.metadata()
                rows.extend(matching)
            elif matching:
                basis["illinois"].append(edition.metadata())
                rows.extend(
                    row if row["age_group"] == illinois_age
                    else MappingProxyType({**row, "age_group": illinois_age})
                    for row in matching
                )
    return tuple(rows), basis


@lru_cache(maxsize=1024)
def historical_lookups(season_id, age, gender, event, course):
    from swimresults.results.standards.loader import _national_rows, _illinois_rows

    rows, basis = published_context_rows(season_id, age, gender, event, course)
    return (_national_rows(row for row in rows if row["family"] == "national"),
            _illinois_rows(row for row in rows if row["family"] == "illinois"), basis)


def classify_historical_swim(result, gender, *, context: HistoricalSwimContext):
    from swimresults.results.standards.service import apply_qualification_appearance, classify_standard, classify_illinois_qualifiers

    from flask import has_request_context
    lookup = historical_lookups
    from swimresults.results.standards.cache import active_collection
    if has_request_context() or active_collection() is not None:
        from swimresults.results.standards.cache import request_collection
        lookup = request_collection().historical_lookups
    season_id = meet_season_id_for_date(context.swim_date) if context.swim_date is not None else None
    national, illinois, basis = lookup(
        season_id, context.standards_age, standards_gender(gender),
        standards_event_name(result), standards_course(result.get("event_course")),
    )
    historical = {
        "event_course": result.get("event_course"),
        "event_distance": result.get("event_distance"),
        "event_stroke": result.get("event_stroke"),
        "time_seconds": result.get("time_seconds"),
        "group_age": context.standards_age,
    }
    if is_disqualified(result.get("flags")) or not result.get("time_seconds") or float(result["time_seconds"]) <= 0:
        historical["time_seconds"] = None
    candidates = sorted((cut for rows in national.values() for cut in rows), key=lambda cut: (cut["seconds"], cut["label"]))
    qualifiers = classify_illinois_qualifiers(historical, gender, lookup=illinois)
    return {
        **apply_qualification_appearance(classify_standard(historical, gender, candidates=candidates), qualifiers),
        **qualifiers,
        "standards_basis": {**context.metadata(), **deepcopy(basis)},
    }
