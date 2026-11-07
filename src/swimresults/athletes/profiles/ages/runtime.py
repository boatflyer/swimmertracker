from contextlib import contextmanager
from datetime import UTC, datetime
import logging
import threading

from swimresults.admin.audit.service import record_audit_event
from swimresults.athletes.profiles.ages.service import refresh_due_ages
from swimresults.shared.ages import age_day, next_age_boundary


@contextmanager
def birthday_processing(db_path, *, app):
    stop = threading.Event()
    logger = logging.getLogger(__name__)

    def refresh():
        try:
            while True:
                instant = datetime.now(UTC)
                refresh_due_ages(db_path, instant=instant)
                if age_day(datetime.now(UTC)) == age_day(instant):
                    return next_age_boundary(instant)
        except Exception as error:
            logger.exception(
                "Birthday refresh failed; retrying the uncommitted age day."
            )
            with app.app_context():
                record_audit_event(
                    "ages.refresh_failed",
                    "Birthday refresh failed; catch-up will retry.",
                    category="runtime",
                    level="error",
                    exception=error,
                )
            raise

    retry = 2
    while True:
        try:
            target = refresh()
            break
        except Exception:
            stop.wait(retry)
            retry = min(retry * 2, 60)

    def run():
        nonlocal target
        delay = (target - datetime.now(UTC)).total_seconds()
        retry = 2
        while not stop.wait(max(0, min(delay, 60))):
            if datetime.now(UTC) < target:
                delay = (target - datetime.now(UTC)).total_seconds()
                continue
            try:
                target = refresh()
                retry = 2
                delay = (target - datetime.now(UTC)).total_seconds()
            except Exception:
                delay = retry
                retry = min(retry * 2, 60)

    thread = threading.Thread(target=run, name="birthday-age-refresh", daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join()
