"""The merit credit log and the cycle archive: what the site report splits a cycle by.

Reached as database.<name>; the file path is read from database at call time.
"""
import sqlite3
from datetime import datetime, timezone

from emt_core.logging import logger


def utc_stamp(stamp, strict=False):
    """A journal or site timestamp as 'YYYY-MM-DDTHH:MM:SSZ', which sorts as text.

    Takes '...Z' and '...+00:00'. None or unreadable -> now, or None when `strict`.
    """
    try:
        moment = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except ValueError:
        if strict:
            return None
        moment = datetime.now(timezone.utc)

    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)

    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def archive_cycle(cycle_id, commander, entries, earned_before=None, db=None):
    """Keep merits the report site will not take: earned before its open cycle began.

    Args:
        cycle_id: The site cycle they belonged to, or None if unknown.
        commander: Commander name, '' when unknown.
        entries: [(name, address or None, merits), ...].
        earned_before: The starts_at they were earned before, or None.
        db: Database file.

    Returns:
        True if the rows were written.
    """
    stamp = utc_stamp(None)
    before = utc_stamp(earned_before) if earned_before else None
    rows = [(cycle_id, commander, name, address, int(merits), before, stamp)
            for name, address, merits in entries]
    statement = ("INSERT INTO merit_archive "
                 "(cycle_id, commander, name, address, merits, earned_before, archived) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?)")
    try:
        with database.connect(db) as conn:
            conn.executemany(statement, rows)

        return True
    except (sqlite3.Error, OSError, TypeError, ValueError) as err:
        logger.error(f"cycle_not_archived cycle={cycle_id} error={type(err).__name__}")
        return False


def record_credit(stamp, commander, system, merits, db=None):
    """Log merits put on (or, negative, taken off) a system, with the journal stamp.

    What the site report splits a cycle by: emt_core/site.py sends only what was
    earned since the open cycle began. A lost row costs the split, never the award.

    Returns:
        True if the row was written.
    """
    statement = ("INSERT INTO merit_credits (commander, system, stamp, merits) "
                 "VALUES (?, ?, ?, ?)")
    try:
        with database.connect(db) as conn:
            conn.execute(statement, (commander, system, utc_stamp(stamp), int(merits)))

        return True
    except (sqlite3.Error, OSError, TypeError, ValueError) as err:
        logger.warning(f"credit_not_logged error={type(err).__name__}")
        return False


def record_correction(stamp, commander, system, merits, db=None):
    """Log merits taken back off a system, in the bucket of the credit they undo.

    The ledger unwinds the newest credits first, so the correction gets the stamp of
    the system's newest credit, not its own: a correction just after a cycle began,
    for an award just before, must not cancel merits earned in the new cycle.

    Args:
        merits: How many came off, > 0.

    Returns:
        True if the row was written.
    """
    statement = ("SELECT MAX(stamp) FROM merit_credits "
                 "WHERE commander = ? AND system = ? AND merits > 0")
    try:
        with database.connect(db) as conn:
            newest = conn.execute(statement, (commander, system)).fetchone()[0]
    except (sqlite3.Error, OSError) as err:
        logger.warning(f"correction_stamp_unreadable error={type(err).__name__}")
        newest = None

    return record_credit(newest or stamp, commander, system, -int(merits), db)


def seed_credits(commander, holdings, db=None):
    """Give merits held before the credit log existed one credit each, stamped now.

    Only when the commander has no credit row at all: the first start with schema 2.
    Without it the site report would count every one of them as earned before the
    open cycle and archive it unsent. Decision (user, 2026-12-28): send them - the
    user reset every system not from the current cycle before upgrading.

    Args:
        holdings: [(system, merits), ...], merits > 0.

    Returns:
        How many rows were written.
    """
    stamp = utc_stamp(None)
    count = "SELECT COUNT(*) FROM merit_credits WHERE commander = ?"
    insert = "INSERT INTO merit_credits (commander, system, stamp, merits) VALUES (?, ?, ?, ?)"
    rows = [(commander, system, stamp, int(merits)) for system, merits in holdings]
    try:
        with database.connect(db) as conn:
            if conn.execute(count, (commander,)).fetchone()[0] or not rows:
                return 0

            conn.executemany(insert, rows)
        logger.info(f"credits_seeded commander_rows={len(holdings)}")

        return len(holdings)
    except (sqlite3.Error, OSError, TypeError, ValueError) as err:
        logger.warning(f"credits_not_seeded error={type(err).__name__}")
        return 0


def archive_sent(cycle_id, commander, entries, batch, db=None):
    """Keep what the site saved, under its cycle, once per batch: a repeated 200 for a
    batch already archived writes nothing.

    Args:
        cycle_id: The site cycle the merits went to.
        commander: Commander name, '' when unknown.
        entries: [(name, address or None, merits), ...].
        batch: The batch_id they were sent with.
        db: Database file.

    Returns:
        True if the rows are in the archive, written now or before.
    """
    stamp = utc_stamp(None)
    rows = [(cycle_id, commander, name, address, int(merits), stamp, batch)
            for name, address, merits in entries]
    seen = "SELECT COUNT(*) FROM merit_archive WHERE sent = 1 AND batch = ?"
    insert = ("INSERT INTO merit_archive "
              "(cycle_id, commander, name, address, merits, archived, sent, batch) "
              "VALUES (?, ?, ?, ?, ?, ?, 1, ?)")
    try:
        with database.connect(db) as conn:
            if conn.execute(seen, (batch,)).fetchone()[0]:
                return True

            conn.executemany(insert, rows)

        return True
    except (sqlite3.Error, OSError, TypeError, ValueError) as err:
        logger.error(f"sent_not_archived cycle={cycle_id} error={type(err).__name__}")
        return False


def archived(commander, db=None):
    """The commander's archive rows, for the Overview's Archive tab.

    Returns:
        [(cycle_id or None, name, merits, sent, archived stamp), ...] oldest first,
        or None when the read failed.
    """
    statement = ("SELECT cycle_id, name, merits, sent, archived FROM merit_archive "
                 "WHERE commander = ? ORDER BY archived, id")
    try:
        with database.connect(db) as conn:
            rows = conn.execute(statement, (commander,)).fetchall()

        return [(cycle, name, int(merits), bool(sent), stamp)
                for cycle, name, merits, sent, stamp in rows]
    except (sqlite3.Error, OSError) as err:
        logger.error(f"archive_unreadable error={type(err).__name__}")
        return None


def credits_since(commander, since, db=None):
    """{system: merits} credited at or after `since`. None when the read failed."""
    statement = ("SELECT system, SUM(merits) FROM merit_credits "
                 "WHERE commander = ? AND stamp >= ? GROUP BY system")
    try:
        with database.connect(db) as conn:
            rows = conn.execute(statement, (commander, utc_stamp(since))).fetchall()

        return {system: int(total) for system, total in rows}
    except (sqlite3.Error, OSError) as err:
        logger.error(f"credits_unreadable error={type(err).__name__}")
        return None


def prune_credits(commander, before, db=None):
    """Drop credits older than `before`: a cycle start only moves forward."""
    statement = "DELETE FROM merit_credits WHERE commander = ? AND stamp < ?"
    try:
        with database.connect(db) as conn:
            conn.execute(statement, (commander, utc_stamp(before)))

        return True
    except (sqlite3.Error, OSError) as err:
        logger.warning(f"credits_not_pruned error={type(err).__name__}")
        return False


# Last, so this module loads whichever of it and database is imported first:
# database imports the db_* modules at its bottom.
from emt_core import database  # noqa: E402
