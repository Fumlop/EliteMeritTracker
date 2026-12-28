"""The inventory table: backpack bags and salvage, one kind per commander.

Reached as database.<name>; the file path is read from database at call time.
"""
import sqlite3

from emt_core.logging import logger


def save_inventory(kind, commander, rows, db=None):
    """Replace one kind of inventory for one commander.

    Args:
        kind: One of BAG_KINDS or SALVAGE_KIND.
        commander: Commander name, '' when unknown.
        rows: [(item, system, count), ...]. A count of 0 or less is dropped.
        db: Database file.

    Returns:
        True if the write went through.
    """
    delete = "DELETE FROM inventory WHERE kind = ? AND commander = ?"
    insert = ("INSERT OR REPLACE INTO inventory "
              "(kind, commander, item, system, count) VALUES (?, ?, ?, ?, ?)")
    try:
        with database.connect(db) as conn:
            conn.execute(delete, (kind, commander))
            kept = [(kind, commander, item, system, int(count))
                    for item, system, count in rows if int(count) > 0]
            conn.executemany(insert, kept)

        return True
    except (sqlite3.Error, OSError, TypeError, ValueError) as err:
        logger.error(f"inventory_not_saved kind={kind} error={type(err).__name__}")
        return False


def load_inventory(kind, commander="", db=None):
    """[(item, system, count), ...] for one kind.

    Returns None - not [] - when the read failed, so a caller can tell a real
    empty bag from a database that would not open. The caller must not clear
    what it has on None: save_inventory() replaces, so an emptied model would
    delete the stored rows at the next save.
    """
    statement = ("SELECT item, system, count FROM inventory "
                 "WHERE kind = ? AND commander = ? ORDER BY item, system")
    try:
        with database.connect(db) as conn:
            return [tuple(row) for row in conn.execute(statement, (kind, commander))]
    except (sqlite3.Error, OSError) as err:
        logger.error(f"inventory_unreadable kind={kind} error={type(err).__name__}")
        return None


# Last, so this module loads whichever of it and database is imported first:
# database imports the db_* modules at its bottom.
from emt_core import database  # noqa: E402
