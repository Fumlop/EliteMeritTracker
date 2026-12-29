"""The Overview's Shiplocker tab: the three Powerplay bags and the salvage hold."""
import tkinter as tk

from emt_ui import count_dialogs
from emt_ui.scroll_list import scrollable
from emt_ui.widgets import FONT, RoundedButton, clickable

COLUMNS = (("System", 34, False), ("Item", 30, False), ("Count", 10, False), ("", 0, True))


def shiplocker_tab(parent, colors, window, redraw):
    """The three Powerplay bags and the salvage hold, one table each.

    Args:
        parent: The tab body frame.
        colors: The window colours.
        window: The Overview Toplevel the dialogs hang off.
        redraw: Called after an edit, to draw the window again.
    """
    from emt_models.backpack import playerBackpack
    from emt_models.salvage import salvageInventory, VALID_POWERPLAY_SALVAGE_TYPES
    from emt_ppdata.undermining import get_um_display_name
    from emt_ppdata.reinforcement import get_reinf_display_name
    from emt_ppdata.acquisition import get_acq_display_name

    inner = scrollable(parent, "shiplocker", colors)

    bags = (
        ("Undermining", playerBackpack.umbag, get_um_display_name),
        ("Reinforcement", playerBackpack.reinfbag, get_reinf_display_name),
        ("Acquisition", playerBackpack.acqbag, get_acq_display_name),
    )
    for title, bag, display_name in bags:
        rows = _bag_rows(bag, display_name)
        _inventory_table(inner, colors, title, rows, bag.get_total(),
                         on_edit=lambda item, system, count, bag=bag:
                             count_dialogs.edit_bag_count(window, redraw, bag,
                                                          item, system, count),
                         on_add=lambda bag=bag: count_dialogs.add_bag_entry(window, redraw, bag))

    salvage_rows = [
        (name, item, cargo.count, VALID_POWERPLAY_SALVAGE_TYPES.get(item, item))
        for name, salvage in sorted(salvageInventory.items())
        for item, cargo in sorted(salvage.inventory.items())
        if cargo.count > 0
    ]
    _inventory_table(inner, colors, "Salvage", salvage_rows,
                     sum(row[2] for row in salvage_rows),
                     on_edit=lambda item, system, count:
                         count_dialogs.edit_salvage_count(window, redraw, item, system, count),
                     on_add=None)


def _bag_rows(bag, display_name):
    """(system, item, count, display name) for every entry of a bag, sorted."""
    return [
        (system, item, count, display_name(item))
        for item, per_system in sorted(bag.items.items())
        for system, count in sorted(per_system.items())
    ]


def _inventory_table(parent, colors, title, rows, total, on_edit, on_add):
    frame = tk.Frame(parent, background=colors['bg'])
    frame.pack(side="top", fill="x", pady=(0, 18))

    _table_head(frame, colors, title, total)

    if not rows:
        tk.Label(frame, text="empty", font=(FONT, 9, "italic"), anchor="w",
                 background=colors['bg'], foreground=colors['muted']
                 ).pack(side="top", fill="x", padx=8, pady=8)

    for index, row in enumerate(rows):
        _table_row(frame, colors, index, row, on_edit)

    if on_add is not None:
        add = RoundedButton(frame, "+ Add entry", on_add, colors, 110)
        add.pack(side="top", anchor="w", pady=(8, 0))


def _table_head(frame, colors, title, total):
    head = tk.Frame(frame, background=colors['bg'])
    head.pack(side="top", fill="x")
    tk.Label(head, text=title.upper(), font=(FONT, 10, "bold"), background=colors['bg'],
             foreground=colors['fg']).pack(side="left")
    tk.Label(head, text=f"{total:,} items", font=(FONT, 8), background=colors['bg'],
             foreground=colors['muted']).pack(side="right")

    columns = tk.Frame(frame, background=colors['button_bg'])
    columns.pack(side="top", fill="x", pady=(6, 0))
    for label, width, expand in COLUMNS:
        tk.Label(columns, text=label, font=(FONT, 8, "bold"), anchor="w", padx=8,
                 pady=5, width=width or None, background=colors['button_bg'],
                 foreground=colors['fg']).pack(side="left", fill="both", expand=expand)


def _table_row(frame, colors, index, entry, on_edit):
    system, item, count, display = entry
    background = (colors['table_row_even'] if index % 2 == 0
                  else colors['table_row_odd'])
    row = tk.Frame(frame, background=background)
    row.pack(side="top", fill="x")

    for text, width in ((system, 34), (display, 30), (f"{count:,}", 10)):
        tk.Label(row, text=text, font=(FONT, 9), anchor="w", padx=8, pady=5,
                 width=width, background=background, foreground=colors['fg']
                 ).pack(side="left")
    tk.Label(row, text="click to edit", font=(FONT, 8), anchor="e", padx=8,
             background=background, foreground=colors['muted']
             ).pack(side="left", fill="both", expand=True)

    clickable(row, lambda: on_edit(item, system, count))
