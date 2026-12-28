"""The systems table: a StarSystem as a row, and the saves and loads of those rows.

Reached as database.<name>; the file path is read from database at call time.
"""
import json
import sqlite3
from datetime import datetime, timezone

from emt_core.logging import logger

SYSTEM_COLUMNS = ("name", "commander", "power", "state", "merits", "progress",
                  "reinforcement", "undermining", "real_undermining", "active",
                  "reported", "updated", "data")


def system_row(system, commander=""):
    """Build the systems row for a StarSystem.

    The one place a StarSystem becomes columns, so a migrated row and a row
    written at runtime cannot disagree. Duck-typed rather than annotated:
    emt_models imports emt_core, so importing StarSystem here would be a cycle.

    `progress` is getSystemProgressNumber() - a percentage, and for an
    acquisition system it comes from the conflict progress rather than from
    PowerplayStateControlProgress.

    Args:
        system: A StarSystem.
        commander: Commander name. '' when unknown.

    Returns:
        tuple in SYSTEM_COLUMNS order.
    """
    return (
        system.StarSystem,
        commander,
        system.ControllingPower,
        system.getSystemStateText(),
        int(system.Merits),
        float(system.getSystemProgressNumber()),
        int(system.PowerplayStateReinforcement),
        int(system.PowerplayStateUndermining),
        int(getattr(system, "RealUndermining", system.PowerplayStateUndermining)),
        int(bool(system.Active)),
        int(bool(system.reported)),
        datetime.now(timezone.utc).isoformat(timespec="seconds"),
        json.dumps(system.to_dict()),
    )


def write_system(conn, row, replace=True):
    """Write one systems row.

    Args:
        conn: Connection from connect().
        row: Tuple from system_row().
        replace: True overwrites an existing (name, commander).
                 False leaves it alone, which is what an import wants.

    Returns:
        True if the row was written.
    """
    verb = "INSERT OR REPLACE" if replace else "INSERT OR IGNORE"
    columns = ", ".join(SYSTEM_COLUMNS)
    marks = ", ".join("?" * len(SYSTEM_COLUMNS))
    statement = f"{verb} INTO systems ({columns}) VALUES ({marks})"
    cursor = conn.execute(statement, row)

    return bool(cursor.rowcount)


def save_systems(rows, commander="", db=None):
    """Write every systems row in one transaction, and drop the rows for this
    commander that are no longer in `rows`.

    The JSON store rewrote the whole file, so a system dropped from the
    in-memory dict left the store too - that is what made the main panel's
    Reset stick. Without the delete a reset system is read back at the next
    start with its old merits.

    An empty `rows` is a no-op rather than a mass delete: a failed load leaves
    the model empty, and the next autosave must not turn that into data loss.

    Args:
        rows: Tuples from system_row(), all for the same commander.
        commander: The commander the rows belong to.
        db: Database file. Defaults to PATH.

    Returns:
        True if the write went through.
    """
    if not rows:
        return True

    try:
        names = [row[0] for row in rows]
        marks = ", ".join("?" * len(names))
        statement = f"DELETE FROM systems WHERE commander = ? AND name NOT IN ({marks})"
        with database.connect(db) as conn:
            conn.execute(statement, [commander] + names)
            for row in rows:
                write_system(conn, row)

        return True
    except (sqlite3.Error, OSError) as err:
        logger.error(f"systems_not_saved error={type(err).__name__}")
        return False


def load_systems(commander="", db=None):
    """The stored records for one commander, newest column values included.

    Returns:
        [dict, ...] - each the to_dict() that went in. [] on any failure.
    """
    statement = "SELECT data FROM systems WHERE commander = ? ORDER BY rowid"
    try:
        with database.connect(db) as conn:
            rows = conn.execute(statement, (commander,)).fetchall()

        return [json.loads(data) for (data,) in rows]
    except (sqlite3.Error, OSError, ValueError) as err:
        logger.error(f"systems_unreadable error={type(err).__name__}")
        return []


def save_progress(rows, ledger_state, db=None):
    """Write the systems an event changed, and the ledger, in one transaction.

    The incremental counterpart of save_systems(): no DELETE, because this
    carries only what just changed. Replacing the whole set belongs to
    plugin_stop and to a reset, which are the only places a system disappears.

    The ledger travels with the rows because it has to. It holds the baseline
    and the awards parked as suspected resends, and both are needed to decide
    the next event - a crash that kept the merits but lost the ledger would
    give the parked awards back twice or not at all.

    Args:
        rows: Tuples from system_row(), only the changed ones.
        ledger_state: MeritLedger.export_state(), or None to leave it alone.
        db: Database file.

    Returns:
        True if the write went through.
    """
    if not rows and ledger_state is None:
        return True

    statement = "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)"
    try:
        with database.connect(db) as conn:
            for row in rows:
                write_system(conn, row)
            if ledger_state is not None:
                conn.execute(statement, ("ledger", json.dumps(ledger_state)))

        return True
    except (sqlite3.Error, OSError, TypeError, ValueError) as err:
        logger.error(f"progress_not_saved error={type(err).__name__}")
        return False


# Last, so this module loads whichever of it and database is imported first:
# database imports the db_* modules at its bottom.
from emt_core import database  # noqa: E402
