from swimresults.api.registry import RESPONSE_FIELDS
from swimresults.api.serialization import public_value


def serialize_query_result(query_type: str, data):
    if not isinstance(data, dict) or not RESPONSE_FIELDS[query_type].issubset(data):
        raise RuntimeError("Query response does not match its registered contract")
    return public_value(data)
