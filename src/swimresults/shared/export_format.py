from __future__ import annotations


from swimresults.shared.name_utils import person_name_sort_key


_FORMULA_PREFIXES = ("=", "+", "-", "@")


def _safe_text(value: object) -> str:
    text = str(value or "")
    if text.lstrip().startswith(_FORMULA_PREFIXES):
        return f"'{text}"
    return text


def _people_by_last_name(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    return sorted(rows, key=lambda row: person_name_sort_key(row.get("name")))
