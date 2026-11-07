from __future__ import annotations

import os
import resource
import sys
import threading
import time


class RuntimeMetrics:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._last_wall_time: float | None = None
        self._last_cpu_time: float | None = None

    def activate(self) -> None:
        wall_time = time.monotonic()
        cpu_time = time.process_time()
        with self._lock:
            self._last_wall_time = wall_time
            self._last_cpu_time = cpu_time

    def sample(self) -> dict[str, float | int]:
        wall_time = time.monotonic()
        cpu_time = time.process_time()
        with self._lock:
            previous_wall = self._last_wall_time
            previous_cpu = self._last_cpu_time
            self._last_wall_time = wall_time
            self._last_cpu_time = cpu_time

        elapsed_wall = wall_time - previous_wall if previous_wall is not None else 0.0
        elapsed_cpu = cpu_time - previous_cpu if previous_cpu is not None else 0.0
        cpu_percent = (elapsed_cpu / elapsed_wall) * 100 if elapsed_wall > 0 else 0.0
        memory_bytes = _resident_memory_bytes()
        return {
            "cpu_percent": round(max(0.0, cpu_percent), 2),
            "cpu_time_ms": round(max(0.0, elapsed_cpu) * 1000, 3),
            "sample_interval_ms": round(max(0.0, elapsed_wall) * 1000, 3),
            "memory_bytes": memory_bytes,
            "memory_mb": round(memory_bytes / (1024 * 1024), 2),
        }


def _resident_memory_bytes() -> int:
    try:
        with open("/proc/self/statm", encoding="utf-8") as statm_file:
            resident_pages = int(statm_file.read().split()[1])
        return resident_pages * int(os.sysconf("SC_PAGE_SIZE"))
    except (OSError, ValueError, IndexError):
        usage = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        return usage if sys.platform == "darwin" else usage * 1024
