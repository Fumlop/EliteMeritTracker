"""The Overview window: what merits are where, and what to do with them.

Three tabs in one window:

    Session     - the systems holding merits, with Copy and Reset per system
    Shiplocker  - the three Powerplay bags and the salvage hold
    Archive     - what each site cycle was sent, and what it kept unsent

One Toplevel. Every draw throws the widgets away and builds them again, so
there is one code path for every click rather than a partial-update matrix per
action. What a draw must not throw away is the tab and how far each list had
been scrolled - that lives in _state and scroll_list, outside the widgets.

Colours come from emt_ui/palette.py: the EDMC theme for the window, the eight
fixed tags for how a system is doing.
"""
import csv
import tkinter as tk
from tkinter import filedialog, messagebox

from emt_core import database
from emt_core.config import configPlugin
from emt_core.duplicate import merit_ledger
from emt_core.logging import logger
from emt_core.report import report
from emt_models.power import pledgedPower
from emt_models.system import systems
from emt_ui import scroll_list, site_report
from emt_ui.archive_tab import archive_tab
from emt_ui.palette import TAGS, row_tag, window_colors
from emt_ui.shiplocker_tab import shiplocker_tab
from emt_ui.widgets import FONT, RoundedButton, clickable

# Seven tenths of the screen, never past eight, and centred. A share rather
# than a stored geometry: a size saved on a 3840x2160 monitor opens off-screen
# on a laptop, and the tabs are fixed-width inside so there is nothing to
# measure off the content.
SCREEN_SHARE = 0.7
MAX_SHARE = 0.8
MIN_WIDTH = 900
MIN_HEIGHT = 560

TABS = ("Session", "Shiplocker", "Archive")

_window = None
_tracker_frame = None

# What the window is showing. Kept out of the widgets: a draw destroys them.
_state = {
    "tab": "Session",
    "status": "",
}


def is_open():
    return _window is not None and bool(_window.winfo_exists())


def show_power_info(parent, pp=None, sy=None, tracker_frame=None):
    """Open the Overview window, or raise the one already open.

    Args:
        parent: The EDMC frame the window hangs off.
        pp: Unused. Kept because load.py and emt_ui/main.py pass it.
        sy: Unused, as above.
        tracker_frame: The TrackerFrame to refresh after a reset.
    """
    global _window, _tracker_frame

    if tracker_frame is not None:
        _tracker_frame = tracker_frame

    if is_open():
        _state["status"] = ""
        _draw()
        _raise()
        return _window

    _window = tk.Toplevel(parent)
    _window.title("EliteMeritTracker - Overview")
    _window.configure(background=window_colors()['bg'])
    _window.bind("<Destroy>", _log_destroy, add="+")
    _window.bind("<Escape>", lambda event: _window.destroy())
    _size(_window)

    _state["status"] = ""
    scroll_list.positions.clear()
    _draw()
    _raise()

    return _window


def _raise():
    """Bring the window up over whatever is in front.

    lift() alone loses the race: a process without the foreground cannot take
    it. Topmost wins it, and is dropped the moment the window has the focus -
    every second it keeps the flag after that is a second it shadows whatever
    is clicked next.
    """
    if not is_open():
        return

    if _window.state() == "iconic":
        _window.deiconify()

    _window.attributes("-topmost", True)
    _window.bind("<FocusIn>", _drop_topmost, add="+")
    _window.lift()
    _window.focus_force()


def _drop_topmost(event):
    if not is_open():
        return

    if event.widget.winfo_toplevel() is not _window:
        return

    _window.attributes("-topmost", False)
    _window.unbind("<FocusIn>")


def _size(window):
    """Seven tenths of the screen, capped at eight, centred, with a floor.

    The cap is what keeps MIN_WIDTH from opening a window wider than the
    screen on a small display.
    """
    screen_width = window.winfo_screenwidth()
    screen_height = window.winfo_screenheight()
    width = min(max(MIN_WIDTH, int(screen_width * SCREEN_SHARE)),
                int(screen_width * MAX_SHARE))
    height = min(max(MIN_HEIGHT, int(screen_height * SCREEN_SHARE)),
                 int(screen_height * MAX_SHARE))
    x = max(0, (screen_width - width) // 2)
    y = max(0, (screen_height - height) // 2)

    logger.debug(f"overview: {width}x{height}+{x}+{y}, "
                 f"{SCREEN_SHARE:.0%} of {screen_width}x{screen_height}")
    window.geometry(f"{width}x{height}+{x}+{y}")
    window.minsize(min(MIN_WIDTH, width), min(MIN_HEIGHT, height))


def _log_destroy(event):
    if _window is not None and event.widget is _window:
        logger.debug("overview: the window was destroyed")


def _clear(window):
    for child in window.winfo_children():
        child.destroy()


# ---------------------------------------------------------------- the drawing


def _draw():
    """Build the tab bar and the active tab into the empty window."""
    if not is_open():
        return

    colors = window_colors()
    scroll_list.remember_scroll()
    _clear(_window)
    _window.configure(background=colors['bg'])

    _tab_bar(_window, colors)

    body = tk.Frame(_window, background=colors['bg'])
    body.pack(side="top", fill="both", expand=True)

    if _state["tab"] == "Session":
        _session_tab(body, colors)
    elif _state["tab"] == "Archive":
        archive_tab(body, colors, _draw)
    else:
        shiplocker_tab(body, colors, _window, _draw)

    _footer(_window, colors)


def _tab_bar(parent, colors):
    bar = tk.Frame(parent, background=colors['bg'],
                   highlightbackground=colors['button_bg'], highlightthickness=1)
    bar.pack(side="top", fill="x")

    for name in TABS:
        active = name == _state["tab"]
        button = tk.Label(
            bar, text=name, font=(FONT, 10, "bold" if active else "normal"),
            background=colors['bg'],
            foreground=colors['fg'] if active else colors['muted'],
            padx=18, pady=7, cursor="hand2",
        )
        button.pack(side="left")
        if active:
            underline = tk.Frame(bar, background=colors['highlight'], height=2)
            underline.place(in_=button, relwidth=1.0, anchor="sw", relx=0, rely=1.0)
        clickable(button, lambda name=name: _pick_tab(name))


def _footer(parent, colors):
    text = _state["status"] or _pledge_line()
    tk.Label(parent, text=text, font=(FONT, 8), anchor="w",
             background=colors['bg'], foreground=colors['muted']
             ).pack(side="bottom", fill="x", padx=12, pady=(2, 5))


def _pledge_line():
    """The footer text when there is no status: who the commander is pledged to."""
    if not pledgedPower.Power:
        return "not pledged"

    return (f"{pledgedPower.Power} - Rank {pledgedPower.Rank} - "
            f"{pledgedPower.Merits:,} merits - pledged {pledgedPower.TimePledgedStr}")


# ------------------------------------------------------------- the session tab


def _session_tab(parent, colors):
    """Every system holding merits, with the report text it would produce."""
    tracked = {name: data for name, data in systems.items() if data.Merits > 0}

    head = tk.Frame(parent, background=colors['bg'])
    head.pack(side="top", fill="x", padx=18, pady=(14, 8))
    tk.Label(head, text="SYSTEMS HOLDING MERITS", font=(FONT, 8),
             background=colors['bg'], foreground=colors['muted']
             ).pack(side="left")
    tk.Label(head, text="tracked", font=(FONT, 8), background=colors['bg'],
             foreground=colors['muted']).pack(side="right", padx=(6, 0))
    tk.Label(head, text=f"{sum(d.Merits for d in tracked.values()):,}",
             font=(FONT, 16, "bold"), background=colors['bg'],
             foreground=colors['highlight']).pack(side="right")

    # The bottom bar is packed before the scrolling list, not after: pack gives
    # space in the order it is asked for, so a list that expands first leaves
    # the bar nothing and the last row is drawn under it.
    bar = tk.Frame(parent, background=colors['bg'])
    bar.pack(side="bottom", fill="x", padx=18, pady=10)
    RoundedButton(bar, "Copy all systems", _copy_all, colors, 130).pack(side="left", padx=(0, 8))
    RoundedButton(bar, "Export CSV", _export_csv, colors, 100).pack(side="left")
    if site_report.configured():
        RoundedButton(bar, "Report to site", _report_to_site, colors, 120).pack(
            side="left", padx=(8, 0))
    RoundedButton(bar, "Reset all", _reset_all, colors, 90).pack(side="right")

    inner = scroll_list.scrollable(parent, "session", colors)

    if not tracked:
        tk.Label(inner, text="No systems with merits yet.", font=(FONT, 10, "italic"),
                 background=colors['bg'], foreground=colors['muted']
                 ).pack(anchor="w", pady=20)

    for index, (name, data) in enumerate(tracked.items()):
        _session_row(inner, colors, name, data, index)


def _session_row(parent, colors, name, system, index):
    background = TAGS[row_tag(system, index)][0]
    row = tk.Frame(parent, background=colors['bg'])
    row.pack(side="top", fill="x", pady=(0, 6))

    tk.Frame(row, background=background, width=4).pack(side="left", fill="y")

    box = tk.Frame(row, background=colors['bg'], padx=12, pady=9,
                   highlightbackground=colors['button_bg'], highlightthickness=1)
    box.pack(side="left", fill="both", expand=True)

    buttons = tk.Frame(box, background=colors['bg'])
    buttons.pack(side="right", padx=(12, 0))
    text = _report_text(name, system)
    RoundedButton(buttons, "Copy", lambda: _copy(text, name), colors, 70).pack(side="left", padx=4)
    RoundedButton(buttons, "Reset", lambda: _reset(name), colors, 70).pack(side="left", padx=4)

    tk.Label(box, text=f"{system.Merits:,}", font=(FONT, 15, "bold"), width=11,
             anchor="e", background=colors['bg'], foreground=colors['highlight']
             ).pack(side="right")

    left = tk.Frame(box, background=colors['bg'])
    left.pack(side="left", fill="x", expand=True)
    tk.Label(left, text=name, font=(FONT, 11), anchor="w", background=colors['bg'],
             foreground=colors['fg']).pack(side="top", fill="x")
    tk.Label(left, text=_summary(system), font=(FONT, 8), anchor="w",
             background=colors['bg'], foreground=colors['muted']
             ).pack(side="top", fill="x", pady=(2, 0))
    track = tk.Frame(left, background=colors['button_bg'], height=8)
    track.pack(side="top", fill="x", pady=(6, 0))
    track.pack_propagate(False)

    filled = max(0.0, min(1.0, system.getSystemProgressNumber() / 100.0))
    if filled:
        tk.Frame(track, background=background).place(relwidth=filled, relheight=1.0)

    tk.Label(left, text=text, font=("Consolas", 8), anchor="w", justify="left",
             background=colors['bg'], foreground=colors['fg']
             ).pack(side="top", fill="x", pady=(6, 0))


def _summary(system):
    """The one-line state of a system, as the row sub-line shows it."""
    parts = [system.getSystemStateText(), system.ControllingPower,
             f"{system.getSystemProgressNumber():.2f} %"]
    net = system.getPowerPlayCycleNetStatusText()
    if net:
        parts.append(net)

    return "  -  ".join(part for part in parts if part)


# ---------------------------------------------------------------- the actions


def _pick_tab(name):
    _state["tab"] = name
    _state["status"] = ""
    _draw()


def _report_text(name, system):
    """Expand the copy-text template for one system.

    @SystemStatus is replaced before @System: the other way round leaves a
    "Status" remnant in the output.
    """
    text = configPlugin.copyText.get().replace('@MeritsValue', str(system.Merits))
    if '@SystemStatus' in text:
        text = text.replace('@SystemStatus', system.getSystemStatusShort())
    text = text.replace('@System', name)

    conflict = system.PowerplayConflictProgress
    if '@CPControlling' in text:
        if conflict:
            text = text.replace(
                '@CPControlling',
                f"{system.ControllingPower} {system.getSystemProgressNumber():.2f}%")
        else:
            text = text.replace(
                '@CPControlling',
                f"{system.ControllingPower} {system.PowerplayStateReinforcement}")

    if '@CPOpposition' in text:
        if conflict and len(conflict) > 1:
            second = conflict[1]
            text = text.replace('@CPOpposition',
                                f"{second.power} {second.progress * 100:.2f}%")
        else:
            real_um = getattr(system, 'RealUndermining', system.PowerplayStateUndermining)
            text = text.replace('@CPOpposition', f"Opposition {real_um}")

    return text


def _copy(text, name):
    """Send the report to Discord if a webhook is set, otherwise to the
    clipboard. A Discord send also clears the system, as it always has."""
    if configPlugin.discordHook.get():
        report.send_to_discord(text)
        _reset(name)
        return

    if is_open():
        _window.clipboard_clear()
        _window.clipboard_append(text)
        _window.update()

    _state["status"] = f"Copied {name} to the clipboard"
    _draw()


def _copy_all():
    texts = [_report_text(name, data) for name, data in systems.items()
             if data.Merits > 0]
    if not texts:
        _state["status"] = "Nothing to copy"
        _draw()
        return

    _copy("\n".join(texts), "Systems worked on")


def _reset(name):
    """Zero a system's merits and forget its credits in the ledger."""
    if name in systems:
        systems[name].Merits = 0
        merit_ledger.forget(name)
        saved = _save([name])
        _refresh_tracker(name)
    else:
        saved = True

    _state["status"] = f"Reset {name}" if saved else (
        f"Reset {name}, but the database write failed - see the log")
    _draw()


def _reset_all():
    """Zero every system's merits. Asked first: it is the one button here that
    cannot be undone, and the main panel's Reset asks too."""
    holding = [name for name, data in systems.items() if data.Merits > 0]
    if not holding:
        _state["status"] = "Nothing to reset"
        _draw()
        return

    if not messagebox.askyesno(
            "Reset all",
            f"Set the merits of {len(holding)} systems to zero?\n\n"
            "This cannot be undone.",
            parent=_window):
        return

    for name in holding:
        systems[name].Merits = 0
        merit_ledger.forget(name)

    saved = _save(holding)
    _state["status"] = "Reset every system" if saved else (
        "Reset every system, but the database write failed - see the log")
    _refresh_tracker(None)
    _draw()


def _report_to_site():
    """Send every system with merits to the report site; the status line says how it went."""
    _state["status"] = "Reporting to the site..."
    _draw()
    site_report.press(_window, _reported)


def _reported(message, changed):
    _state["status"] = message
    if changed:
        _refresh_tracker(None)

    _draw()


def _save(names):
    """Write the reset systems and the ledger now, as autosave.save_now() does
    for a journal event. Without it the database kept the old merits until
    EDMC closed cleanly, and a crash brought them back. True if it went
    through."""
    commander = database.commander()
    rows = [database.system_row(systems[name], commander) for name in names]

    return database.save_progress(rows, merit_ledger.export_state())


def _refresh_tracker(name):
    if _tracker_frame is None:
        return

    from emt_core.state import state
    current = state.current_system
    if current and (name is None or current.StarSystem == name):
        _tracker_frame.update_display(current)


def _export_csv():
    """Every tracked system as semicolon-separated CSV."""
    path = filedialog.asksaveasfilename(
        defaultextension=".csv",
        filetypes=[("CSV files", "*.csv"), ("All Files", "*.*")],
        title="Save CSV File",
    )
    if not path:
        return

    headers = ["System", "Status", "Controlling Power", "Powerplay Cycle",
               "Reinforcement", "Undermining", "Opposition", "Merits"]
    try:
        with open(path, mode="w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle, delimiter=";")
            writer.writerow(headers)
            for name, data in systems.items():
                writer.writerow([
                    name,
                    data.getSystemStateText(),
                    data.ControllingPower,
                    data.getPowerPlayCycleNetStatusText(),
                    data.PowerplayStateReinforcement,
                    getattr(data, 'RealUndermining', data.PowerplayStateUndermining),
                    ", ".join(data.Opposition) if data.Opposition else "",
                    data.Merits,
                ])
    except OSError as err:
        logger.warning(f"csv_not_written error={type(err).__name__}")
        _state["status"] = f"Could not write {path}"
        _draw()
        return

    _state["status"] = f"Exported to {path}"
    _draw()
