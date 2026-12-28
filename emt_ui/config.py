import itertools
import tkinter as tk
from tkinter import ttk
import myNotebook as nb
from emt_core.config import configPlugin


def _only_one(frame, first, second):
    """Grey out one side while the other holds text: Discord, or the report site.

    first, second: [(entry, StringVar), ...], one list per side. With both
    sides filled, from an older config, both stay editable so one can be
    cleared. The traces go with `frame`: the StringVars outlive the dialog.
    """
    def filled(side):
        return any(var.get().strip() for _, var in side)

    def sync(*_args):
        for own, other in ((first, second), (second, first)):
            blocked = filled(other) and not filled(own)
            for entry, _ in own:
                entry.config(state="disabled" if blocked else "normal")

    traces = [(var, var.trace_add("write", sync)) for _, var in first + second]

    def drop(event):
        if event.widget is not frame:
            return

        for var, trace in traces:
            var.trace_remove("write", trace)

    frame.bind("<Destroy>", drop, add="+")
    sync()


def _spacer(frame, rows):
    """An empty row between two sections."""
    nb.Label(frame, text="").grid(row=next(rows), column=0, sticky="w", padx=5, pady=5)


def _heading(frame, rows, text):
    """A field label on its own row."""
    nb.Label(frame, text=text).grid(row=next(rows), column=0, sticky="w", padx=5, pady=5)


def _entry_row(frame, rows, variable, **options):
    """A full-width text entry on its own row."""
    entry = ttk.Entry(frame, textvariable=variable, width=50, **options)
    entry.grid(row=next(rows), column=0, padx=5, pady=5, sticky="we")

    return entry


def _add_copy_text_rows(frame, rows):
    """The copy-paste template and the placeholders it may hold."""
    nb.Label(
        frame,
        text="Copy paste text value - Text must contain @MeritsValue and @System for replacement"
    ).grid(row=next(rows), column=0, sticky="w", padx=5, pady=5)

    nb.Label(
        frame,
        text="@MeritsValue, @System, @SystemStatus, @CPOpposition, @CPControlling"
    ).grid(row=next(rows), column=0, sticky="w", padx=5, pady=5)
    _entry_row(frame, rows, configPlugin.copyText)


def _add_report_rows(frame, rows):
    """Discord webhook or report site URL and key; only one side can be filled."""
    _heading(frame, rows, "Discord webhook URL")
    discord_entry = _entry_row(frame, rows, configPlugin.discordHook)

    _heading(frame, rows, "Report site URL")
    site_entry = _entry_row(frame, rows, configPlugin.siteUrl)

    _heading(frame, rows, "Report site API key")
    key_entry = _entry_row(frame, rows, configPlugin.siteApiKey, show="*")

    nb.Label(
        frame,
        text="Fill Discord or the report site, not both. "
             "The site shows its URL and key under API key for MeritTracker."
    ).grid(row=next(rows), column=0, sticky="w", padx=5, pady=(0, 5))
    _only_one(frame, [(discord_entry, configPlugin.discordHook)],
              [(site_entry, configPlugin.siteUrl), (key_entry, configPlugin.siteApiKey)])


def _add_option_rows(frame, rows):
    """The report-on-jump and hide-stats checkboxes."""
    nb.Checkbutton(
        frame,
        text="Report merits from source system to Discord on FSDJump",
        variable=configPlugin.reportOnFSDJump
    ).grid(row=next(rows), columnspan=2, sticky=tk.W)

    nb.Checkbutton(
        frame,
        text="Hide PowerPlay stats (Power, Rank, Total Merits) from main UI",
        variable=configPlugin.hide_stats
    ).grid(row=next(rows), columnspan=2, sticky=tk.W)


def _add_beta_rows(frame, rows):
    """Beta Update Section: which channel runs, and the button to switch it."""
    nb.Label(frame, text="Beta Updates", font=("TkDefaultFont", 9, "bold")).grid(
        row=next(rows), column=0, sticky="w", padx=5, pady=(10, 5))

    beta_frame = nb.Frame(frame)
    beta_frame.grid(row=next(rows), column=0, columnspan=2, sticky="we", padx=5, pady=5)

    # Status label
    beta_status_label = nb.Label(beta_frame, text="")
    beta_status_label.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 5))

    def update_beta_status():
        if configPlugin.beta:
            beta_status_label.config(text="Currently running: Beta version")
            return

        beta_status_label.config(text="Currently running: Stable release")

    update_beta_status()

    def on_update_to_beta():
        from load import update_to_prerelease, check_prerelease_available
        prerelease = check_prerelease_available()
        if not prerelease:
            beta_status_label.config(text="No pre-release available")
            return

        if update_to_prerelease():
            beta_status_label.config(text=f"Beta {prerelease} installed! Restart EDMC.")
            update_beta_status()

    def on_revert_to_release():
        from load import revert_to_release
        if revert_to_release():
            beta_status_label.config(text="Reverted to stable! Restart EDMC.")
            update_beta_status()

    # Show different buttons based on current state
    text, command = "Update to Pre-Release", on_update_to_beta
    if configPlugin.beta:
        text, command = "Revert to Latest Release", on_revert_to_release
    nb.Button(
        beta_frame,
        text=text,
        command=command
    ).grid(row=1, column=0, padx=(0, 10), sticky="w")


def _add_version_row(frame, rows):
    """Version label with beta indicator."""
    version_text = f"Version {configPlugin.version}"
    if configPlugin.beta:
        version_text += " (Beta)"

    nb.Label(
        frame,
        text=version_text
    ).grid(row=next(rows), column=0, sticky="w", padx=5, pady=5)


def create_config_frame(parent, nb):
    config_frame = nb.Frame(parent)
    config_frame.columnconfigure(1, weight=1)
    rows = itertools.count(1)

    _add_copy_text_rows(config_frame, rows)
    _spacer(config_frame, rows)
    _add_report_rows(config_frame, rows)
    _add_option_rows(config_frame, rows)
    _spacer(config_frame, rows)
    _spacer(config_frame, rows)
    _add_beta_rows(config_frame, rows)
    _spacer(config_frame, rows)
    _add_version_row(config_frame, rows)

    return config_frame
