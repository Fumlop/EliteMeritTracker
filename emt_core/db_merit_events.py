"""The merit_events table: every PowerplayMerits decision the ledger made.

Reached as database.<name>; the file path is read from database at call time.
"""
import sqlite3

from emt_core.logging import logger

MERIT_EVENT_COLUMNS = ("stamp", "commander", "power", "total", "gained",
                       "delta", "system", "verdict")


def record_merit_event(stamp, commander, power, total, gained, delta,
                       system, verdict, db=None):
    """Append one PowerplayMerits decision to the log.

    Every award the ledger sees, and what it did with it. The resend threshold
    in emt_core/duplicate.py was tuned on 5 journals / 84 events; this is what
    lets it be re-checked against a real season's worth.

    Args:
        stamp: The journal timestamp, as written.
        commander: Commander name, '' when unknown.
        power: The pledged power the award was for.
        total: TotalMerits as the server reported it.
        gained: MeritsGained as the server reported it.
        delta: What the ledger actually credited.
        system: Where it was credited, or None.
        verdict: 'credited', 'parked', 'restored', 'unwound' or 'ignored'.

    Returns:
        True if the row was written.
    """
    marks = ", ".join("?" * len(MERIT_EVENT_COLUMNS))
    columns = ", ".join(MERIT_EVENT_COLUMNS)
    statement = f"INSERT INTO merit_events ({columns}) VALUES ({marks})"
    try:
        values = (str(stamp or ""), commander, power or "", int(total or 0),
                  int(gained or 0), int(delta or 0), system, verdict)
        with database.connect(db) as conn:
            conn.execute(statement, values)

        return True
    except (sqlite3.Error, OSError, TypeError, ValueError) as err:
        # A lost log line must never cost the award it describes.
        logger.warning(f"merit_event_not_logged error={type(err).__name__}")
        return False


def merit_events(limit=None, commander=None, db=None):
    """The logged events, newest last. [dict, ...], or [] on any failure."""
    where, args = "", []
    if commander is not None:
        where, args = "WHERE commander = ? ", [commander]

    tail = ""
    if limit:
        # Newest `limit`, still handed back oldest first.
        tail = f"ORDER BY id DESC LIMIT {int(limit)}"

    columns = ", ".join(MERIT_EVENT_COLUMNS)
    statement = f"SELECT id, {columns} FROM merit_events {where}{tail or 'ORDER BY id'}"
    try:
        with database.connect(db) as conn:
            rows = conn.execute(statement, args).fetchall()
        events = [dict(zip(("id",) + MERIT_EVENT_COLUMNS, row)) for row in rows]

        return events[::-1] if tail else events
    except (sqlite3.Error, OSError) as err:
        logger.error(f"merit_events_unreadable error={type(err).__name__}")
        return []


# Last, so this module loads whichever of it and database is imported first:
# database imports the db_* modules at its bottom.
from emt_core import database  # noqa: E402
