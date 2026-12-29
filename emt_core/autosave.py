"""Systems whose merits changed since the last write, and the writes themselves."""
from emt_core import database
from emt_core.duplicate import merit_ledger
from emt_models.backpack import save_backpack
from emt_models.power import pledgedPower
from emt_models.salvage import save_salvage
from emt_models.system import systems, dumpSystems

# Systems whose merits changed since the last write. Journal handlers add to
# it; save_now() empties it. A set rather than one name because a single
# PowerplayMerits event can credit the current system, unwind merits off
# several others and give a parked award back to a fourth.
dirty = set()


def touch(*names):
    """Mark systems as needing a write."""
    for name in names:
        if name:
            dirty.add(name)


def save_now():
    """Write the changed systems and the ledger, now.

    Called at the end of every journal event that moved merits. One row is
    about 5 ms whatever the system count, where rewriting all of them is 100 ms
    at 5,000 - which is why this exists instead of a periodic full save.
    """
    if not dirty:
        return

    names = [name for name in dirty if name in systems]
    dirty.clear()
    commander = database.commander()
    rows = [database.system_row(systems[name], commander) for name in names]
    database.save_progress(rows, merit_ledger.export_state())


def update_json_file():
    """The full save: unlike save_now() it also drops the rows of untracked systems."""
    pledgedPower.dumpJson()
    dumpSystems()
    save_salvage()
    save_backpack()
    # A rejected award only gets its merits back when a later event proves the
    # server held it. Closing EDMC in between used to lose them.
    database.save_meta("ledger", merit_ledger.export_state())
