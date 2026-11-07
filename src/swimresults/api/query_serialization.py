from swimresults.api.registry import QUERY_SPECS, RESPONSE_FIELDS
from swimresults.api.serialization import public_value


def serialize_query_result(query_type: str, data):
    if not isinstance(data, dict) or not RESPONSE_FIELDS[query_type].issubset(data):
        raise RuntimeError("Query response does not match its registered contract")
    return public_value(data, maximum_rows=QUERY_SPECS[query_type].maximum_rows)
