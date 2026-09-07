from contextlib import contextmanager
import sqlite3
from uuid import uuid4


@contextmanager
def transaction(connection: sqlite3.Connection):
    savepoint = f"unit_{uuid4().hex}" if connection.in_transaction else None
    connection.execute(f"SAVEPOINT {savepoint}" if savepoint else "BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        if savepoint:
            connection.execute(f"ROLLBACK TO {savepoint}")
            connection.execute(f"RELEASE {savepoint}")
        else:
            connection.rollback()
        raise
    else:
        if savepoint:
            connection.execute(f"RELEASE {savepoint}")
        else:
            connection.commit()
