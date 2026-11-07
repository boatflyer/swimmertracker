from datetime import date
from copy import deepcopy
from functools import lru_cache
import hashlib
import json
from types import MappingProxyType

from swimresults.shared.historical_standards import HistoricalSwimContext, StandardsEdition
from swimresults.shared.paths import HISTORICAL_STANDARDS_PATH
from swimresults.shared.result_flags import is_disqualified
from swimresults.shared.time_utils import age_matches_group, illinois_age_label, standards_course, standards_event_name, standards_gender


@lru_cache(maxsize=1)
def published_editions():
    archive = json.loads(HISTORICAL_STANDARDS_PATH.read_text())
    editions = []
    for item in archive["editions"]:
        if hashlib.sha256(json.dumps(item["rows"]).encode()).hexdigest() != item["sha256"]:
            raise ValueError(f"Historical standards edition checksum mismatch: {item['source']}")
        edition = StandardsEdition(
            item["source"], item["family"], item["source_season"], item["source_url"],
            date.fromisoformat(item["starts_on"]), date.fromisoformat(item["ends_before"]),
        )
        if edition.starts_on >= edition.ends_before:
            raise ValueError(f"Invalid historical standards period: {edition.source}")
        for existing, _ in editions:
            if existing.source == edition.source:
                raise ValueError(f"Duplicate historical edition: {edition.source}")
            if (existing.family == edition.family == "national"
                    and existing.starts_on < edition.ends_before and edition.starts_on < existing.ends_before):
                raise ValueError(f"Overlapping national editions: {existing.source}, {edition.source}")
        dimensions = {}
        for values in item["rows"]:
            row = MappingProxyType(dict(zip(archive["columns"], values)))
            dimensions.setdefault((row["gender"], row["event"], row["course"]), []).append(row)
        editions.append((edition, MappingProxyType({key: tuple(rows) for key, rows in dimensions.items()})))
    return tuple(editions)


@lru_cache(maxsize=1024)
def historical_lookups(context, gender, event, course):
    from swimresults.results.standards.loader import _national_rows, _illinois_rows

    national_rows, illinois_rows = [], []
    basis = {"national": None, "illinois": []}
    if context.swim_date is not None and context.recorded_age is not None:
        for edition, dimensions in published_editions():
            if not edition.applies_on(context.swim_date):
                continue
            matching = [dict(row) for row in dimensions.get((gender, event, course), ())
                        if age_matches_group(context.recorded_age, row["age_group"])]
            if edition.family == "national":
                national_rows.extend(matching)
                basis["national"] = edition.metadata()
            else:
                if matching:
                    basis["illinois"].append(edition.metadata())
                for row in matching:
                    row["age_group"] = illinois_age_label(context.recorded_age)
                illinois_rows.extend(matching)
    return _national_rows(national_rows), _illinois_rows(illinois_rows), basis


def classify_historical_swim(result, gender):
    from swimresults.results.standards.service import apply_qualification_appearance, classify_standard, classify_illinois_qualifiers

    context = HistoricalSwimContext.from_result(result)
    national, illinois, basis = historical_lookups(
        context, standards_gender(gender), standards_event_name(result), standards_course(result.get("event_course")),
    )
    historical = {key: value for key, value in result.items()
                  if key not in {"competition_age", "group_age", "current_swimmer_age"}}
    historical["swimmer_age"] = context.recorded_age
    if is_disqualified(result.get("flags")) or not result.get("time_seconds") or float(result["time_seconds"]) <= 0:
        historical["time_seconds"] = None
    candidates = sorted((cut for rows in national.values() for cut in rows), key=lambda cut: (cut["seconds"], cut["label"]))
    qualifiers = deepcopy(classify_illinois_qualifiers(historical, gender, lookup=illinois))
    return {
        **apply_qualification_appearance(classify_standard(historical, gender, candidates=candidates), qualifiers),
        **qualifiers,
        "standards_basis": {"kind": "historical", "swim_date": context.swim_date.isoformat() if context.swim_date else None,
                            "recorded_age": context.recorded_age, **deepcopy(basis)},
    }
