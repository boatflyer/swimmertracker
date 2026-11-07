from contextlib import closing, contextmanager
import logging
from pathlib import Path
import threading
import subprocess
import sys
import time
import sqlite3

from swimresults.imports.worker import worker_lock
from swimresults.imports.repository import processing_pending, worker_heartbeat

HEARTBEAT_SECONDS = 20
SAFETY_POLL_SECONDS = 60
_wake_events = {}
_registry_lock = threading.Lock()


def wake_processing(db_path):
    with _registry_lock:
        event = _wake_events.get(str(Path(db_path).resolve()))
        if event is not None:
            event.set()


@contextmanager
def import_processing(db_path):
    """Own durable import processing for the lifetime of the backend server."""
    db_path = Path(db_path).resolve()
    stop = threading.Event()
    wake = threading.Event()
    logger = logging.getLogger(__name__)

    def run():
        last_heartbeat = 0
        next_poll = 0
        check_work = True
        while not stop.is_set():
            notified = wake.is_set()
            wake.clear()
            try:
                now = time.monotonic()
                if now - last_heartbeat >= HEARTBEAT_SECONDS:
                    with (
                        closing(sqlite3.connect(db_path, timeout=5)) as connection,
                        connection,
                    ):
                        worker_heartbeat(connection, "primary", time.time())
                    last_heartbeat = now
                worked = False
                if check_work or notified or now >= next_poll:
                    with closing(
                        sqlite3.connect(
                            db_path.as_uri() + "?mode=ro", uri=True, timeout=5
                        )
                    ) as connection:
                        worked = processing_pending(connection, time.time())
                    next_poll = time.monotonic() + SAFETY_POLL_SECONDS
                check_work = worked
                if worked:
                    subprocess.run(
                        [
                            sys.executable,
                            "-c",
                            "import sys; from swimresults.imports.worker import process_next; process_next(sys.argv[1])",
                            str(db_path),
                        ],
                        pass_fds=(lock.fileno(),),
                        check=True,
                    )
                    continue
            except Exception:
                logger.exception("Import processing interrupted; retrying saved work.")
                check_work = True
                wake.wait(2)
                continue
            wake.wait(
                max(
                    0,
                    min(last_heartbeat + HEARTBEAT_SECONDS, next_poll)
                    - time.monotonic(),
                )
            )

    with worker_lock(db_path) as lock:
        with _registry_lock:
            _wake_events[str(db_path)] = wake
        thread = threading.Thread(
            target=run, name="meet-result-processing", daemon=True
        )
        thread.start()
        logger.info("Backend import processing started.")
        try:
            yield
        finally:
            stop.set()
            wake.set()
            thread.join()
            with _registry_lock:
                _wake_events.pop(str(db_path), None)
            logger.info("Backend import processing stopped.")
