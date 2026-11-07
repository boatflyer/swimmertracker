import json
import sqlite3

from swimresults.shared.ages import CurrentAge, SeasonAgeAssignment, age_day
from swimresults.shared.season import CourseSeason


def install_age_functions(connection: sqlite3.Connection) -> None:
    def projection(birth_date, fallback):
        value = CurrentAge.calculate(birth_date, fallback, age_day())
        return json.dumps(
            [
                value.age,
                value.calculated_on.isoformat() if value.calculated_on else None,
                value.next_refresh_on.isoformat() if value.next_refresh_on else None,
                value.source,
            ]
        )

    connection.create_function("current_age_projection", 2, projection)
    connection.create_function(
        "season_age_assignment",
        4,
        lambda season, course, dob, fallback: SeasonAgeAssignment.resolve(
            CourseSeason(int(season), course), dob, fallback
        ).to_json(),
    )
