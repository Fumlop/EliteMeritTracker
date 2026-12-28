"""The Shiplocker tab's modal dialogs: edit a bag or salvage count, add a bag entry."""
import tkinter as tk
from tkinter import ttk

from emt_ui.palette import window_colors
from emt_ui.widgets import FONT, RoundedButton


def edit_bag_count(window, redraw, bag, item, system, count):
    """Set one bag entry's count. 0 removes it."""
    from emt_models.backpack import save_backpack

    new = ask_count(window, f"{system} - {item}", count)
    if new is None:
        return

    if new > 0:
        bag.items.setdefault(item, {})[system] = new
    else:
        bag.items.get(item, {}).pop(system, None)
        if item in bag.items and not bag.items[item]:
            del bag.items[item]

    save_backpack()
    redraw()


def edit_salvage_count(window, redraw, item, system, count):
    """Set one salvage entry's count. 0 removes it."""
    from emt_models.salvage import salvageInventory, save_salvage

    new = ask_count(window, f"{system} - {item}", count)
    if new is None:
        return

    salvage = salvageInventory.get(system)
    if salvage is None:
        return

    if new > 0 and item in salvage.inventory:
        salvage.inventory[item].count = new
    else:
        salvage.inventory.pop(item, None)

    save_salvage()
    redraw()


def ask_count(window, title, current):
    """A modal count box. The new count, or None when it was cancelled.

    One dialog for both tables, where there used to be two near-identical ones.
    """
    colors = window_colors()
    box = _dialog_box(window, "Count", colors)

    tk.Label(box, text=title, font=(FONT, 9), background=colors['bg'],
             foreground=colors['fg']).pack(padx=20, pady=(16, 8))
    entry = tk.Entry(box, width=14, justify="center", font=(FONT, 11),
                     relief="solid", borderwidth=1, background=colors['bg'],
                     foreground=colors['fg'], insertbackground=colors['fg'])
    entry.insert(0, str(current))
    entry.select_range(0, tk.END)
    entry.pack(padx=20)

    answer = {"value": None}

    def save(event=None):
        text = entry.get().strip()
        try:
            answer["value"] = max(0, int(text)) if text else 0
        except ValueError:
            answer["value"] = None
        box.destroy()

    _dialog_buttons(box, colors, "Save", save)
    entry.bind("<Return>", save)
    _show_modal(box, window, entry)

    return answer["value"]


def add_bag_entry(window, redraw, bag):
    """Add one (item, system, count) to a bag."""
    from emt_models.backpack import save_backpack

    types = _bag_types(bag)
    colors = window_colors()
    box = _dialog_box(window, "Add entry", colors)

    _field_label(box, colors, "System", 16)
    system_entry = _text_entry(box, colors)

    _field_label(box, colors, "Data type", 12)
    type_variable = tk.StringVar(value=list(types.keys())[0])
    ttk.Combobox(box, textvariable=type_variable, values=list(types.keys()),
                 width=31, state="readonly").pack(padx=20)

    _field_label(box, colors, "Count", 12)
    count_entry = _text_entry(box, colors, "1")

    def save(event=None):
        name = system_entry.get().strip()
        try:
            count = int(count_entry.get().strip())
        except ValueError:
            return

        if name and count > 0:
            bag.add_item(type_variable.get(), count, name)
            save_backpack()
        box.destroy()
        redraw()

    _dialog_buttons(box, colors, "Add", save)
    count_entry.bind("<Return>", save)
    _show_modal(box, window, system_entry)


def _bag_types(bag):
    """The data types a bag can hold, by the bag's name."""
    if bag.name == "undermining":
        from emt_ppdata.undermining import VALID_UNDERMINING_DATA_TYPES as types
    elif bag.name == "reinforcement":
        from emt_ppdata.reinforcement import VALID_REINFORCEMENT_DATA_TYPES as types
    else:
        from emt_ppdata.acquisition import VALID_ACQUISITION_DATA_TYPES as types

    return types


def _dialog_box(window, title, colors):
    box = tk.Toplevel(window)
    box.title(title)
    box.configure(background=colors['bg'])
    box.transient(window)
    box.resizable(False, False)

    return box


def _field_label(box, colors, text, top):
    tk.Label(box, text=text, font=(FONT, 8), anchor="w", background=colors['bg'],
             foreground=colors['muted']).pack(fill="x", padx=20, pady=(top, 4))


def _text_entry(box, colors, initial=""):
    entry = tk.Entry(box, width=34, font=(FONT, 10), relief="solid",
                     borderwidth=1, background=colors['bg'],
                     foreground=colors['fg'], insertbackground=colors['fg'])
    if initial:
        entry.insert(0, initial)
    entry.pack(padx=20)

    return entry


def _dialog_buttons(box, colors, label, save):
    buttons = tk.Frame(box, background=colors['bg'])
    buttons.pack(padx=20, pady=16)
    RoundedButton(buttons, label, save, colors, 80).pack(side="left", padx=5)
    RoundedButton(buttons, "Cancel", box.destroy, colors, 80).pack(side="left", padx=5)


def _show_modal(box, window, focus):
    """Centre the box over the window, focus it and wait until it closes."""
    box.bind("<Escape>", lambda event: box.destroy())
    _centre_over(box, window)
    focus.focus_set()
    box.grab_set()
    box.wait_window()


def _centre_over(box, parent):
    """update_idletasks first: a Toplevel reports 1x1 until Tk has laid it
    out, and centring on 1x1 puts it in the corner."""
    box.update_idletasks()
    x = parent.winfo_x() + (parent.winfo_width() - box.winfo_width()) // 2
    y = parent.winfo_y() + (parent.winfo_height() - box.winfo_height()) // 2
    box.geometry(f"+{max(0, x)}+{max(0, y)}")
