r"""SQLite store for systems, merit events and inventory.

    %LOCALAPPDATA%\EliteMeritTracker\db\merittracker.db
    $XDG_DATA_HOME/EliteMeritTracker/db/merittracker.db    without LOCALAPPDATA (Linux)

Outside the plugin folder. The updater skips data/ (updater._copy_release), but a manual
reinstall - delete the folder, unzip the release - does not, and merit history
is the one thing that cannot be re-earned.

A connection per piece of work, opened and closed around it. The journal
callback, the update check and the UI all write, so no connection is ever
shared between threads.

Each row keeps indexed columns for querying plus the whole record as JSON in
`data`, so a record comes back exactly as it went in and StarSystem.from_dict()
keeps working unchanged.

This file holds where the store lives, its schema and connect(). The reads and
writes live in emt_core/db_*.py and are re-exported here, so callers keep
using database.<name>.

No tkinter and no emt_models import: emt_models writes through this module, so
importing it here would be a cycle. Tests in emt_tests/test_database.py.
"""
import contextlib
import os
import shutil
import sqlite3

from emt_core.logging import logger


def _root():
    """%LOCALAPPDATA%\\EliteMeritTracker; without it $XDG_DATA_HOME/EliteMeritTracker,
    ~/.local/share when unset. Flatpak sets XDG_DATA_HOME to ~/.var/app/<id>/data.
    The same rule as RhinoSpotter's rs_core/database.py."""
    if os.environ.get("LOCALAPPDATA"):
        return os.path.join(os.environ["LOCALAPPDATA"], "EliteMeritTracker")

    data_home = (os.environ.get("XDG_DATA_HOME")
                 or os.path.join(os.path.expanduser("~"), ".local", "share"))

    return os.path.join(data_home, "EliteMeritTracker")


ROOT = _root()
# ROOT without LOCALAPPDATA up to 4.x: the home folder itself. Read by adopt_legacy().
LEGACY_ROOT = os.path.join(os.path.expanduser("~"), "EliteMeritTracker")
DIR = os.path.join(ROOT, "db")
PATH = os.path.join(DIR, "merittracker.db")

# PRAGMA user_version. Every table is CREATE ... IF NOT EXISTS, so an older
# file is upgraded by running the schema again.
# 2: merit_archive. 3: merit_credits. 4: merit_archive.earned_before. 3 and 4 exist
# because dev builds stamped files before those parts. 5: merit_archive.sent and .batch.
SCHEMA_VERSION = 5
TIMEOUT_S = 5.0
BACKUPS_KEPT = 2

SCHEMA = """
CREATE TABLE IF NOT EXISTS systems (
    name TEXT NOT NULL,
    commander TEXT NOT NULL DEFAULT '',
    power TEXT,
    state TEXT,
    merits INTEGER NOT NULL DEFAULT 0,
    progress REAL,
    reinforcement INTEGER,
    undermining INTEGER,
    real_undermining INTEGER,
    active INTEGER NOT NULL DEFAULT 0,
    reported INTEGER NOT NULL DEFAULT 0,
    updated TEXT,
    data TEXT NOT NULL,
    PRIMARY KEY (name, commander));
CREATE INDEX IF NOT EXISTS systems_power ON systems (power);

CREATE TABLE IF NOT EXISTS merit_events (
    id INTEGER PRIMARY KEY,
    stamp TEXT NOT NULL,
    commander TEXT NOT NULL DEFAULT '',
    power TEXT NOT NULL,
    total INTEGER NOT NULL,
    gained INTEGER NOT NULL,
    delta INTEGER NOT NULL,
    system TEXT,
    verdict TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS merit_events_stamp ON merit_events (stamp);

CREATE TABLE IF NOT EXISTS inventory (
    kind TEXT NOT NULL,
    commander TEXT NOT NULL DEFAULT '',
    item TEXT NOT NULL,
    system TEXT NOT NULL,
    count INTEGER NOT NULL,
    PRIMARY KEY (kind, commander, item, system));

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT);

CREATE TABLE IF NOT EXISTS merit_archive (
    id INTEGER PRIMARY KEY,
    cycle_id INTEGER,
    commander TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL,
    address INTEGER,
    merits INTEGER NOT NULL,
    earned_before TEXT,
    archived TEXT NOT NULL,
    sent INTEGER NOT NULL DEFAULT 0,
    batch TEXT);
CREATE INDEX IF NOT EXISTS merit_archive_cycle ON merit_archive (cycle_id);

CREATE TABLE IF NOT EXISTS merit_credits (
    id INTEGER PRIMARY KEY,
    commander TEXT NOT NULL DEFAULT '',
    system TEXT NOT NULL,
    stamp TEXT NOT NULL,
    merits INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS merit_credits_stamp ON merit_credits (commander, stamp);
"""

# inventory.kind. The three backpack bags keep their attribute names from
# emt_models/backpack.py; salvage is emt_models/salvage.py.
BAG_KINDS = ("umbag", "reinfbag", "acqbag")
SALVAGE_KIND = "salvage"


@contextlib.contextmanager
def connect(path=None):
    """Open a connection for one piece of work.

    Committed when the block ends, rolled back when it raises, closed either
    way. The schema is created or upgraded on the way in.

    Args:
        path: Database file. Defaults to PATH.

    Yields:
        sqlite3.Connection
    """
    path = path or PATH
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    conn = sqlite3.connect(path, timeout=TIMEOUT_S)
    try:
        _prepare(conn, path)
        with conn:
            yield conn
    finally:
        conn.close()


def adopt_legacy(root=None, legacy=None):
    """Copy LEGACY_ROOT to ROOT once, before anything opens the database.

    Only without LOCALAPPDATA and with ROOT absent. Through ROOT.tmp, so a
    failed copy leaves no half ROOT. Not retried: the start then creates an
    empty ROOT. LEGACY_ROOT is left as it is.

    Returns:
        ROOT if copied, otherwise None.
    """
    root, legacy = root or ROOT, legacy or LEGACY_ROOT
    if os.environ.get("LOCALAPPDATA") or os.path.exists(root) or not os.path.isdir(legacy):
        return None

    temp = root + ".tmp"
    try:
        shutil.rmtree(temp, ignore_errors=True)
        shutil.copytree(legacy, temp)
        os.replace(temp, root)
    except (OSError, shutil.Error) as err:
        logger.warning(f"legacy_copy_failed error={type(err).__name__} - not retried; "
                       f"copy ~/EliteMeritTracker to the XDG data folder by hand with EDMC closed")
        shutil.rmtree(temp, ignore_errors=True)
        return None

    logger.info("legacy_copied from=~/EliteMeritTracker to=XDG_DATA_HOME/EliteMeritTracker")

    return root


def _prepare(conn, path):
    """Create or upgrade the schema. Runs outside the caller's transaction,
    because PRAGMA journal_mode cannot be set inside one."""
    statement = "PRAGMA user_version"
    version = conn.execute(statement).fetchone()[0]
    if version > SCHEMA_VERSION:
        logger.warning(f"schema_newer file={version} plugin={SCHEMA_VERSION}")
        return

    if version == SCHEMA_VERSION:
        return

    if version == 0:
        conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    _add_missing_columns(conn)
    stamp = f"PRAGMA user_version = {SCHEMA_VERSION}"
    conn.execute(stamp)


# Columns added to a table after it first shipped: CREATE IF NOT EXISTS leaves an older
# table as it was. merit_archive.earned_before came after dev builds of schema 2.
ADDED_COLUMNS = (("merit_archive", "earned_before", "TEXT"),
                 ("merit_archive", "sent", "INTEGER NOT NULL DEFAULT 0"),
                 ("merit_archive", "batch", "TEXT"))


def _add_missing_columns(conn):
    """ALTER TABLE for every ADDED_COLUMNS entry the file does not have yet."""
    for table, column, kind in ADDED_COLUMNS:
        statement = f"PRAGMA table_info({table})"
        present = {row[1] for row in conn.execute(statement)}
        if column not in present:
            alter = f"ALTER TABLE {table} ADD COLUMN {column} {kind}"
            conn.execute(alter)


# ----------------------------------------------------------- what the models use
#
# Each call opens and closes its own connection. Every read answers [] or None
# when the database cannot be read: a store that is not there has to leave the
# plugin running on an empty model rather than stop it loading.
#
# Re-exported at the bottom, after connect(): the db_* modules import this one
# and resolve PATH and connect() through it at call time, so patching PATH still
# redirects them. Each db_* module imports database last, so either loads first.
from emt_core.db_systems import (  # noqa: E402
    SYSTEM_COLUMNS, system_row, write_system, save_systems, load_systems, save_progress)
from emt_core.db_inventory import save_inventory, load_inventory  # noqa: E402
from emt_core.db_merit_events import (  # noqa: E402
    MERIT_EVENT_COLUMNS, record_merit_event, merit_events)
from emt_core.db_credits import (  # noqa: E402
    utc_stamp, archive_cycle, archive_sent, archived, record_credit, record_correction,
    seed_credits, credits_since, prune_credits)
from emt_core.db_meta import (  # noqa: E402
    save_meta, load_meta, commander, remember_commander, loaded_commander, mark_loaded,
    adopt)
from emt_core.db_backup import backup  # noqa: E402
