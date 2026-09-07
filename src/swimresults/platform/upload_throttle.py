from __future__ import annotations

import time
from typing import Any, Callable


_READ_CHUNK_BYTES = 64 * 1024
_INITIAL_BURST_BYTES = 0


class RateLimitedInput:
    def __init__(
        self,
        stream: Any,
        *,
        bytes_per_second: int,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        initial_burst_bytes: int = _INITIAL_BURST_BYTES,
    ) -> None:
        self._stream = stream
        self._bytes_per_second = max(1, int(bytes_per_second))
        self._clock = clock
        self._sleep = sleep
        self._initial_burst_bytes = max(0, int(initial_burst_bytes))
        self._started_at = clock()
        self._bytes_read = 0

    def _pace(self, byte_count: int) -> None:
        self._bytes_read += max(0, byte_count)
        paced_bytes = max(0, self._bytes_read - self._initial_burst_bytes)
        target_elapsed = paced_bytes / self._bytes_per_second
        delay = target_elapsed - (self._clock() - self._started_at)
        if delay > 0:
            self._sleep(delay)

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            chunks: list[bytes] = []
            while chunk := self._stream.read(_READ_CHUNK_BYTES):
                self._pace(len(chunk))
                chunks.append(chunk)
            return b"".join(chunks)

        chunks = []
        remaining = size
        while remaining > 0:
            chunk = self._stream.read(min(remaining, _READ_CHUNK_BYTES))
            if not chunk:
                break
            self._pace(len(chunk))
            chunks.append(chunk)
            remaining -= len(chunk)
        return b"".join(chunks)

    def readinto(self, buffer: Any) -> int:
        view = memoryview(buffer)
        total = 0
        while total < len(view):
            chunk = self._stream.read(min(len(view) - total, _READ_CHUNK_BYTES))
            if not chunk:
                break
            view[total : total + len(chunk)] = chunk
            total += len(chunk)
            self._pace(len(chunk))
        return total

    def readline(self, size: int = -1) -> bytes:
        data = self._stream.readline(size)
        self._pace(len(data))
        return data

    def readlines(self, hint: int = -1) -> list[bytes]:
        lines = self._stream.readlines(hint)
        self._pace(sum(len(line) for line in lines))
        return lines

    def __iter__(self) -> RateLimitedInput:
        return self

    def __next__(self) -> bytes:
        line = self.readline()
        if not line:
            raise StopIteration
        return line

    def __getattr__(self, name: str) -> Any:
        return getattr(self._stream, name)


class UploadThrottleMiddleware:
    def __init__(self, app: Any, *, bytes_per_second: int) -> None:
        self._app = app
        self._bytes_per_second = max(1, int(bytes_per_second))

    def __call__(
        self, environ: dict[str, Any], start_response: Callable[..., Any]
    ) -> Any:
        path = str(environ.get("PATH_INFO") or "")
        content_type = str(environ.get("CONTENT_TYPE") or "")
        if (
            environ.get("REQUEST_METHOD") == "POST"
            and path.endswith("/api/v1/meet-results/submissions")
            and content_type.lower().startswith("multipart/form-data")
        ):
            environ["wsgi.input"] = RateLimitedInput(
                environ["wsgi.input"],
                bytes_per_second=self._bytes_per_second,
            )
        return self._app(environ, start_response)
