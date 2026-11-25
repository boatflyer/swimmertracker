from copy import deepcopy
from dataclasses import replace
from functools import lru_cache
import hashlib
import json
from types import MappingProxyType

from swimresults.athletes.profiles.ages.repository import fetch_season_age_assignments
from swimresults.shared.historical_standards import HistoricalAgeGroup, HistoricalSwimContext, StandardsEdition
from swimresults.shared.paths import HISTORICAL_STANDARDS_PATH
from swimresults.shared.result_flags import is_disqualified
from swimresults.shared.time_utils import age_matches_group, illinois_age_label, standards_course, standards_event_name, standards_gender


def add_historical_swim_contexts(connection, rows, birth_dates, *, swimmer_id=None):
    contexts, keys = [], set()
    for row in rows:
        if row.get("is_manual_pb"):
            continue
        context = HistoricalSwimContext.from_result(row)
        season = context.course_season
        key = (swimmer_id if swimmer_id is not None else row["swimmer_id"], season) if season else None
        if key is not None:
            keys.add(key)
        contexts.append((row, context, key))
    saved = fetch_season_age_assignments(connection, keys)
    groups = {
        (athlete_id, season): HistoricalAgeGroup.resolve(
            season, saved.get((athlete_id, season)), birth_dates.get(athlete_id),
        )
        for athlete_id, season in keys
    }
    for row, context, key in contexts:
        row["_historical_context"] = replace(context, age_group=groups.get(key))


@lru_cache(maxsize=1)
def published_editions():
    archive = json.loads(HISTORICAL_STANDARDS_PATH.read_text())
    editions = []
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
            if existing.applicability.overlaps(edition.applicability):
                existing_keys = {(row["age_group"], row["gender"], row["event"], row["course"], row.get("standard"), row.get("meet_level"))
                                 for rows in existing_dimensions.values() for row in rows}
                if existing.family == edition.family and any(tuple(values[:6]) in existing_keys for values in item["rows"]):
                    raise ValueError(f"Overlapping standards editions: {existing.source}, {edition.source}")
        dimensions = {}
        for values in item["rows"]:
            row = MappingProxyType({**dict(zip(archive["columns"], values)), "family": edition.family, "source": edition.source, "source_season": edition.source_season, "source_url": edition.source_url, "scope": "global", **edition.applicability.as_dict()})
            dimensions.setdefault((row["gender"], row["event"], row["course"]), []).append(row)
        editions.append((edition, MappingProxyType({key: tuple(rows) for key, rows in dimensions.items()})))
    return tuple(editions)


@lru_cache(maxsize=32)
def published_season_rows(season_id):
    from swimresults.results.standards.service import standard_series_key

    return tuple(MappingProxyType({**row, "_series": standard_series_key(row)})
                 for edition, dimensions in published_editions() if edition.applicability.contains(season_id)
                 for rows in dimensions.values() for row in rows)


@lru_cache(maxsize=1024)
def published_context_rows(swim_date, age, gender, event, course):
    from swimresults.results.standards.service import standard_series_key

    rows = []
    basis = {"national": None, "illinois": []}
    if swim_date is not None and age is not None:
        for edition, dimensions in published_editions():
            if not edition.applies_on(swim_date):
                continue
            matching = [dict(row) for row in dimensions.get((gender, event, course), ())
                        if age_matches_group(age, row["age_group"])]
            if edition.family == "national":
                basis["national"] = edition.metadata()
            elif matching:
                basis["illinois"].append(edition.metadata())
            for row in matching:
                if edition.family != "national":
                    row["age_group"] = illinois_age_label(age)
                row["_series"] = standard_series_key(row)
                rows.append(row)
    return tuple(rows), basis


@lru_cache(maxsize=1024)
def historical_lookups(swim_date, age, gender, event, course):
    from swimresults.results.standards.loader import _national_rows, _illinois_rows

    rows, basis = published_context_rows(swim_date, age, gender, event, course)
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
    national, illinois, basis = lookup(
        context.swim_date, context.standards_age, standards_gender(gender),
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
    qualifiers = deepcopy(classify_illinois_qualifiers(historical, gender, lookup=illinois))
    return {
        **apply_qualification_appearance(classify_standard(historical, gender, candidates=candidates), qualifiers),
        **qualifiers,
        "standards_basis": {**context.metadata(), **deepcopy(basis)},
    }
