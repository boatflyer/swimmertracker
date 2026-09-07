from __future__ import annotations

from typing import Any

from swimresults.shared.constants import MEET_STANDARD_RULES


def standard_context_text(result: dict[str, Any]) -> str:
    return " ".join(
        str(result.get(key) or "")
        for key in ("meet_name", "round_name", "event_name", "source_url", "result_url")
    )


def resolve_standard_rule(result: dict[str, Any]) -> dict[str, Any] | None:
    context = standard_context_text(result)
    if not context.strip():
        return None
    for rule in MEET_STANDARD_RULES:
        if any(pattern.search(context) for pattern in rule["patterns"]):
            return rule
    return None
