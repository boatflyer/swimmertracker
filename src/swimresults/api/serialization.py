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


def public_value(value):
    if isinstance(value, dict):
        return {
            key: public_value(item)
            for key, item in value.items()
            if key not in PRIVATE_FIELDS
        }
    if isinstance(value, (list, tuple)):
        return [public_value(item) for item in value]
    return value
