"""The meta table, and the commander every load and save is keyed by.

Reached as database.<name>; the file path is read from database at call time.
"""
import json
import sqlite3

from emt_core.logging import logger

# Tables whose rows belong to a commander and decide whether `adopt` moved anything.
OWNED_TABLES = ("systems", "inventory")


def save_meta(key, value, db=None):
    """Store one JSON-serialisable value under `key`. True if it was stored."""
    statement = "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)"
    try:
        with database.connect(db) as conn:
            conn.execute(statement, (key, json.dumps(value)))

        return True
    except (sqlite3.Error, OSError, TypeError, ValueError) as err:
        logger.error(f"meta_not_saved key={key} error={type(err).__name__}")
        return False


def load_meta(key, default=None, db=None):
    """The value stored under `key`, or `default`."""
    statement = "SELECT value FROM meta WHERE key = ?"
    try:
        with database.connect(db) as conn:
            row = conn.execute(statement, (key,)).fetchone()

        return json.loads(row[0]) if row else default
    except (sqlite3.Error, OSError, ValueError) as err:
        logger.error(f"meta_unreadable key={key} error={type(err).__name__}")
        return default


def commander(db=None):
    """The commander every load and save is keyed by.

    The live journal name when there is one, otherwise the last one stored -
    plugin_start3 loads before any journal line arrives, so without the stored
    name a restart would read an empty database.
    """
    try:
        from emt_core.state import state
        if state.commander:
            return str(state.commander)
    except ImportError:
        pass

    return load_meta("commander", "", db) or ""


def remember_commander(name, db=None):
    """Store the commander name, so the next start loads the same rows."""
    if name:
        save_meta("commander", str(name), db)


# The commander the models in memory were last read under. None until something
# has been read. tracking.follow_commander compares it with commander() when LoadGame names the
# pilot, and reloads when they differ - without that the models keep one
# commander's data and the next save writes it under another's name.
_loaded = None


def loaded_commander():
    return _loaded


def mark_loaded(name):
    global _loaded
    _loaded = name


def _count_owned(conn, table, name):
    """How many rows of `table` belong to `name`."""
    statement = f"SELECT COUNT(*) FROM {table} WHERE commander = ?"

    return conn.execute(statement, (name,)).fetchone()[0]


def _give_unowned(conn, table, name):
    """Give the '' rows of `table` to `name`. How many moved."""
    statement = f"UPDATE {table} SET commander = ? WHERE commander = ''"

    return conn.execute(statement, (name,)).rowcount


def adopt(name, db=None):
    r"""Give the rows saved before the commander was known to `name`.

    Rows land under '' whenever the pilot is not named yet: everything the
    migration imports from a `power.json` with no Commander, and anything
    saved between plugin_start3 and LoadGame. Left there they would be
    stranded the moment the real name arrived.

    Only adopts when `name` owns nothing yet, so a second commander never
    takes the first one's rows.

    Returns:
        True if any row was moved.
    """
    if not name:
        return False

    statement = "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)"
    try:
        with database.connect(db) as conn:
            held = sum(_count_owned(conn, table, name) for table in OWNED_TABLES)
            if held:
                return False

            moved = sum(_give_unowned(conn, table, name) for table in OWNED_TABLES)
            # Credits and archive follow the systems they belong to; they are not
            # counted in `moved`, which decides whether anything was adopted.
            for table in ("merit_credits", "merit_archive"):
                _give_unowned(conn, table, name)
            if moved:
                conn.execute(statement, ("commander", json.dumps(str(name))))
                logger.info(f"rows_adopted count={moved}")

        return bool(moved)
    except (sqlite3.Error, OSError) as err:
        logger.error(f"rows_not_adopted error={type(err).__name__}")
        return False


# Last, so this module loads whichever of it and database is imported first:
# database imports the db_* modules at its bottom.
from emt_core import database  # noqa: E402
