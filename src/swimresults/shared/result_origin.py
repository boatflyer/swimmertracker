from __future__ import annotations


OFFICIAL = "official"
MANUAL = "manual"


def official_result_sql(column: str = "origin") -> str:
    return f"COALESCE({column}, '{OFFICIAL}') = '{OFFICIAL}'"


def manual_result_sql(column: str = "origin") -> str:
    return f"{column} = '{MANUAL}'"
