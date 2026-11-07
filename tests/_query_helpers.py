def response_data(response):
    assert 200 <= response.status_code < 300
    assert response.is_json
    payload = response.get_json()
    assert isinstance(payload, dict) and set(payload) == {"data", "error", "meta"}
    assert payload["error"] is None
    assert payload["meta"]["request_id"] == response.headers["X-Request-ID"]
    reference = isinstance(payload["data"], dict) and set(payload["data"]) == {"standards"}
    assert response.headers["Cache-Control"] == ("private, no-cache" if reference else "private, no-store")
    return payload["data"]
