"""EliteMeritTracker: the EDMC plugin entry point and its hooks."""
from typing import Dict, Any

import myNotebook as nb

from emt_core import database, journal, migrate
from emt_core.autosave import save_now, update_json_file
from emt_core.config import configPlugin
from emt_core.duplicate import merit_ledger
from emt_core.legacy import cleanup_legacy_files
from emt_core.logging import logger
from emt_core.state import state
from emt_core.tracking import follow_edmc_system
from emt_core.updater import auto_update, checkVersion
# Not used here: emt_ui/config.py imports these from load.
from emt_core.updater import (  # noqa: F401
    check_prerelease_available, revert_to_release, update_to_prerelease)
from emt_models.backpack import load_backpack
from emt_models.power import pledgedPower
from emt_models.salvage import load_salvage
from emt_models.system import systems, loadSystems
from emt_ui.config import create_config_frame
from emt_ui.main import TrackerFrame
from emt_ui.reset import reset_merits

# The EDMC plugin registry reads a VERSION constant or a __version__ dunder off
# the plugin, and the plugin is this file. The number itself stays where it has
# always lived, on configPlugin, so there is one place to change it.
VERSION = configPlugin.version
__version__ = VERSION

# The main panel; None until plugin_app has run
trackerFrame = None


def plugin_start3(plugin_dir):
    logger.info("EliteMeritTracker plugin starting")

    # Linux: the data folder moved from ~/EliteMeritTracker to XDG_DATA_HOME.
    # First, before migrate.run() creates the new folder.
    database.adopt_legacy()

    # Clean up legacy folders/files from older versions
    cleanup_legacy_files(plugin_dir)
    _migrate_to_sqlite()

    configPlugin.loadConfig()
    loadSystems()
    load_salvage()
    load_backpack()
    state.newest = checkVersion()
    for system in systems.values():
        if system.Active:
            state.current_system = system
            logger.info(f"Restored active system: {system.StarSystem}")

    pledgedPower.loadPower()
    merit_ledger.import_state(database.load_meta("ledger"))
    logger.info(f"Plugin initialized - Systems: {len(systems)}, Power: {pledgedPower.Power}")
    logger.info("Saving on every event that moves merits")


def _migrate_to_sqlite():
    """Import data/*.json into the database, once.

    After cleanup_legacy_files, which is what moves a pre-0.4 JSON file out of
    the plugin root into data/. Every start after the first sees db/migrate.done
    and returns at once. A failed import must not stop the plugin: nothing reads
    the database yet.
    """
    try:
        imported = migrate.run()
        if imported:
            logger.info(f"Migrated to SQLite: {imported['imported']}")
    except Exception:
        # Nothing reads data/*.json any more, so there is nothing to fall
        # back to: the plugin carries on with whatever the database holds.
        logger.exception("SQLite migration failed; starting with what the "
                         "database already has")


def dashboard_entry(cmdr: str, is_beta: bool, entry: Dict[str, Any]):
    if state.current_system:
        trackerFrame.update_display(state.current_system)


def plugin_stop():
    global systems, pledgedPower, configPlugin, trackerFrame

    # The full save: unlike save_now() it also drops the rows of systems
    # that are no longer tracked.
    update_json_file()
    if trackerFrame:
        logger.warning("Destroying tracker frame.")
        trackerFrame.destroy_tracker_frame()
        trackerFrame = None

    systems = None
    pledgedPower = None
    if configPlugin:
        configPlugin.reportOnFSDJump = None
        configPlugin.discordHook = None
        configPlugin.siteUrl = None
        configPlugin.siteApiKey = None
        configPlugin.copyText = None
        configPlugin = None

    trackerFrame = None
    state.current_system = None
    logger.info("Shutting down EliteMeritTracker plugin.")


def plugin_app(parent):
    """Add the tracker panel to EDMC's main window."""
    global trackerFrame
    trackerFrame = TrackerFrame(parent=parent, newest=state.newest)
    # Lambdas, so a click acts on whatever panel is current then
    trackerFrame.create_tracker_frame(lambda: reset_merits(trackerFrame),
                                      lambda: auto_update(trackerFrame))
    if state.current_system:
        trackerFrame.update_display(state.current_system)

    return trackerFrame.frame


def plugin_prefs(parent, cmdr, is_beta):
    return create_config_frame(parent, nb)


def prefs_changed(cmdr, is_beta):
    configPlugin.dumpConfig()
    # Refresh UI to apply hide_stats setting and a theme switch. after_idle:
    # EDMC may apply the new theme after calling prefs_changed.
    if trackerFrame and trackerFrame.frame:
        trackerFrame.frame.after_idle(trackerFrame.apply_theme)


def journal_entry(cmdr, is_beta, system, station, entry, game_state):
    # EDMC names the system it believes you are in on every line it hands over,
    # including the journal it replays at startup. Taking it here means the
    # tracker no longer has to wait for the next FSDJump, Location or Docked -
    # which is what "Workaround: Jump to another system or dock to trigger
    # system update" was about. Starting EDMC with the game already running
    # restored whatever system was Active at the last shutdown, and that is the
    # wrong one if you jumped while it was closed.
    follow_edmc_system(system, trackerFrame)
    state.event_stamp = entry.get('timestamp')

    outcome = journal.handle(entry, trackerFrame)
    if outcome == journal.SKIP_SAVE:
        return

    # Whatever this event moved goes to disk before the next one arrives.
    save_now()
