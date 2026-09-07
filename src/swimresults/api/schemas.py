from dataclasses import dataclass
import re
from werkzeug.datastructures import MultiDict
from swimresults.shared.constants import AGE_GROUPS, NATIONAL_AGE_GROUPS
from swimresults.api.registry import QuerySpec


@dataclass(frozen=True)
class QueryInput:
    values: tuple[tuple[str, str], ...]

    @classmethod
    def parse(cls, arguments, spec: QuerySpec):
        unknown = set(arguments) - spec.inputs
        if unknown:
            raise ValueError("Unsupported query parameter: " + sorted(unknown)[0])
        if any(not arguments.get(name) for name in spec.required):
            raise ValueError(
                "Required query parameters: " + ", ".join(sorted(spec.required))
            )
        values = []
        for key in arguments:
            items = arguments.getlist(key)
            if len(items) > (100 if key in {"age_group", "meet_id", "job_id"} else 1):
                raise ValueError("Too many values for " + key)
            for raw in items:
                value = str(raw).strip()
                if len(value) > 500:
                    raise ValueError("Query value is too long")
                if value and key in {
                    "swimmer_id",
                    "planned_meet_id",
                    "import_run_id",
                    "job_id",
                    "meet_id",
                    "season_id",
                }:
                    if not value.isdigit() or not 0 <= int(value) <= 2147483647:
                        raise ValueError("Choose a valid " + key)
                if value and key == "gender" and value not in {"M", "F"}:
                    raise ValueError("Choose a valid gender")
                if (
                    value
                    and key == "age_group"
                    and value not in {*AGE_GROUPS, *NATIONAL_AGE_GROUPS}
                ):
                    raise ValueError("Choose a valid age group")
                if (
                    value
                    and key == "course"
                    and value not in {"Y", "S", "L", "M", "SCY", "SCM", "LCM"}
                ):
                    raise ValueError("Choose a valid course")
                if (
                    value
                    and key in {"season", "season_key", "roster_key"}
                    and value != "all"
                    and not re.fullmatch(r"\d{1,4}(?::(?:Y|S|L|M|short|long))?", value)
                ):
                    raise ValueError("Choose a valid season")
                if key == "include" and set(value.split(",")) - {
                    "history",
                    "standards",
                }:
                    raise ValueError("Unsupported swimmer detail projection")
                if key == "pb_only" and value.lower() not in {
                    "",
                    "0",
                    "1",
                    "false",
                    "true",
                    "no",
                    "yes",
                    "off",
                    "on",
                }:
                    raise ValueError("Choose a valid PB filter")
                values.append((key, value))
        return cls(tuple(values))

    def arguments(self):
        return MultiDict(self.values)
