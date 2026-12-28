"""Following the game: which system the commander is in, and whose data is loaded.

Every function that touches the panel takes it as `frame`; it is None until
plugin_app has run.
"""
from emt_core import database
from emt_core.logging import logger
from emt_core.state import state
from emt_models.backpack import load_backpack
from emt_models.salvage import load_salvage
from emt_models.system import systems, StarSystem, loadSystems


def follow_edmc_system(name, frame):
    """Switch to the system EDMC says we are in, if it is not the current one.

    Only switches. The PowerPlay data on a system still comes from FSDJump and
    Location, which carry it - this is handed a name and nothing else, so an
    unknown system gets the same minimal entry a Docked event would create and
    is filled in by the next event that knows more.
    """
    if not name or name == "Nomansland":
        return

    if state.current_system is not None and state.current_system.StarSystem == name:
        return

    if name not in systems:
        _add_minimal_system(name)
    updateSystemTracker(state.current_system, systems[name])
    # The panel does not exist until plugin_app has run, and journal_entry can
    # fire before it during the startup replay.
    if frame is not None:
        frame.update_display(state.current_system)


def follow_commander(frame):
    """Reload the models when LoadGame names a different pilot than the one
    they were read under.

    plugin_start3 runs before EDMC replays any journal line, so the models are
    read under whatever was stored last - or under '' on a fresh install and
    on the first start after the JSON import. Without this the next save would
    write one commander's systems, merits and shiplocker under another's name.

    Rows saved while the pilot was unknown are adopted rather than abandoned;
    see database.adopt().
    """
    name = database.commander()
    if name == database.loaded_commander():
        return

    database.adopt(name)
    logger.info(f"commander_changed known={bool(name)} reload=database")
    was_active = state.current_system.StarSystem if state.current_system else None
    systems.clear()
    loadSystems()
    load_salvage()
    load_backpack()

    # systems.clear() dropped whatever state.current_system pointed at, and a
    # stale object that is no longer a key of `systems` makes
    # updateSystemTracker raise on the next journal line.
    state.current_system = systems.get(was_active) if was_active else None
    if frame and state.current_system:
        frame.update_display(state.current_system)


def on_location(entry, frame):
    """FSDJump and Location events contain full PowerPlay data."""
    name_system = entry.get('StarSystem', "Nomansland")
    if name_system not in systems:
        new_system = StarSystem(eventEntry=entry)
        new_system.setReported(False)
        systems[new_system.StarSystem] = new_system
    else:
        systems[name_system].updateSystem(eventEntry=entry)

    updateSystemTracker(state.current_system, systems[name_system])
    frame.update_display(state.current_system)


def on_carrier_jump(entry, frame):
    """A carrier jump counts as a location only while docked on the carrier."""
    if entry['Docked'] == True:  # noqa: E712  kept as the journal check always was
        on_location(entry, frame)


def on_docked(entry, frame):
    """Docked event doesn't have PowerPlay data - only update current system tracking."""
    name_system = entry.get('StarSystem', "Nomansland")
    # New system discovered via docking - minimal entry, full data on next Location.
    # A known system is just switched to, its PowerPlay data left alone.
    if name_system not in systems:
        _add_minimal_system(name_system)

    updateSystemTracker(state.current_system, systems[name_system])
    frame.update_display(state.current_system)


def _add_minimal_system(name):
    """Track a system known only by name, to be filled in by a later event."""
    new_system = StarSystem(eventEntry={'StarSystem': name})
    new_system.setReported(False)
    systems[name] = new_system


def updateSystemTracker(oldSystem, newSystem):
    """Mark `newSystem` as the active, current system and `oldSystem` as inactive."""
    if oldSystem is not None:
        systems[oldSystem.StarSystem].Active = False
    systems[newSystem.StarSystem].Active = True
    state.current_system = newSystem

    # Log only if system has meaningful merit activity
    if newSystem.Merits > 0 or (oldSystem and oldSystem.Merits > 0):
        old_name = oldSystem.StarSystem if oldSystem else 'None'
        logger.info(f"System changed: {old_name} -> {newSystem.StarSystem} "
                    f"(Merits: {newSystem.Merits})")
