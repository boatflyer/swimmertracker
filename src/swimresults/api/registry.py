from dataclasses import dataclass


@dataclass(frozen=True)
class QuerySpec:
    name: str
    capability: str
    family_scopes: frozenset[str]
    inputs: frozenset[str]
    required: frozenset[str] = frozenset()
    maximum_rows: int = 50000
    sensitivity: str = "club-private"
    cache_policy: str = "private, no-store"

    @property
    def row_scope(self):
        return ROW_SCOPES[self.name]

    @property
    def response_fields(self):
        return frozenset(RESPONSE_FIELDS[self.name])


RESULTS = frozenset({"results_page"})
SHEETS = frozenset({"spreadsheet_all", "spreadsheet_group"})


def spec(name, capability, family, inputs="", required="", **kwargs):
    return QuerySpec(
        name,
        capability,
        family,
        frozenset(inputs.split()),
        frozenset(required.split()),
        **kwargs,
    )


QUERY_SPECS = {
    item.name: item
    for item in (
        spec("roster.ages", "results.read", frozenset(), "roster_key", "roster_key"),
        spec("dashboard.summary", "dashboard.read", frozenset()),
        spec(
            "swimmer.list",
            "results.read",
            RESULTS,
            "search gender age_group roster_key meet_id",
        ),
        spec(
            "swimmer.detail",
            "results.read",
            RESULTS,
            "swimmer_id event_search roster_key season_key meet_id pb_only age_group include event_name course",
            "swimmer_id",
        ),
        spec("group-times.options", "results.read", SHEETS),
        spec(
            "group-times.results",
            "results.read",
            SHEETS,
            "season season_id course gender age_group edit_entries entry_roster",
        ),
        spec(
            "meet.entry-sheet",
            "results.read",
            frozenset(),
            "planned_meet_id gender age_group",
            "planned_meet_id",
        ),
        spec(
            "relay.recommendations",
            "relays.read",
            frozenset(),
            "course gender age_group relay_type",
            "course gender age_group relay_type",
        ),
        spec(
            "standards.list", "results.read", RESULTS | SHEETS, sensitivity="reference", cache_policy="private, no-cache"
        ),
        spec(
            "import.status",
            "imports.manage",
            frozenset(),
            "import_run_id",
            "import_run_id",
        ),
    )
}


ROW_SCOPES = {
    "roster.ages": "Selected club seasonal roster and live coach gender/group scope; no family access",
    "dashboard.summary": "Current club; refreshed coach permissions",
    "swimmer.list": "Selected club roster intersected with effective gender/age scope",
    "swimmer.detail": "Same membership and scope as list; invisible ID returns 404",
    "group-times.options": "Effective family/coach season, gender and age choices",
    "group-times.results": "Selected club roster and participation; family season is authoritative",
    "meet.entry-sheet": "Club-owned planned meet and roster; no family access",
    "relay.recommendations": "Selected club roster and championship age context",
    "standards.list": "Applied standards for the current club behind results capability",
    "import.status": "Exact import ID in the current club namespace; no private review evidence",
}

RESPONSE_FIELDS = {
    "roster.ages": {"swimmers", "age_day", "age_fresh"},
    "dashboard.summary": {"counts"},
    "swimmer.list": {"swimmers"},
    "swimmer.detail": {"swimmer", "results"},
    "group-times.options": {"seasons", "genders", "age_groups"},
    "group-times.results": {"athletes", "filters"},
    "meet.entry-sheet": {"swimmers"},
    "relay.recommendations": set(),
    "standards.list": {"standards"},
    "import.status": {"import_run_id", "status"},
}

API_PATHS = {
    "roster.ages": "/api/v1/athletes/ages",
    "dashboard.summary": "/api/v1/reports/dashboard",
    "swimmer.list": "/api/v1/athletes",
    "swimmer.detail": "/api/v1/athletes/<int:swimmer_id>",
    "group-times.options": "/api/v1/reports/group-times/options",
    "group-times.results": "/api/v1/reports/group-times",
    "meet.entry-sheet": "/api/v1/meets/<int:planned_meet_id>/entry-sheet",
    "relay.recommendations": "/api/v1/reports/relays",
    "standards.list": "/api/v1/standards",
    "import.status": "/api/v1/meet-results/runs/<int:import_run_id>",
}


READ_ONLY_ENDPOINTS = frozenset({"meet_api_list", "meet_api_get"})


def uses_read_only_namespace(endpoint: str | None, method: str, view_args: dict) -> bool:
    return method in {"GET", "HEAD"} and (
        (endpoint == "query" and view_args.get("query_type") in QUERY_SPECS)
        or endpoint in READ_ONLY_ENDPOINTS
    )
