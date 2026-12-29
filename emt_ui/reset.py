"""The main panel's Reset button: confirm, then zero the merits but keep the current system."""
import tkinter as tk
from tkinter import messagebox

from emt_core.duplicate import merit_ledger
from emt_core.logging import logger
from emt_core.state import state
from emt_models.power import pledgedPower
from emt_models.system import systems, dumpSystems


def reset_merits(frame):
    """Ask, then reset the session merits and drop every system but the current one.

    frame: the main panel; its parent places the dialog and it shows the result.
    """
    logger.info("Reset button clicked")
    if not _confirm(frame.parent):
        logger.info("Reset cancelled by user")
        return

    # Reset session merits for the pledged power
    pledgedPower.MeritsSession = 0
    current_system_name = _current_system_name()
    current_system_data = systems.get(current_system_name) if current_system_name else None
    logger.info(f"Reset preserving current system: {current_system_name}")

    # Clear all systems from cache
    systems.clear()
    merit_ledger.forget_all()
    _restore_current(current_system_name, current_system_data)

    # Save the cleared systems to disk
    dumpSystems()
    frame.update_display(state.current_system)
    logger.info("Reset completed successfully")


def _confirm(parent):
    """Show the yes/no dialog near the EDMC window; True when the user says yes."""
    # A temporary hidden toplevel window positions the dialog near EDMC
    dialog_parent = tk.Toplevel(parent)
    dialog_parent.withdraw()
    if parent:
        _place_near(dialog_parent, parent)

    result = messagebox.askyesno(
        "Confirm Reset",
        "This will reset all merit counts to zero. Are you sure?",
        icon='warning',
        parent=dialog_parent
    )
    dialog_parent.destroy()

    return result


def _place_near(dialog_parent, parent):
    """Move the dialog's parent next to the EDMC window; keep the default spot on failure."""
    try:
        x = parent.winfo_rootx() + 50
        y = parent.winfo_rooty() + 50
        dialog_parent.geometry(f"+{x}+{y}")
    except Exception:
        pass


def _current_system_name():
    """The most recently active system, else the current one, else None."""
    active_name = None
    for name, system_data in systems.items():
        if system_data.Active:
            active_name = name
            break

    if not active_name and state.current_system:
        return state.current_system.StarSystem

    return active_name


def _restore_current(current_system_name, current_system_data):
    """Put the current system back with its data but zero merits."""
    if not current_system_data:
        logger.warning("No current system found to preserve during reset")
        return

    current_system_data.Merits = 0
    systems[current_system_name] = current_system_data
    logger.info(f"Restored current system with 0 merits: {current_system_name}")
