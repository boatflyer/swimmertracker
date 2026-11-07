from dataclasses import dataclass, asdict
import json


@dataclass(frozen=True)
class ParsedMeet:
    name: str
    venue: str
    start_date: str
    end_date: str
    canonical_course: str | None = None


@dataclass(frozen=True)
class ParsedEvent:
    member_number: str
    team_code: str
    distance: int
    stroke_letter: str
    event_age: str | None = None
    gender: str = ""


@dataclass(frozen=True)
class ParsedResult:
    member_number: str
    team_code: str
    distance: int
    stroke_letter: str
    course: str
    round_letter: str
    time_seconds: float
    swimmer_age: int | None
    event_age: str | None = None
    gender: str = ""
    flags: tuple[str, ...] = ()


@dataclass(frozen=True)
class ParsedAthlete:
    source_file: str
    line_number: int
    gender: str
    source_member_number: str
    last_name: str
    first_name: str
    preferred_name: str
    middle_initial: str
    age: int | None
    usaswimming_id: str | None
    dob: str | None
    team_code: str
    raw_record: str


ARTIFACT_VERSION = 1
PARSER_VERSION = "2"


@dataclass(frozen=True)
class ParsedMeetBundle:
    athletes: list[ParsedAthlete]
    meet: ParsedMeet | None
    results: list[ParsedResult]

    def unpack(self):
        return self.athletes, self.meet, self.results

    def dumps(self):
        return json.dumps(
            {"version": ARTIFACT_VERSION, **asdict(self)}, separators=(",", ":")
        )

    @classmethod
    def loads(cls, value):
        data = json.loads(value)
        if data.pop("version") != ARTIFACT_VERSION:
            raise ValueError("Unsupported result file version. Upload the file again.")
        return cls(
            [ParsedAthlete(**item) for item in data["athletes"]],
            ParsedMeet(**data["meet"]) if data["meet"] else None,
            [
                ParsedResult(
                    **{
                        **item,
                        "flags": tuple(item.get("flags") or ()),
                    }
                )
                for item in data["results"]
            ],
        )
