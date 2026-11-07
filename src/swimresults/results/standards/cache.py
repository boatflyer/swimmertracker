from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from types import MappingProxyType

from swimresults.results.standards import repository
from swimresults.shared.standard_tables import STANDARD_COURSES


def copy_row(row):
    copied = row.copy()
    if "appearance" in copied:
        copied["appearance"] = copied["appearance"].copy()
    return copied


def immutable_row(row):
    copied = copy_row(row)
    if "appearance" in copied:
        copied["appearance"] = MappingProxyType(copied["appearance"])
    return MappingProxyType(copied)


def copy_rows(rows):
    return [copy_row(row) for row in rows]


def copy_national(lookup):
    return {key: copy_rows(rows) for key, rows in lookup.items()}


def copy_illinois(lookup):
    return {key: copy_row(row) for key, row in lookup.items()}


def immutable_national(lookup):
    return MappingProxyType({
        key: tuple(immutable_row(row) for row in rows)
        for key, rows in lookup.items()
    })


@dataclass(frozen=True)
class StandardsSnapshot:
    rows: tuple
    national: Mapping
    dimensions: Mapping
    illinois: Mapping
    catalog: Mapping

    @classmethod
    def build(cls, connection):
        from swimresults.results.standards.loader import _national_rows, _illinois_rows
        from swimresults.results.standards.service import (
            _effective_standard_rows, _individual_event_catalog,
        )

        reference_rows = repository.reference_rows(connection)
        catalog = _national_rows(row for row in reference_rows if row["family"] == "national")
        event_catalog = {
            course: {row["event_key"] for row in _individual_event_catalog(course, catalog)}
            for course in STANDARD_COURSES
        }
        rows = _effective_standard_rows(connection, reference_rows, event_catalog)
        national = catalog if rows == reference_rows else _national_rows(
            row for row in rows if row["family"] == "national"
        )
        dimensions = {}
        for key, values in national.items():
            dimensions.setdefault(key[1:], {})[key] = values
        frozen_national = immutable_national(national)
        frozen_dimensions = MappingProxyType({
            key: MappingProxyType({scope: frozen_national[scope] for scope in values})
            for key, values in dimensions.items()
        })
        illinois = _illinois_rows(row for row in rows if row["family"] == "illinois")
        return cls(
            rows=tuple(immutable_row(row) for row in rows),
            national=frozen_national,
            dimensions=frozen_dimensions,
            illinois=MappingProxyType({key: immutable_row(row) for key, row in illinois.items()}),
            catalog=frozen_national if national is catalog else immutable_national(catalog),
        )


class StandardsCache:
    def __init__(self, maxsize=16):
        self.maxsize = maxsize
        self._entries = OrderedDict()
        self._lock = Lock()

    def resolve(self, connection):
        with repository.standards_read(connection) as committed:
            # Uncommitted epochs can be rolled back and reused for different data.
            if not committed:
                return StandardsSnapshot.build(connection)
            database_uuid, epoch, club_id, path = repository.standards_identity(connection)
            if not path:
                return StandardsSnapshot.build(connection)
            stat = Path(path).stat()
            key = (str(Path(path).resolve()), stat.st_dev, stat.st_ino, database_uuid, club_id, epoch)
            with self._lock:
                cached = self._entries.get(key)
                if cached is not None:
                    self._entries.move_to_end(key)
                    return cached
            snapshot = StandardsSnapshot.build(connection)
        with self._lock:
            self._entries[key] = snapshot
            self._entries.move_to_end(key)
            while len(self._entries) > self.maxsize:
                self._entries.popitem(last=False)
        return snapshot


_cache = StandardsCache()


def request_snapshot():
    from flask import g
    from swimresults.platform.request_db import get_results_db

    connection = get_results_db()
    if connection.in_transaction:
        return _cache.resolve(connection)
    if "standards_snapshot" not in g:
        g.standards_snapshot = _cache.resolve(connection)
    return g.standards_snapshot
