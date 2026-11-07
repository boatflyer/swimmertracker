from dataclasses import dataclass
from typing import Any, Mapping


@dataclass(frozen=True)
class MeetContext:
    meet_id: int | None
    planned_meet_id: int | None
    name: str | None
    date: str | None

    @classmethod
    def from_row(cls, row: Mapping[str, Any]) -> "MeetContext":
        return cls(
            row.get("meet_id"), row.get("planned_meet_id"),
            row.get("meet_name"), row.get("meet_date"),
        )

    def as_dict(self) -> dict[str, Any]:
        planned = self.planned_meet_id is not None
        return {
            "meet_key": f"planned:{self.planned_meet_id}" if planned else f"result:{self.meet_id}",
            "meet_id": self.meet_id,
            "planned_meet_id": self.planned_meet_id,
            "meet_name": self.name,
            "meet_date": self.date,
            "is_planned": planned,
        }
