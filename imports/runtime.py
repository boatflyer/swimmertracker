from contextlib import closing, contextmanager
import logging
from pathlib import Path
import threading
import subprocess
import sys
import time
import sqlite3

from .worker import worker_lock
from .repository import processing_pending, worker_heartbeat


@contextmanager
def import_processing(db_path):
    """Own durable import processing for the lifetime of the backend server."""
    db_path = Path(db_path).resolve()
    stop = threading.Event()
    logger = logging.getLogger(__name__)

    def run():
        while not stop.is_set():
            try:
                with closing(sqlite3.connect(db_path, timeout=5)) as connection:
                    with connection:
                        worker_heartbeat(connection, 'primary', time.time())
                    worked = processing_pending(connection, time.time())
                if worked:
                    subprocess.run(
                        [sys.executable, '-c',
                         'import sys; from imports.worker import process_next; process_next(sys.argv[1])',
                         str(db_path)],
                        pass_fds=(lock.fileno(),), check=True,
                    )
            except Exception:
                logger.exception('Import processing interrupted; retrying saved work.')
                stop.wait(2)
            else:
                if not worked:
                    stop.wait(1)

    with worker_lock(db_path) as lock:
        thread = threading.Thread(target=run, name='meet-result-processing', daemon=True)
        thread.start()
        logger.info('Backend import processing started.')
        try:
            yield
        finally:
            stop.set()
            thread.join()
            logger.info('Backend import processing stopped.')
