from __future__ import annotations

import re
from collections.abc import Iterable


DISQUALIFIED = "DQ"


def normalize_result_flags(flags: str | Iterable[str] | None) -> str | None:
    if flags is None:
        return None
    values = [flags] if isinstance(flags, str) else list(flags)
    normalized: list[str] = []
    for value in values:
        for token in re.split(r"[,;|\s]+", str(value).strip().upper()):
            if token and token not in normalized:
                normalized.append(token)
    return ",".join(normalized) or None


def is_disqualified(flags: str | Iterable[str] | None) -> bool:
    normalized = normalize_result_flags(flags)
    return DISQUALIFIED in (normalized or "").split(",")


def eligible_result_sql(column: str = "flags") -> str:
    return (
        f"({column} IS NULL OR "
        f"(',' || REPLACE(UPPER({column}), ' ', '') || ',') NOT LIKE '%,DQ,%')"
    )
