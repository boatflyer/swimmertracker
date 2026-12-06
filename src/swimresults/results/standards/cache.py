from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass, field
from contextvars import ContextVar
from contextlib import contextmanager
from functools import wraps
from pathlib import Path
from threading import Lock
from types import MappingProxyType

from swimresults.results.standards import repository
from swimresults.shared.standard_tables import STANDARD_COURSES


def copy_row(row):
    copied = row.copy()
    for key in ("appearance", "_version"):
        if key in copied:
            copied[key] = copied[key].copy()
    return copied


def immutable_row(row):
    copied = copy_row(row)
    for key in ("appearance", "_version"):
        if key in copied:
            copied[key] = MappingProxyType(copied[key])
    return MappingProxyType(copied)


def copy_rows(rows):
    return [copy_row(row) for row in rows]


def copy_national(lookup):
    return {key: copy_rows(rows) for key, rows in lookup.items()}


def immutable_national(lookup):
    return MappingProxyType({
        key: tuple(immutable_row(row) for row in rows)
        for key, rows in lookup.items()
    })


@dataclass(frozen=True)
class StandardsView:
    rows: tuple
    national: Mapping
    dimensions: Mapping
    illinois: Mapping


@dataclass
class StandardsSnapshot:
    all_rows: tuple
    catalog_events: frozenset
    views: OrderedDict = field(default_factory=OrderedDict)
    historical: OrderedDict = field(default_factory=OrderedDict)
    correction_views: OrderedDict = field(default_factory=OrderedDict)
    lock: object = field(default_factory=Lock)
    season_build_lock: object = field(default_factory=Lock)

    @classmethod
    def build(cls, connection):
        from swimresults.results.standards.loader import catalog_event_keys
        from swimresults.results.standards.service import _effective_standard_rows, _individual_event_catalog

        reference_rows = repository.reference_rows(connection)
        shared_text = {}
        for row in reference_rows:
            for column, value in row.items():
                if isinstance(value, str):
                    row[column] = shared_text.setdefault(value, value)
        catalog = catalog_event_keys(reference_rows)
        event_catalog = {course: {row["event_key"] for row in _individual_event_catalog(course, catalog)} for course in STANDARD_COURSES}
        rows = _effective_standard_rows(connection, reference_rows, event_catalog)
        return cls(tuple(immutable_row(row) for row in rows), catalog)

    def _cached_season(self, season_id):
        with self.lock:
            view = self.views.get(season_id)
            if view is not None:
                self.views.move_to_end(season_id)
            return view

    def for_season(self, season_id):
        from swimresults.results.standards.history import published_season_rows
        from swimresults.results.standards.loader import _national_rows, _illinois_rows
        from swimresults.results.standards.service import rows_for_season

        if (view := self._cached_season(season_id)) is not None:
            return view
        with self.season_build_lock:
            if (view := self._cached_season(season_id)) is not None:
                return view
            rows = rows_for_season(self.all_rows, season_id)
            available_series = {row["_series"] for row in self.all_rows if not row.get("custom")}
            selected_series = {row["_series"] for row in rows if not row.get("custom")}
            replaced_series = {series for row in rows for series in row.get("_replaces", ())}
            missing_series = available_series - selected_series - replaced_series
            if missing_series:
                rows.extend(row for row in published_season_rows(season_id) if row["_series"] in missing_series)
            national = immutable_national(_national_rows(row for row in rows if row["family"] == "national"))
            dimensions = {}
            for key, values in national.items():
                dimensions.setdefault(key[1:], {})[key] = values
            illinois = _illinois_rows(row for row in rows if row["family"] == "illinois")
            result = StandardsView(
                tuple(rows), national,
                MappingProxyType({key: MappingProxyType(value) for key, value in dimensions.items()}),
                MappingProxyType({key: immutable_row(row) for key, row in illinois.items()}),
            )
            with self.lock:
                self.views[season_id] = result
                while len(self.views) > 8:
                    self.views.popitem(last=False)
            return result

    def corrections_for_season(self, season_id):
        from swimresults.shared.standard_applicability import StandardApplicability

        with self.lock:
            if season_id in self.correction_views:
                self.correction_views.move_to_end(season_id)
                return self.correction_views[season_id]
        dimensions, replacements = {}, set()
        for row in self.all_rows:
            if row.get("custom") and StandardApplicability.from_value(row).contains(season_id):
                dimensions.setdefault((row["gender"], row["event"], row["course"]), []).append(row)
                replacements.update(row["_replaces"])
        result = (MappingProxyType({key: tuple(value) for key, value in dimensions.items()}), frozenset(replacements))
        with self.lock:
            self.correction_views[season_id] = result
            while len(self.correction_views) > 32:
                self.correction_views.popitem(last=False)
        return result

    @property
    def rows(self):
        from swimresults.shared.standard_applicability import comparison_season
        return self.for_season(comparison_season()).rows

    @property
    def national(self):
        from swimresults.shared.standard_applicability import comparison_season
        return self.for_season(comparison_season()).national

    def historical_lookups(self, season_id, age, gender, event, course):
        from swimresults.results.standards.history import published_context_rows
        from swimresults.results.standards.loader import _national_rows, _illinois_rows
        from swimresults.shared.time_utils import age_matches_group

        key = (season_id, age, gender, event, course)
        with self.lock:
            if key in self.historical:
                self.historical.move_to_end(key)
                return self.historical[key]
        published, basis = published_context_rows(season_id, age, gender, event, course)
        if season_id is None or age is None:
            return {}, {}, basis
        corrections, replacements = self.corrections_for_season(season_id)
        selected = [row for row in published if row["_series"] not in replacements]
        selected.extend(corrections.get((gender, event, course), ()))
        matching = [row for row in selected if age_matches_group(age, row["age_group"])]
        versions = {row["source"]: dict(row["_version"]) for row in matching if row.get("custom")}
        result = (_national_rows(row for row in matching if row["family"] == "national"),
                  _illinois_rows(row for row in matching if row["family"] == "illinois"),
                  {**basis, "club_versions": list(versions.values())})
        with self.lock:
            self.historical[key] = result
            while len(self.historical) > 1024:
                self.historical.popitem(last=False)
        return result


class StandardsCache:
    def __init__(self, maxsize=16):
        self.maxsize = maxsize
        self._entries = OrderedDict()
        self._lock = Lock()
        self._build_lock = Lock()

    def _cached_snapshot(self, key, epoch):
        with self._lock:
            cached = self._entries.get(key)
            if cached is not None and cached[0] == epoch:
                self._entries.move_to_end(key)
                return cached[1]
        return None

    def resolve(self, connection):
        with repository.standards_read(connection) as committed:
            # Uncommitted epochs can be rolled back and reused for different data.
            if not committed:
                return StandardsSnapshot.build(connection)
            database_uuid, epoch, club_id, path = repository.standards_identity(connection)
            if not path:
                return StandardsSnapshot.build(connection)
            stat = Path(path).stat()
            key = (str(Path(path).resolve()), stat.st_dev, stat.st_ino, database_uuid, club_id)
            if (cached := self._cached_snapshot(key, epoch)) is not None:
                return cached
            with self._build_lock:
                if (cached := self._cached_snapshot(key, epoch)) is not None:
                    return cached
                snapshot = StandardsSnapshot.build(connection)
                with self._lock:
                    latest = self._entries.get(key)
                    # An in-flight reader can still be pinned to an older committed epoch.
                    if latest is None or latest[0] < epoch:
                        self._entries[key] = (epoch, snapshot)
                        self._entries.move_to_end(key)
                        while len(self._entries) > self.maxsize:
                            self._entries.popitem(last=False)
                return snapshot


_cache = StandardsCache()
_active_collection = ContextVar("standards_collection", default=None)


def active_collection():
    value = _active_collection.get()
    if value is None:
        return None
    if value[1] is None:
        collection = _cache.resolve(value[0])
        _active_collection.set((value[0], collection))
        return collection
    return value[1]


def with_standards_connection(function):
    @wraps(function)
    def scoped(connection, *args, **kwargs):
        from flask import has_request_context
        from swimresults.platform.request_db import get_results_db

        active = _active_collection.get()
        if active is not None and active[0] is connection:
            return function(connection, *args, **kwargs)
        collection = request_collection() if has_request_context() and connection is get_results_db() else None
        token = _active_collection.set((connection, collection))
        try:
            return function(connection, *args, **kwargs)
        finally:
            _active_collection.reset(token)
    return scoped


@contextmanager
def standards_collection(collection):
    if collection is None:
        yield
        return
    token = _active_collection.set((None, collection))
    try:
        yield
    finally:
        _active_collection.reset(token)


def request_collection():
    if active_collection() is not None:
        return active_collection()
    from flask import g
    from swimresults.platform.request_db import get_results_db

    connection = get_results_db()
    if connection.in_transaction:
        return _cache.resolve(connection)
    if "standards_collection" not in g:
        g.standards_collection = _cache.resolve(connection)
    return g.standards_collection


def request_snapshot():
    from flask import g, has_request_context
    from swimresults.shared.standard_applicability import comparison_season

    season = comparison_season()
    view = request_collection().for_season(season)
    if not has_request_context():
        return view
    if g.get("standards_snapshot") is not view:
        for key in ("national_standard_lookup", "national_standard_row_groups", "standard_candidates"):
            g.pop(key, None)
        g.standards_snapshot = view
    return view
