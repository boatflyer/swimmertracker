from datetime import date

from flask import Flask, g, render_template

from swimresults.shared.constants import AGE_GROUPS
from swimresults.shared.season import current_course_season


def register_relays_routes(app: Flask) -> None:
    @app.get("/relays")
    def relays() -> str:
        scope = g.get("coach_scope") or {}
        genders = [{"value": key, "label": label} for key, label in (("M", "Male"), ("F", "Female"))
                   if not scope.get("allowed_gender") or scope["allowed_gender"] == key]
        ages = [scope["allowed_age_group"]] if scope.get("allowed_age_group") else list(AGE_GROUPS)
        current = current_course_season(date.today())
        return render_template("relays.html", relay_options={"genders": genders, "age_groups": ages},
            roster_label=current.label)
