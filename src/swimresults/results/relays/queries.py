from swimresults.shared.commands import CommandError
from swimresults.results.relays.service import build_relay_payload


def relays_data(connection, arguments, access):
    try:
        return build_relay_payload(
            connection,
            gender=arguments.get("gender", ""),
            age_group=arguments.get("age_group", ""),
            relay_type=arguments.get("relay_type", ""),
            course=arguments.get("course", "Y"),
        )
    except ValueError as error:
        raise CommandError("query_failed", str(error), 400) from error
