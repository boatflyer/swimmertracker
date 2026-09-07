from datetime import UTC, date, datetime
from swimresults.platform.transactions import transaction
from .repository import transfer_preview, transfer_membership


def validate_transfer(values):
    try:
        args = {
            key: int(values.get(key, ""))
            for key in (
                "source_club_id",
                "destination_club_id",
                "swimmer_id",
                "roster_id",
            )
        }
        effective = date.fromisoformat(values.get("effective_date", ""))
    except (ValueError, TypeError):
        raise ValueError(
            "Choose valid clubs, swimmer, roster and effective date."
        ) from None
    if effective > date.today():
        raise ValueError(
            "Use today or an earlier effective date. Future transfers are not scheduled automatically."
        )
    if args["source_club_id"] == args["destination_club_id"]:
        raise ValueError("Choose a different destination club.")
    if values.get("history_policy") not in {"none", "existing"}:
        raise ValueError("Choose whether to grant existing result history.")
    return {
        **args,
        "effective_date": effective.isoformat(),
        "history_policy": values["history_policy"],
    }


def transfer_athlete(connection, values, *, actor):
    args = validate_transfer(values)
    with transaction(connection):
        preview = transfer_preview(
            connection,
            **{
                k: args[k]
                for k in (
                    "source_club_id",
                    "destination_club_id",
                    "swimmer_id",
                    "roster_id",
                )
            },
        )
        return transfer_membership(
            connection,
            preview,
            actor=actor,
            timestamp=datetime.now(UTC).isoformat(),
            **{k: v for k, v in args.items() if k != "swimmer_id"},
        )
