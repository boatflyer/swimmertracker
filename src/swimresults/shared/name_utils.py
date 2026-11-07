from __future__ import annotations


_NAME_SUFFIXES = {"ii", "iii", "iv", "jr", "jr.", "sr", "sr."}


def person_name_sort_key(value: object) -> tuple[str, str, str]:
    name = " ".join(str(value or "").split())
    if not name:
        return "", "", ""
    if "," in name:
        last_name, given_names = (part.strip() for part in name.split(",", 1))
    else:
        parts = name.split()
        last_index = (
            -2 if len(parts) > 1 and parts[-1].casefold() in _NAME_SUFFIXES else -1
        )
        last_name = parts[last_index]
        given_names = " ".join(parts[:last_index] + parts[last_index + 1 :])
    return last_name.casefold(), given_names.casefold(), name.casefold()
