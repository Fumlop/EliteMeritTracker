"""Putting merits on systems and taking them back off, with the ledger and credit log."""
from emt_core import database
from emt_core.autosave import touch
from emt_core.duplicate import merit_ledger
from emt_core.logging import logger
from emt_core.state import state
from emt_models.power import pledgedPower
from emt_models.system import systems, StarSystem

# Merit calculation constants
MERIT_CARGO_DIVISOR = 1.15
MERIT_CARGO_MULTIPLIER = 0.65


def add_merits_to_system(system_name: str, merits: int):
    """Add merits to a system, creating it if necessary."""
    if system_name in systems:
        systems[system_name].Merits += merits
    else:
        new_system = StarSystem()
        new_system.StarSystem = system_name
        new_system.Merits = merits
        systems[system_name] = new_system

    touch(system_name)


def apply_merit_correction(merits: int):
    """Take back merits the server never credited, off the systems that got them."""
    if merits <= 0:
        return

    fallback = getattr(state.current_system, "StarSystem", None)
    for system_name, amount in merit_ledger.unwind(merits, fallback):
        _take_back(system_name, amount)


def _take_back(system_name, amount):
    """Remove up to `amount` merits from one system and the session total."""
    system = systems.get(system_name)
    if system is None:
        logger.warning(f"Cannot correct {amount} merits for untracked system {system_name}")
        return

    removed = min(amount, system.Merits)
    system.Merits -= removed
    touch(system_name)
    pledgedPower.MeritsSession = max(0, pledgedPower.MeritsSession - removed)

    if removed < amount:
        logger.warning(f"Merit correction for {system_name} clamped: "
                       f"{amount} owed, {removed} available")
    else:
        logger.info(f"Merit correction: {system_name} -{removed}")

    if removed:
        database.record_correction(state.event_stamp, database.commander(),
                                   system_name, removed)


def apply_merit_restore(restored):
    """Give back an award that was rejected as a resend but was genuine.

    The mirror of apply_merit_correction: the merits go to the system the award
    was parked against, not the one the player happens to be in now.
    """
    for system_name, amount in restored:
        logger.info(f"Merit restore: {system_name} +{amount}")
        update_system_merits(amount, system_name=system_name)


def record_credit(system_name, merits):
    """Stamp merits put on or taken off a system, for the site report's cycle split."""
    if system_name and merits:
        database.record_credit(state.event_stamp, database.commander(), system_name, merits)


def update_system_merits(merits_value, system_name: str = None,
                         apply_cargo_formula: bool = False):
    """Unified merit update function.

    Args:
        merits_value: Raw merit value to add
        system_name: Target system (uses current system if None)
        apply_cargo_formula: If True, applies cargo delivery reduction formula
    """
    if merits_value <= 0:
        return

    try:
        merits = int(merits_value)
    except (ValueError, TypeError):
        logger.debug("Invalid merits value")
        return

    if apply_cargo_formula:
        merits = _cargo_merits(merits, system_name)

    # Update session total
    pledgedPower.MeritsSession += merits
    target = _credit_system(merits, system_name)
    touch(target)

    # Remember the attribution so a later server correction hits the right system
    merit_ledger.record(target, merits)
    record_credit(target, merits)


def _cargo_merits(merits, system_name):
    """The merits a PowerPlay cargo delivery earns after the reduction formula."""
    original = merits
    merits = int((merits / MERIT_CARGO_DIVISOR) * MERIT_CARGO_MULTIPLIER)
    logger.info(f"PowerPlay cargo delivery: {system_name} gets {merits} merits "
                f"(reduced from {original})")

    return merits


def _credit_system(merits, system_name):
    """Add merits to `system_name`, or to the current system; return the one credited."""
    if system_name:
        add_merits_to_system(system_name, merits)
        return system_name

    target = getattr(state.current_system, "StarSystem", None)
    if target:
        current = systems.get(target, state.current_system)
        current.Merits += merits
        systems[target] = current

    return target
