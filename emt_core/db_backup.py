r"""Backups of the database into db\backups\, checked before they are kept.

Reached as database.backup; the file path is read from database at call time.
"""
import contextlib
import os
import sqlite3
from datetime import datetime, timezone

from emt_core.logging import logger

# A backup holding no row in any of these is not worth keeping.
COUNTED_TABLES = ("systems", "merit_events", "inventory")


def backup(path=None, keep=None):
    r"""Copy the database into db\backups\, keeping the newest `keep`.

    Through a temp file, and only when the copy is worth keeping: an emptied or
    corrupt database backed up twice would leave nothing to go back to.

    Args:
        path: Database file. Defaults to PATH.
        keep: How many backups to keep; database.BACKUPS_KEPT when None.

    Returns:
        Path of the copy, or None if nothing was copied.
    """
    path = path or database.PATH
    keep = database.BACKUPS_KEPT if keep is None else keep
    if not os.path.isfile(path):
        return None

    folder = os.path.join(os.path.dirname(path), "backups")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
    target = os.path.join(folder, f"merittracker-{stamp}.db")
    try:
        os.makedirs(folder, exist_ok=True)
        _copy_checked(path, target + ".tmp")
        os.replace(target + ".tmp", target)
    except (sqlite3.Error, OSError) as err:
        logger.warning(f"backup_failed error={type(err).__name__}")
        with contextlib.suppress(OSError):
            os.remove(target + ".tmp")
        return None

    _drop_old_backups(folder, keep)

    return target


def _copy_checked(path, temp):
    """Copy `path` to `temp`. Raises sqlite3.DatabaseError if it fails quick_check
    or holds no rows; the caller removes `temp` then."""
    with contextlib.closing(sqlite3.connect(path, timeout=database.TIMEOUT_S)) as source, \
            contextlib.closing(sqlite3.connect(temp)) as copy:
        statement = "PRAGMA quick_check"
        check = source.execute(statement).fetchone()[0]
        rows = sum(_count_rows(source, table) for table in COUNTED_TABLES)
        if check != "ok" or not rows:
            raise sqlite3.DatabaseError(
                f"not backed up: quick_check {check}, {rows} rows"
            )

        source.backup(copy)


def _count_rows(conn, table):
    """How many rows `table` holds."""
    statement = f"SELECT COUNT(*) FROM {table}"

    return conn.execute(statement).fetchone()[0]


def _drop_old_backups(folder, keep):
    """Remove all but the newest `keep` backups in `folder`."""
    copies = sorted(
        name for name in os.listdir(folder)
        if name.startswith("merittracker-") and name.endswith(".db")
    )
    for name in copies[:-keep]:
        try:
            os.remove(os.path.join(folder, name))
        except OSError as err:
            logger.warning(f"old_backup_not_removed error={type(err).__name__}")


# Last, so this module loads whichever of it and database is imported first:
# database imports the db_* modules at its bottom.
from emt_core import database  # noqa: E402
