"""
Tests for emt_core/database.py - schema, connection handling and backups.
"""
import json
import os
import subprocess
import sys
import sqlite3

import pytest

from emt_core import database
from emt_models.system import StarSystem


@pytest.fixture
def db(tmp_path):
    """Path to a database file that does not exist yet."""
    return str(tmp_path / "db" / "merittracker.db")


@pytest.fixture
def fortified():
    """A Fortified system with reinforcement, undermining and decay."""
    system = StarSystem()
    system.from_dict({
        "StarSystem": "Eme",
        "Merits": 293529,
        "Active": False,
        "PowerplayState": "Fortified",
        "ControllingPower": "Felicia Winters",
        "Powers": ["Felicia Winters", "Jerome Archer"],
        "PowerplayStateControlProgress": 0.640729,
        "PowerplayStateReinforcement": 132832,
        "PowerplayStateUndermining": 24958,
        "reported": False,
    })
    return system


class TestSchema:
    def test_creates_the_file_and_every_table(self, db):
        with database.connect(db) as conn:
            tables = {
                row[0] for row in
                conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
            }
        assert os.path.isfile(db)
        assert {"systems", "merit_events", "inventory", "meta"} <= tables

    def test_stamps_the_schema_version(self, db):
        with database.connect(db) as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
        assert version == database.SCHEMA_VERSION

    def test_turns_on_wal(self, db):
        with database.connect(db) as conn:
            mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert mode.lower() == "wal"

    def test_reopening_keeps_the_data(self, db, fortified):
        with database.connect(db) as conn:
            database.write_system(conn, database.system_row(fortified))
        with database.connect(db) as conn:
            assert conn.execute("SELECT COUNT(*) FROM systems").fetchone()[0] == 1

    def test_a_version_1_file_gets_the_archive_table(self, db):
        os.makedirs(os.path.dirname(db))
        with sqlite3.connect(db) as raw:
            raw.executescript(database.SCHEMA.split("CREATE TABLE IF NOT EXISTS merit_archive")[0])
            raw.execute("INSERT INTO meta (key, value) VALUES ('commander', '\"Cmdr One\"')")
            raw.execute("PRAGMA user_version = 1")
        assert database.archive_cycle(11, "Cmdr One", [("Mbutsi", 2871051298217, 1200)], db)
        with database.connect(db) as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            archived = conn.execute(
                "SELECT cycle_id, commander, name, address, merits FROM merit_archive").fetchall()
        assert version == database.SCHEMA_VERSION
        assert archived == [(11, "Cmdr One", "Mbutsi", 2871051298217, 1200)]
        assert database.load_meta("commander", db=db) == "Cmdr One"

    def test_a_newer_schema_warns_but_still_opens(self, db):
        with database.connect(db):
            pass
        with sqlite3.connect(db) as raw:
            raw.execute(f"PRAGMA user_version = {database.SCHEMA_VERSION + 1}")
        # No raise: an older plugin beside a newer file reads what it can.
        with database.connect(db) as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
        assert version == database.SCHEMA_VERSION + 1


class TestConnect:
    def test_commits_when_the_block_ends(self, db, fortified):
        with database.connect(db) as conn:
            database.write_system(conn, database.system_row(fortified))
        with database.connect(db) as conn:
            assert conn.execute("SELECT name FROM systems").fetchone()[0] == "Eme"

    def test_rolls_back_when_the_block_raises(self, db, fortified):
        with pytest.raises(RuntimeError):
            with database.connect(db) as conn:
                database.write_system(conn, database.system_row(fortified))
                raise RuntimeError("boom")
        with database.connect(db) as conn:
            assert conn.execute("SELECT COUNT(*) FROM systems").fetchone()[0] == 0


class TestSystemRow:
    def test_columns_line_up_with_their_names(self, fortified):
        row = dict(zip(database.SYSTEM_COLUMNS, database.system_row(fortified, "Fumlop")))
        assert row["name"] == "Eme"
        assert row["commander"] == "Fumlop"
        assert row["power"] == "Felicia Winters"
        assert row["state"] == "Fortified"
        assert row["merits"] == 293529
        assert row["reinforcement"] == 132832
        assert row["undermining"] == 24958

    def test_progress_is_a_percentage(self, fortified):
        row = dict(zip(database.SYSTEM_COLUMNS, database.system_row(fortified)))
        assert row["progress"] == pytest.approx(64.0729, abs=0.001)

    def test_data_round_trips_through_from_dict(self, fortified):
        row = dict(zip(database.SYSTEM_COLUMNS, database.system_row(fortified)))
        again = StarSystem()
        again.from_dict(json.loads(row["data"]))
        assert again.StarSystem == fortified.StarSystem
        assert again.Merits == fortified.Merits
        assert again.PowerplayStateReinforcement == fortified.PowerplayStateReinforcement

    def test_real_undermining_is_carried(self, fortified):
        row = dict(zip(database.SYSTEM_COLUMNS, database.system_row(fortified)))
        assert row["real_undermining"] == fortified.RealUndermining


class TestWriteSystem:
    def test_replace_overwrites_the_same_commander(self, db, fortified):
        with database.connect(db) as conn:
            database.write_system(conn, database.system_row(fortified, "Fumlop"))
            fortified.Merits = 400000
            database.write_system(conn, database.system_row(fortified, "Fumlop"))
            rows = conn.execute("SELECT merits FROM systems").fetchall()
        assert rows == [(400000,)]

    def test_no_replace_leaves_the_existing_row(self, db, fortified):
        with database.connect(db) as conn:
            database.write_system(conn, database.system_row(fortified, "Fumlop"))
            fortified.Merits = 400000
            written = database.write_system(
                conn, database.system_row(fortified, "Fumlop"), replace=False
            )
            rows = conn.execute("SELECT merits FROM systems").fetchall()
        assert written is False
        assert rows == [(293529,)]

    def test_two_commanders_keep_their_own_row(self, db, fortified):
        with database.connect(db) as conn:
            database.write_system(conn, database.system_row(fortified, "Fumlop"))
            database.write_system(conn, database.system_row(fortified, "Other"))
            count = conn.execute("SELECT COUNT(*) FROM systems").fetchone()[0]
        assert count == 2


class TestBackup:
    def test_copies_a_database_that_has_rows(self, db, fortified):
        with database.connect(db) as conn:
            database.write_system(conn, database.system_row(fortified))
        copy = database.backup(db)
        assert copy and os.path.isfile(copy)
        with sqlite3.connect(copy) as raw:
            assert raw.execute("SELECT name FROM systems").fetchone()[0] == "Eme"

    def test_refuses_an_empty_database(self, db):
        with database.connect(db):
            pass
        assert database.backup(db) is None

    def test_missing_database_is_not_an_error(self, db):
        assert database.backup(db) is None

    def test_keeps_only_the_newest(self, db, fortified):
        with database.connect(db) as conn:
            database.write_system(conn, database.system_row(fortified))
        for _ in range(3):
            database.backup(db, keep=2)
        folder = os.path.join(os.path.dirname(db), "backups")
        assert len(os.listdir(folder)) == 2

    def test_leaves_no_temp_file_behind(self, db, fortified):
        with database.connect(db) as conn:
            database.write_system(conn, database.system_row(fortified))
        database.backup(db)
        folder = os.path.join(os.path.dirname(db), "backups")
        assert not [name for name in os.listdir(folder) if name.endswith(".tmp")]


class TestDataFolder:
    """Where the database lives: LOCALAPPDATA on Windows, XDG_DATA_HOME elsewhere."""

    def test_windows_uses_localappdata(self, monkeypatch, tmp_path):
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
        assert database._root() == os.path.join(str(tmp_path), "EliteMeritTracker")

    def test_linux_uses_xdg_data_home(self, monkeypatch, tmp_path):
        monkeypatch.delenv("LOCALAPPDATA", raising=False)
        monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
        assert database._root() == os.path.join(str(tmp_path), "EliteMeritTracker")

    def test_linux_without_xdg_uses_local_share(self, monkeypatch):
        monkeypatch.delenv("LOCALAPPDATA", raising=False)
        monkeypatch.delenv("XDG_DATA_HOME", raising=False)
        expected = os.path.join(os.path.expanduser("~"), ".local", "share", "EliteMeritTracker")
        assert database._root() == expected


class TestAdoptLegacy:
    """The one copy from ~/EliteMeritTracker to the XDG folder on Linux."""

    @pytest.fixture
    def linux(self, monkeypatch, tmp_path):
        monkeypatch.delenv("LOCALAPPDATA", raising=False)
        legacy = tmp_path / "home" / "EliteMeritTracker"
        (legacy / "db").mkdir(parents=True)
        (legacy / "db" / "merittracker.db").write_bytes(b"merits")
        return str(tmp_path / "share" / "EliteMeritTracker"), str(legacy)

    def test_copies_once_and_keeps_the_legacy_folder(self, linux):
        root, legacy = linux
        assert database.adopt_legacy(root, legacy) == root
        with open(os.path.join(root, "db", "merittracker.db"), "rb") as copied:
            assert copied.read() == b"merits"
        assert os.path.isfile(os.path.join(legacy, "db", "merittracker.db"))

    def test_leaves_an_existing_root_alone(self, linux):
        root, legacy = linux
        os.makedirs(root)
        assert database.adopt_legacy(root, legacy) is None
        assert os.listdir(root) == []

    def test_does_nothing_on_windows(self, linux, monkeypatch, tmp_path):
        root, legacy = linux
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
        assert database.adopt_legacy(root, legacy) is None
        assert not os.path.exists(root)

    def test_does_nothing_without_a_legacy_folder(self, tmp_path, monkeypatch):
        monkeypatch.delenv("LOCALAPPDATA", raising=False)
        root = str(tmp_path / "share" / "EliteMeritTracker")
        assert database.adopt_legacy(root, str(tmp_path / "missing")) is None
        assert not os.path.exists(root)

    def test_a_failed_copy_leaves_no_half_root(self, linux, monkeypatch):
        root, legacy = linux

        def broken(source, target):
            os.makedirs(target)
            raise OSError("disk full")

        monkeypatch.setattr(database.shutil, "copytree", broken)
        assert database.adopt_legacy(root, legacy) is None
        assert not os.path.exists(root)
        assert not os.path.exists(root + ".tmp")


class TestSchemaThree:
    def test_a_version_2_file_without_credits_gets_them(self, db):
        os.makedirs(os.path.dirname(db))
        version_2 = database.SCHEMA.split("CREATE TABLE IF NOT EXISTS merit_credits")[0]
        with sqlite3.connect(db) as raw:
            raw.executescript(version_2)
            raw.execute("PRAGMA user_version = 2")
        assert database.record_credit("2026-12-28T21:44:31Z", "Cmdr One", "Purukuna", 120, db)
        assert database.credits_since("Cmdr One", "2026-12-24T07:00:00+00:00", db) == {
            "Purukuna": 120}

    def test_an_archive_table_without_earned_before_gets_it(self, db):
        os.makedirs(os.path.dirname(db))
        with sqlite3.connect(db) as raw:
            raw.executescript(database.SCHEMA.split("CREATE TABLE IF NOT EXISTS merit_archive")[0])
            raw.execute("CREATE TABLE merit_archive (id INTEGER PRIMARY KEY, cycle_id INTEGER, "
                        "commander TEXT NOT NULL DEFAULT '', name TEXT NOT NULL, "
                        "address INTEGER, merits INTEGER NOT NULL, archived TEXT NOT NULL)")
            raw.execute("PRAGMA user_version = 2")
        assert database.archive_cycle(1, "Cmdr One", [("Purukuna", None, 50)],
                                      earned_before="2026-12-24T07:00:00+00:00", db=db)
        with database.connect(db) as conn:
            row = conn.execute("SELECT name, merits, earned_before FROM merit_archive").fetchone()
        assert row == ("Purukuna", 50, "2026-12-24T07:00:00Z")


DB_MODULES = ("db_systems", "db_inventory", "db_merit_events", "db_credits", "db_meta",
              "db_backup")


@pytest.mark.parametrize("module", DB_MODULES)
def test_a_db_module_imported_first_still_loads(module):
    """Each db_* module imported on its own, before database, in a fresh interpreter."""
    script = (f"import emt_tests.mocks; import emt_core.{module} as first; "
              f"from emt_core import database; "
              f"print(callable(database.connect), callable(database.save_meta))")
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    run = subprocess.run([sys.executable, "-c", script], cwd=root, capture_output=True,
                         text=True, timeout=60)

    assert run.returncode == 0, run.stderr[-600:]
    assert run.stdout.strip() == "True True"


def test_a_schema_4_archive_gets_sent_and_batch(db):
    """The archive as schema 4 had it: sent merits can be archived after the upgrade."""
    os.makedirs(os.path.dirname(db))
    with sqlite3.connect(db) as raw:
        raw.executescript(database.SCHEMA.split("CREATE TABLE IF NOT EXISTS merit_archive")[0])
        raw.execute("CREATE TABLE merit_archive (id INTEGER PRIMARY KEY, cycle_id INTEGER, "
                    "commander TEXT NOT NULL DEFAULT '', name TEXT NOT NULL, address INTEGER, "
                    "merits INTEGER NOT NULL, archived TEXT NOT NULL, earned_before TEXT)")
        raw.execute("PRAGMA user_version = 4")

    assert database.archive_sent(1, "Cmdr One", [("Purukuna", 2871856932233, 50)], "b-1", db)
    assert database.archive_sent(1, "Cmdr One", [("Purukuna", 2871856932233, 50)], "b-1", db)

    with database.connect(db) as conn:
        rows = conn.execute("SELECT cycle_id, name, merits, sent, batch FROM merit_archive")
        assert rows.fetchall() == [(1, "Purukuna", 50, 1, "b-1")]
