"""Journal event handlers, and the map from event name to handler.

Every handler takes (entry, frame); `frame` is the main panel.
"""
from emt_core import database
from emt_core.duplicate import merit_ledger
from emt_core.logging import logger
from emt_core.merits import apply_merit_correction, apply_merit_restore, update_system_merits
from emt_core.state import state
from emt_core.tracking import follow_commander, on_carrier_jump, on_docked, on_location
from emt_models.backpack import playerBackpack
from emt_models.power import pledgedPower
from emt_models.salvage import Salvage, salvageInventory, VALID_POWERPLAY_SALVAGE_TYPES
from emt_ppdata.acquisition import is_valid_acq_data
from emt_ppdata.reinforcement import is_valid_reinf_data
from emt_ppdata.undermining import is_valid_um_data

# Returned by a handler whose event must not be saved at once. A PowerplayMerits
# event that gains nothing returned before the save in load.py's old
# journal_entry; kept so, its changes go out with the next event's save.
SKIP_SAVE = "skip_save"


def handle(entry, frame):
    """Run the handler for this event; return SKIP_SAVE or None. Unknown events do nothing."""
    handler = HANDLERS.get(entry['event'])
    if handler is None:
        return None

    return handler(entry, frame)


def _is_pp_data(item_name):
    """Whether a micro-resource is PowerPlay data of any kind."""
    return (is_valid_um_data(item_name) or is_valid_reinf_data(item_name)
            or is_valid_acq_data(item_name))


def _pp_data_items(items):
    """(name, count) for each PowerPlay data item in a journal item list."""
    found = []
    for item in items:
        item_name = item.get('Name', '').lower()
        if _is_pp_data(item_name):
            found.append((item_name, item.get('Count', 1)))

    return found


def _on_load_game(entry, frame):
    """LoadGame names the commander; reload if it is another one."""
    state.commander = entry.get('Commander', "")
    follow_commander(frame)


def _on_backpack_change(entry, frame):
    """Track PowerPlay data collection."""
    current = state.current_system
    current_system = current.StarSystem if current else None
    controlling_power = current.ControllingPower if current else None
    player_pledged_power = pledgedPower.Power

    for item_name, item_count in _pp_data_items(entry.get('Added', [])):
        playerBackpack.add_item(item_name, item_count, current_system, controlling_power,
                                player_pledged_power)

    for item_name, item_count in _pp_data_items(entry.get('Removed', [])):
        playerBackpack.remove_item(item_name, item_count)


def _on_deliver_micro_resources(entry, frame):
    """Hand-in PowerPlay data at power contact - capture system distribution for merits."""
    state.last_delivery_counts = {}
    for item_name, item_count in _pp_data_items(entry.get('MicroResources', [])):
        systems_removed = playerBackpack.remove_item(item_name, item_count)
        # Aggregate system counts for merit distribution
        for sys_name, count in systems_removed.items():
            state.add_delivery_count(sys_name, count)


def _on_ship_locker(entry, frame):
    """Cross-check backpack against game state (handles death, etc.)."""
    data_items = entry.get('Data', [])
    if data_items:
        playerBackpack.sync_from_shiplocker(data_items)


def _on_collect_cargo(entry, frame):
    """Only track PowerPlay salvage cargo, not mining commodities."""
    cargo_type = entry.get("Type", "Unknown").lower()
    if cargo_type in VALID_POWERPLAY_SALVAGE_TYPES:
        Salvage.process_collect_cargo(entry, state.current_system)


def _on_search_and_rescue(entry, frame):
    """Remove cargo when delivered to Search and Rescue - only from current system."""
    cargo_type = entry.get("Name", "Unknown").lower()
    if cargo_type not in VALID_POWERPLAY_SALVAGE_TYPES:
        return

    count = entry.get("Count", 1)
    # Log significant PowerPlay cargo deliveries
    if count >= 10:
        logger.info(f"Large PowerPlay cargo delivery: {count}x {cargo_type}")

    # Initialize SAR tracking for this batch
    state.init_sar_tracking()

    # Only process salvage from current system to prevent attribution to wrong systems
    current = state.current_system
    if not (current and current.StarSystem in salvageInventory):
        logger.warning("SearchAndRescue in unknown system - cannot track salvage source")
        return

    _hand_in_salvage(current.StarSystem, cargo_type, count)


def _hand_in_salvage(system_name, cargo_type, count):
    """Take handed-in salvage off the system's inventory and count it for the merits."""
    inventory = salvageInventory[system_name]
    if not inventory.has_cargo(cargo_type):
        logger.warning(f"Handed in {count} {cargo_type} but no inventory tracked "
                       f"in {system_name}")
        return

    removed = inventory.remove_cargo(cargo_type, count)
    state.add_sar_count(system_name, removed)

    # Warn if inventory is short (salvage count mismatch)
    if removed < count:
        logger.warning(f"Salvage inventory short: handed in {count} {cargo_type} "
                       f"but only had {removed} tracked in {system_name}")


def _on_powerplay(entry, frame):
    """The Powerplay snapshot at game load."""
    logger.info(f"PowerPlay status changed - Power: {entry.get('Power', 'Unknown')}")
    # Server snapshot is authoritative - take back merits it never credited
    correction, restored = merit_ledger.reconcile_snapshot(entry)
    if correction < 0:
        apply_merit_correction(-correction)

    apply_merit_restore(restored)
    pledgedPower.__init__(eventEntry=entry)
    frame.update_display(state.current_system)


def _on_powerplay_rank(entry, frame):
    """Rank and power from a PowerplayRank event."""
    new_rank = entry.get('Rank', pledgedPower.Rank)
    if new_rank != pledgedPower.Rank:
        logger.info(f"PowerPlay rank changed: {pledgedPower.Rank} -> {new_rank}")

    pledgedPower.Rank = new_rank
    pledgedPower.Power = entry.get('Power', pledgedPower.Power)


def _on_powerplay_merits(entry, frame):
    """Credit the merits the server really gave, to the systems that earned them."""
    # TotalMerits is the only authoritative number: MeritsGained is regularly
    # reported for awards the server never credited (see emt_core/duplicate.py)
    here = getattr(state.current_system, "StarSystem", None)
    parked_before = len(merit_ledger.pending)
    uncredited, restored, merits_gained = merit_ledger.merits_delta(entry, here)
    _log_merit_event(entry, here, parked_before, uncredited, restored, merits_gained)

    # The ledger baseline, not the raw TotalMerits: a rejected event carries a
    # total the server never held and must not reach the display
    if merit_ledger.baseline is not None:
        pledgedPower.Merits = merit_ledger.baseline
    pledgedPower.Power = entry.get('Power', pledgedPower.Power)

    if uncredited:
        # Earlier events were dropped server side - take them back off the
        # systems that actually received them, not the current one
        apply_merit_correction(uncredited)

    # An award rejected as a resend that the server turns out to have held
    apply_merit_restore(restored)

    if merits_gained <= 0:
        frame.update_display(state.current_system)
        return SKIP_SAVE

    _distribute_merits(merits_gained)
    frame.update_display(state.current_system)

    return None


def _distribute_merits(merits_gained):
    """Credit gained merits to where the handed-in items came from, else the current system."""
    # Check DeliverPowerMicroResources first (backpack hand-in at power contact)
    if state.last_delivery_counts:
        _split_merits(merits_gained, state.last_delivery_counts)
        state.reset_delivery_tracking()
        return

    if state.last_sar_counts is not None and state.last_sar_systems:
        _split_merits(merits_gained, state.last_sar_counts)
        state.reset_sar_tracking()
        return

    update_system_merits(merits_gained)


def _split_merits(merits_gained, counts):
    """Share merits out over systems in proportion to the items each handed in."""
    total_items = sum(counts.values())
    if total_items <= 0:
        return

    merits_per_item = merits_gained / total_items
    for system_name, item_count in counts.items():
        system_merits = int(merits_per_item * item_count)
        update_system_merits(system_merits, system_name=system_name)


def _merit_verdict(parked, restored, uncredited, credited):
    """The first verdict whose condition holds, in priority order; else 'ignored'."""
    checks = [
        ("parked", parked),
        ("restored", bool(restored)),
        ("unwound", bool(uncredited)),
        ("credited", credited > 0),
    ]
    for verdict, holds in checks:
        if holds:
            return verdict

    return "ignored"


def _log_merit_event(entry, system, before, uncredited, restored, credited):
    """Write one PowerplayMerits decision to the merit_events log.

    The verdict is read off what changed rather than returned by
    merits_delta(): the ledger's signature is covered by 44 tests and is not
    worth widening for a log line.
    """
    parked = len(merit_ledger.pending) > before
    verdict = _merit_verdict(parked, restored, uncredited, credited)
    database.record_merit_event(
        stamp=entry.get("timestamp"),
        commander=database.commander(),
        power=entry.get("Power", ""),
        total=entry.get("TotalMerits", 0),
        gained=entry.get("MeritsGained", 0),
        delta=credited,
        system=system,
        verdict=verdict,
    )


HANDLERS = {
    'LoadGame': _on_load_game,
    'BackpackChange': _on_backpack_change,
    'DeliverPowerMicroResources': _on_deliver_micro_resources,
    'ShipLocker': _on_ship_locker,
    'CollectCargo': _on_collect_cargo,
    'SearchAndRescue': _on_search_and_rescue,
    'Powerplay': _on_powerplay,
    'PowerplayRank': _on_powerplay_rank,
    'PowerplayMerits': _on_powerplay_merits,
    'FSDJump': on_location,
    'Location': on_location,
    'CarrierJump': on_carrier_jump,
    'Docked': on_docked,
}
