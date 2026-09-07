def response_data(response):
    assert 200 <= response.status_code < 300
    assert response.is_json
    payload = response.get_json()
    assert isinstance(payload, dict) and set(payload) == {"data", "error", "meta"}
    assert payload["error"] is None
    assert payload["meta"]["request_id"] == response.headers["X-Request-ID"]
    assert "no-store" in response.headers["Cache-Control"]
    return payload["data"]
