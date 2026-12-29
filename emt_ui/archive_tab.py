"""The Overview's Archive tab: what each site cycle was sent, and what it kept unsent.

Cycles in a scrolling list at the left, the picked cycle's rows at the right.
Rows from database.archived(). Tests in emt_tests/test_archive_tab.py.
"""
import tkinter as tk
from dataclasses import dataclass
from datetime import datetime

from emt_core import database
from emt_ui.scroll_list import scrollable
from emt_ui.widgets import FONT, clickable

LIST_WIDTH = 240                # px, the cycle list with its scrollbar
COLUMNS = (("System", 30), ("Merits", 9), ("", 28))
NOTHING_PICKED = object()       # not None: None is the unknown cycle's id

# The picked cycle, kept out of the widgets: a draw destroys them.
_state = {"picked": NOTHING_PICKED}


@dataclass
class Cycle:
    """One site cycle's archive rows, with what the tab shows for it."""
    cycle_id: object
    first: str                  # '15 Dec', the day its first row was archived
    last: str
    rows: list
    sent: int
    kept: int


def cycles(rows):
    """Group archive rows by cycle, the newest cycle first and an unknown cycle last.

    Args:
        rows: database.archived() rows.

    Returns:
        [Cycle, ...]
    """
    grouped = {}
    for row in rows:
        grouped.setdefault(row[0], []).append(row)

    order = sorted((key for key in grouped if key is not None), reverse=True)
    if None in grouped:
        order.append(None)

    return [_cycle(key, grouped[key]) for key in order]


def title(cycle):
    """'Cycle 43', or 'Cycle unknown' for rows archived without a cycle."""
    if cycle.cycle_id is None:
        return "Cycle unknown"

    return f"Cycle {cycle.cycle_id}"


def archived_days(cycle):
    """'archived 15 Dec', or 'archived 15 Dec to 24 Dec' when the rows span days.

    The days rows were archived, not the cycle's week: older merits are archived
    under their cycle when a later one is open, so no stamp holds that week.
    """
    if cycle.first == cycle.last:
        return f"archived {cycle.first}"

    return f"archived {cycle.first} to {cycle.last}"


def picked(groups, wanted):
    """The cycle with id `wanted`, else the newest; None when there is none."""
    if not groups:
        return None

    return next((group for group in groups if group.cycle_id == wanted), groups[0])


def status(sent, stamp):
    """(text, colour key) of a row's last column: sent rows by day, kept rows by why."""
    if sent:
        return f"sent {_day(stamp)}", "positive"

    return "kept, earned before the week", "muted"


def archive_tab(parent, colors, redraw):
    """The cycle list and the picked cycle's rows.

    Args:
        parent: The tab body frame.
        colors: The window colours.
        redraw: Called after a pick, to draw the window again.
    """
    rows = database.archived(database.commander())
    if rows is None:
        _note(parent, colors, "The archive could not be read - see the log.")
        return

    if not rows:
        _note(parent, colors, "Nothing archived yet: a report to the site archives what it sent.")
        return

    groups = cycles(rows)
    current = picked(groups, _state["picked"])
    _cycle_list(parent, colors, groups, current, redraw)
    _cycle_detail(parent, colors, current)


def _cycle(cycle_id, rows):
    sent = sum(row[2] for row in rows if row[3])
    kept = sum(row[2] for row in rows if not row[3])
    stamps = [row[4] for row in rows]

    return Cycle(cycle_id, _day(min(stamps)), _day(max(stamps)), rows, sent, kept)


def _day(stamp):
    """'22 Dec' from a UTC stamp."""
    moment = datetime.fromisoformat(stamp.replace("Z", "+00:00"))

    return f"{moment.day} {moment:%b}"


def _note(parent, colors, text):
    tk.Label(parent, text=text, font=(FONT, 10, "italic"), anchor="w",
             background=colors['bg'], foreground=colors['muted']
             ).pack(side="top", fill="x", padx=18, pady=20)


def _pick(group, redraw):
    _state["picked"] = group.cycle_id
    redraw()


def _cycle_list(parent, colors, groups, current, redraw):
    """The cycles, newest first, in a list that scrolls once they outgrow it."""
    box = tk.Frame(parent, background=colors['bg'], width=LIST_WIDTH)
    box.pack(side="left", fill="y", pady=(10, 14))
    box.pack_propagate(False)
    inner = scrollable(box, "archive_cycles", colors)

    for group in groups:
        _cycle_item(inner, colors, group, group is current,
                    lambda group=group: _pick(group, redraw))


def _cycle_item(parent, colors, group, active, command):
    face = colors['lit'] if active else colors['panel']
    item = tk.Frame(parent, background=face, padx=12, pady=8)
    item.pack(side="top", fill="x", pady=(0, 1))

    tk.Label(item, text=title(group), font=(FONT, 10, "bold" if active else "normal"),
             anchor="w", background=face, foreground=colors['fg']).pack(fill="x")
    tk.Label(item, text=f"{group.first} - {group.sent + group.kept:,} merits", font=(FONT, 8),
             anchor="w", background=face, foreground=colors['muted']).pack(fill="x")
    clickable(item, command)


def _cycle_detail(parent, colors, group):
    """The picked cycle: the days it was archived, its sent total, one row per entry."""
    right = tk.Frame(parent, background=colors['bg'])
    right.pack(side="left", fill="both", expand=True, pady=(10, 14))
    head = tk.Frame(right, background=colors['bg'])
    head.pack(side="top", fill="x", padx=18)
    tk.Label(head, text=f"{title(group).upper()} - {archived_days(group)}", font=(FONT, 8),
             background=colors['bg'], foreground=colors['muted']).pack(side="left")
    tk.Label(head, text=f"{group.sent:,}", font=(FONT, 16, "bold"),
             background=colors['bg'], foreground=colors['highlight']).pack(side="right")
    tk.Label(head, text="sent", font=(FONT, 8), background=colors['bg'],
             foreground=colors['muted']).pack(side="right", padx=(0, 6))

    # A scroll position per cycle: picking another starts it where it was left.
    inner = scrollable(right, f"archive_rows_{group.cycle_id}", colors)
    _table_head(inner, colors)
    for index, row in enumerate(group.rows):
        _table_row(inner, colors, index, row)


def _table_head(parent, colors):
    head = tk.Frame(parent, background=colors['button_bg'])
    head.pack(side="top", fill="x")
    for text, width in COLUMNS:
        tk.Label(head, text=text, font=(FONT, 8, "bold"), anchor="w", padx=8, pady=5,
                 width=width, background=colors['button_bg'], foreground=colors['fg']
                 ).pack(side="left")


def _table_row(parent, colors, index, row):
    _, name, merits, sent, stamp = row
    background = colors['table_row_even'] if index % 2 == 0 else colors['table_row_odd']
    line = tk.Frame(parent, background=background)
    line.pack(side="top", fill="x")

    text, colour = status(sent, stamp)
    cells = ((name, 'fg'), (f"{merits:,}", 'fg'), (text, colour))
    for (value, key), (_, width) in zip(cells, COLUMNS):
        tk.Label(line, text=value, font=(FONT, 9), anchor="w", padx=8, pady=5, width=width,
                 background=background, foreground=colors[key]).pack(side="left")
