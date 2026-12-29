"""The Settings tab, in RhinoSpotter's layout: sections at the left, the picked page beside it."""
from tkinter import ttk

from emt_core.config import configPlugin
from emt_ui.pages import Pages

PLACEHOLDERS = "@MeritsValue, @System, @SystemStatus, @CPOpposition, @CPControlling"
ENTRY_WIDTH = 50                # characters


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


def _entry(variable, **options):
    """A maker for Page.row(): a text entry on `variable`."""
    return lambda frame: ttk.Entry(frame, textvariable=variable, width=ENTRY_WIDTH, **options)


def _copy_page(page):
    page.row("Template", _entry(configPlugin.copyText))
    page.note(f"Must hold @MeritsValue and @System. Fills in: {PLACEHOLDERS}")


def _report_page(page):
    """Discord webhook or report site URL and key; only one side can be filled."""
    discord, = page.row("Discord webhook", _entry(configPlugin.discordHook))
    site, = page.row("Site URL", _entry(configPlugin.siteUrl))
    key, = page.row("Site API key", _entry(configPlugin.siteApiKey, show="*"))
    page.note("Fill Discord or the report site, not both. "
              "The site shows its URL and key under API key for MeritTracker.")
    _only_one(page.frame, [(discord, configPlugin.discordHook)],
              [(site, configPlugin.siteUrl), (key, configPlugin.siteApiKey)])


def _display_page(page):
    page.tick("Hide Power, Rank, Total merits and the system details in the main window",
              configPlugin.hide_stats, "The current system and its merits stay.")


def _running_text():
    channel = "pre-release" if configPlugin.beta else "stable release"
    return f"{configPlugin.version}, {channel}"


def _updates_page(page, nb):
    """Which channel runs, and the button that switches it. Messages replace the note."""
    page.row("Running", lambda frame: nb.Label(frame, text=_running_text()))
    if configPlugin.beta:
        text, command = "Revert to latest release", lambda: _revert(note)
    else:
        text, command = "Update to pre-release", lambda: _to_prerelease(note)
    page.buttons(lambda frame: nb.Button(frame, text=text, command=command))
    note = page.note("A pre-release has the newest fixes and may still have bugs.")


def _to_prerelease(note):
    from emt_core.updater import update_to_prerelease, check_prerelease_available
    prerelease = check_prerelease_available()
    if not prerelease:
        note.config(text="No newer pre-release is available.")
        return

    if not update_to_prerelease():
        note.config(text="The pre-release could not be installed: see the log.")
        return

    note.config(text=f"Pre-release {prerelease} installed: restart EDMC to run it.")


def _revert(note):
    from emt_core.updater import revert_to_release
    if not revert_to_release():
        note.config(text="The latest release could not be installed: see the log.")
        return

    note.config(text="Latest release installed: restart EDMC to run it.")


def create_config_frame(parent, nb):
    """The Settings tab: one page per section, the first one shown.

    Args:
        parent: EDMC's settings notebook.
        nb: EDMC's myNotebook, or tkinter in a test.

    Returns:
        The tab's frame.
    """
    tab = Pages(parent, nb)
    _copy_page(tab.add("Copy text"))
    _report_page(tab.add("Reports"))
    _display_page(tab.add("Display"))
    _updates_page(tab.add("Updates"), nb)

    return tab.frame
