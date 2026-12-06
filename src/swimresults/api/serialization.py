PRIVATE_FIELDS = frozenset(
    {
        "birth_date",
        "_birth_date",
        "dob",
        "password_hash",
        "token_plaintext",
        "token_hash",
        "raw_record",
        "source_birth_date",
    }
)


def public_value(value, *, maximum_rows=None):
    from swimresults.shared.commands import CommandError

    remaining = maximum_rows
    containers = (dict, list, tuple)

    def visit(item):
        nonlocal remaining
        if isinstance(item, dict):
            return {
                key: visit(child) if isinstance(child, containers) else child
                for key, child in item.items()
                if key not in PRIVATE_FIELDS
            }
        if isinstance(item, (list, tuple)):
            if remaining is not None:
                remaining -= len(item)
                if remaining < 0:
                    raise CommandError(
                        "query_limit",
                        "This selection is too large. Choose a smaller roster or result filter.",
                        422,
                    )
            return [visit(child) if isinstance(child, containers) else child for child in item]
        return item

    return visit(value)
