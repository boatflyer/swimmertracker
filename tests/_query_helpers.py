def response_data(response):
    payload = response.get_json()
    if isinstance(payload, dict) and "data" in payload and payload.get("error") is None:
        data = payload["data"]
        return data.get("history", data) if isinstance(data, dict) else data
    return payload
