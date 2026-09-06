from .registry import RESPONSE_FIELDS


_PRIVATE_FIELDS = frozenset({"birth_date", "_birth_date", "dob", "password_hash", "token_plaintext", "token_hash", "raw_record", "source_birth_date"})


def serialize_query_result(query_type: str, data):
    if not isinstance(data, dict) or not RESPONSE_FIELDS[query_type].issubset(data):
        raise RuntimeError("Query response does not match its registered contract")
    def public_value(value):
        if isinstance(value, dict):
            return {key: public_value(item) for key, item in value.items() if key not in _PRIVATE_FIELDS}
        if isinstance(value, (list, tuple)):
            return [public_value(item) for item in value]
        return value
    return public_value(data)
