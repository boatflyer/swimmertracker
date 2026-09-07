from io import BytesIO

from swimresults.platform.upload_throttle import RateLimitedInput, UploadThrottleMiddleware


class FakeClock:
    def __init__(self) -> None:
        self.elapsed = 0.0

    def now(self) -> float:
        return self.elapsed

    def sleep(self, seconds: float) -> None:
        self.elapsed += seconds


def test_rate_limited_input_paces_the_complete_request_body() -> None:
    clock = FakeClock()
    stream = RateLimitedInput(
        BytesIO(b"x" * (2 * 1024 * 1024)),
        bytes_per_second=1024 * 1024,
        clock=clock.now,
        sleep=clock.sleep,
        initial_burst_bytes=0,
    )

    assert len(stream.read()) == 2 * 1024 * 1024
    assert clock.elapsed == 2.0


def test_rate_limited_input_supports_readinto() -> None:
    clock = FakeClock()
    stream = RateLimitedInput(
        BytesIO(b"abcdefgh"),
        bytes_per_second=4,
        clock=clock.now,
        sleep=clock.sleep,
        initial_burst_bytes=0,
    )
    buffer = bytearray(8)

    assert stream.readinto(buffer) == 8
    assert bytes(buffer) == b"abcdefgh"
    assert clock.elapsed == 2.0


def test_upload_throttle_wraps_only_meet_file_upload_requests() -> None:
    seen_streams = []

    def app(environ, _start_response):
        seen_streams.append(environ["wsgi.input"])
        return []

    middleware = UploadThrottleMiddleware(app, bytes_per_second=5 * 1024 * 1024)
    for path, method, content_type in (
        ("/club/fmc/api/v1/meet-results/submissions", "POST", "multipart/form-data; boundary=test"),
        ("/club/fmc/upload/confirm", "POST", "application/x-www-form-urlencoded"),
        ("/club/fmc/upload/", "GET", ""),
    ):
        middleware(
            {
                "PATH_INFO": path,
                "REQUEST_METHOD": method,
                "CONTENT_TYPE": content_type,
                "wsgi.input": BytesIO(b"payload"),
            },
            lambda *_args: None,
        )

    assert isinstance(seen_streams[0], RateLimitedInput)
    assert isinstance(seen_streams[1], BytesIO)
    assert isinstance(seen_streams[2], BytesIO)
