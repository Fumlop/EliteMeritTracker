"""
Tests for the Overview's Archive tab: database.archived() and the grouping behind
emt_ui/archive_tab.py. Nothing here builds a widget.
"""
from emt_core import database
from emt_ui import archive_tab


def _fill():
    """Two cycles for Cmdr One, one for Cmdr Two, one with no cycle."""
    database.archive_sent(42, "Cmdr One", [("Mbutsi", 2871051298217, 2871)], "b-42")
    database.archive_cycle(43, "Cmdr One", [("Purukuna", None, 640)],
                           earned_before="2026-12-17T08:00:00Z")
    database.archive_sent(43, "Cmdr One", [("Eme", None, 6068)], "b-43")
    database.archive_sent(43, "Cmdr Two", [("Eme", None, 99)], "b-other")
    database.archive_cycle(None, "Cmdr One", [("Lone", None, 5)])


def test_archived_holds_only_the_commanders_rows():
    _fill()

    rows = database.archived("Cmdr One")

    found = {(cycle, name, merits, sent) for cycle, name, merits, sent, _ in rows}
    assert found == {(42, "Mbutsi", 2871, True), (43, "Eme", 6068, True),
                     (43, "Purukuna", 640, False), (None, "Lone", 5, False)}
    assert len(rows) == 4


def test_archived_on_an_empty_archive_is_empty():
    assert database.archived("Cmdr One") == []


def test_archived_on_an_unreadable_file_is_none(tmp_path):
    assert database.archived("Cmdr One", db=str(tmp_path)) is None


def test_cycles_go_newest_first_and_an_unknown_cycle_last():
    _fill()

    groups = archive_tab.cycles(database.archived("Cmdr One"))

    assert [group.cycle_id for group in groups] == [43, 42, None]
    assert archive_tab.title(groups[-1]) == "Cycle unknown"


def test_a_cycle_totals_sent_and_kept_apart():
    _fill()

    newest = archive_tab.cycles(database.archived("Cmdr One"))[0]

    assert (newest.sent, newest.kept) == (6068, 640)


def test_a_cycle_shows_the_days_its_rows_were_archived():
    rows = [(43, "Eme", 10, True, "2026-12-22T10:00:00Z"),
            (43, "Mbutsi", 20, True, "2026-12-19T09:00:00Z")]

    assert archive_tab.archived_days(archive_tab.cycles(rows)[0]) == "archived 19 Dec to 22 Dec"


def test_a_cycle_archived_on_one_day_names_that_day():
    rows = [(44, "Eme", 10, True, "2026-12-24T07:30:00Z"),
            (44, "Mbutsi", 20, True, "2026-12-24T19:00:00Z")]

    assert archive_tab.archived_days(archive_tab.cycles(rows)[0]) == "archived 24 Dec"


def test_kept_rows_archived_in_a_later_week_show_that_day_not_a_guessed_week():
    """Older merits go under their old cycle at a press in the next week."""
    rows = [(43, "Purukuna", 640, False, "2026-12-27T10:00:00Z"),
            (44, "Eme", 10, True, "2026-12-27T10:00:00Z")]

    old = archive_tab.cycles(rows)[1]

    assert (old.cycle_id, archive_tab.archived_days(old)) == (43, "archived 27 Dec")


def test_the_unknown_cycle_spans_every_day_it_holds():
    rows = [(None, "Lone", 5, False, "2026-10-01T12:00:00Z"),
            (None, "Eme", 7, False, "2026-12-03T12:00:00Z")]

    assert archive_tab.archived_days(archive_tab.cycles(rows)[0]) == "archived 1 Oct to 3 Dec"


def test_a_picked_cycle_that_is_gone_falls_back_to_the_newest():
    groups = archive_tab.cycles([(43, "Eme", 10, True, "2026-12-22T10:00:00Z"),
                                 (42, "Eme", 10, True, "2026-12-15T10:00:00Z")])

    assert archive_tab.picked(groups, 42).cycle_id == 42
    assert archive_tab.picked(groups, 7).cycle_id == 43
    assert archive_tab.picked([], 7) is None


def test_sent_and_kept_rows_read_differently():
    sent = archive_tab.status(True, "2026-12-22T10:00:00Z")
    kept = archive_tab.status(False, "2026-12-17T09:00:00Z")

    assert sent == ("sent 22 Dec", "positive")
    assert kept == ("kept, earned before the week", "muted")
