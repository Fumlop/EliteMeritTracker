"""The Overview's "Report to site" button: one press to the report site, applied on Tk.

The network call runs on a worker thread (emt_core/site.py). Its Result comes back
through a queue the Tk side polls, never through a Tk call from the worker. Only the
Tk thread touches the model and the database.
"""
import queue
import threading
import uuid

from emt_core import database, site
from emt_core.config import configPlugin
from emt_core.duplicate import merit_ledger
from emt_core.logging import logger
from emt_models.system import systems

CYCLE_KEY = "site_cycle"       # meta: the site cycle the counts belong to
BATCH_KEY = "site_batch"       # meta: batch_id of a press still without an answer
POLL_MS = 150

_busy = False


def configured():
    """Whether both site fields are filled."""
    url = configPlugin.siteUrl.get().strip() if configPlugin.siteUrl else ""
    key = configPlugin.siteApiKey.get().strip() if configPlugin.siteApiKey else ""
    return bool(url and key)


def press(widget, done):
    """Report every system with merits.

    Args:
        widget: A live Tk widget, for after().
        done: done(message, changed_names), called on the Tk thread.
    """
    global _busy
    if _busy:
        done("A report is already on its way.", [])
        return

    entries = [(name, getattr(data, 'SystemAddress', None), int(data.Merits))
               for name, data in systems.items() if data.Merits > 0]
    if not entries:
        done("Nothing to report.", [])
        return

    stored_cycle = database.load_meta(CYCLE_KEY)
    batch = database.load_meta(BATCH_KEY) or str(uuid.uuid4())
    database.save_meta(BATCH_KEY, batch)
    url, key = configPlugin.siteUrl.get(), configPlugin.siteApiKey.get()
    commander = database.commander()
    answers = queue.Queue()
    worker = threading.Thread(
        target=_work, args=(answers, url, key, entries, batch, commander, stored_cycle),
        name="emt-site-report", daemon=True)
    _busy = True
    worker.start()
    # Polled on EDMC's root, not on `widget`: the Overview may close mid-request,
    # and its after() callbacks die with it - the result would never be applied.
    _wait(widget.nametowidget("."), answers, batch, commander, done)


def _work(answers, url, key, entries, batch, commander, stored_cycle):
    """The worker thread: always puts one Result, so the button never stays busy."""
    try:
        result = site.report(url, key, entries, batch, commander, stored_cycle)
    except Exception as err:                  # site.report should not raise; if it does
        logger.error(f"site_report_crashed error={type(err).__name__}")
        result = site.Result(stored_cycle, "The report failed; counts kept - see the log.",
                             batch=batch)
    answers.put(result)


def _wait(root, answers, batch, commander, done):
    global _busy
    try:
        result = answers.get_nowait()
    except queue.Empty:
        root.after(POLL_MS, _wait, root, answers, batch, commander, done)
        return

    _busy = False
    if database.commander() != commander:
        # LoadGame named another pilot mid-request: these counts are not theirs.
        database.save_meta(BATCH_KEY, batch)
        done(f"The commander changed during the report; log in as {commander} "
             f"and press Report again.", [])
        return

    done(*apply(result, batch))


def apply(result, batch):
    """Put one press's Result into the model and the database.

    A failed archive write takes nothing older off; a failed save keeps the press's
    batch_id, so the counts that come back at the next start are not sent twice. What
    the site saved is archived under its cycle too, so every cycle keeps its history.

    Args:
        result: site.Result.
        batch: The batch_id the press was sent with.

    Returns:
        (message, names of the systems whose merits changed).
    """
    commander = database.commander()
    message = result.message
    batch = result.posted_batch or batch
    archived = _archive_older(result, commander)
    if not archived:
        message += " - the older merits could not be archived and stay - see the log"

    if result.saved and not _archive_saved(result, commander, batch):
        message += " - what was sent could not be archived - see the log"

    older = [(name, merits) for name, _, merits in result.older] if archived else []
    changed = sorted({name for name in (_take_off(n, m) for n, m in older + result.saved)
                      if name})
    rows = [database.system_row(systems[name], commander) for name in changed]
    saved = database.save_progress(rows, merit_ledger.export_state())
    if not saved:
        message += " - the database write failed - see the log"

    if archived and result.week_start:
        database.prune_credits(commander, result.week_start)
    database.save_meta(CYCLE_KEY, result.cycle_id)
    database.save_meta(BATCH_KEY, result.batch if saved else (result.batch or batch))

    return message, changed


def _archive_older(result, commander):
    """Archive the merits from before the cycle's week. True when there were none."""
    if not result.older:
        return True

    return database.archive_cycle(result.archive_cycle, commander, result.older,
                                  earned_before=result.week_start)


def _archive_saved(result, commander, batch):
    """Archive what the site saved under its cycle, with the address the system holds."""
    entries = []
    for name, merits in result.saved:
        tracked = name if name in systems else _match(name)
        address = getattr(systems.get(tracked), "SystemAddress", None)
        entries.append((tracked or name, address, merits))

    return database.archive_sent(result.cycle_id, commander, entries, batch)


def _take_off(name, merits):
    """Take exactly `merits` off a system: merits earned since the press stay.

    Returns:
        The tracked name, or None if the system is not tracked.
    """
    tracked = name if name in systems else _match(name)
    if tracked is None:
        return None

    system = systems[tracked]
    system.Merits = max(0, system.Merits - int(merits))
    if system.Merits == 0:
        merit_ledger.forget(tracked)
    return tracked


def _match(name):
    """The tracked name the site's spelling stands for; it matches without case."""
    wanted = name.casefold()
    return next((tracked for tracked in systems if tracked.casefold() == wanted), None)
