def response_data(response):
    payload = response.get_json()
    if isinstance(payload, dict) and "query" in payload and "data" in payload:
        data = payload["data"]
        return data.get("history", data) if isinstance(data, dict) else data
    return payload
