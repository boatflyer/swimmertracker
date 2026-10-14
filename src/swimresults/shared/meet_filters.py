from __future__ import annotations

from typing import Any

from swimresults.shared.constants import MEET_STANDARD_RULES


def standard_context_text(result: dict[str, Any]) -> str:
    name = result.get("source_meet_name", result.get("meet_name"))
    return " ".join(str(value or "") for value in (
        name, result.get("round_name"), result.get("event_name"), result.get("source_url"), result.get("result_url")
    ))


def resolve_standard_rule(result: dict[str, Any]) -> dict[str, Any] | None:
    context = standard_context_text(result)
    if not context.strip():
        return None
    for rule in MEET_STANDARD_RULES:
        if any(pattern.search(context) for pattern in rule["patterns"]):
            return rule
    return None
