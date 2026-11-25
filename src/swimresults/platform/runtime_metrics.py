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
        self._cpu_sample = {
            "cpu_percent": 0.0,
            "cpu_time_ms": 0.0,
            "sample_interval_ms": 0.0,
        }

    def activate(self) -> None:
        with self._lock:
            if self._last_wall_time is None:
                self._last_wall_time = time.monotonic()
                self._last_cpu_time = time.process_time()

    def sample(self) -> dict[str, float | int]:
        self.activate()
        with self._lock:
            wall_time = time.monotonic()
            elapsed_wall = wall_time - self._last_wall_time
            if elapsed_wall >= 1:
                cpu_time = time.process_time()
                elapsed_cpu = cpu_time - self._last_cpu_time
                self._last_wall_time = wall_time
                self._last_cpu_time = cpu_time
                self._cpu_sample = {
                    "cpu_percent": round(elapsed_cpu / elapsed_wall * 100, 2),
                    "cpu_time_ms": round(elapsed_cpu * 1000, 3),
                    "sample_interval_ms": round(elapsed_wall * 1000, 3),
                }
            cpu_sample = self._cpu_sample
        memory_bytes = _resident_memory_bytes()
        return {
            **cpu_sample,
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
