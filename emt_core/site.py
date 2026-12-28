"""Report merits to the Winters Directives site: contract v1 of its merit-tool API.

One press is GET /cycle, then POST /merits with what was earned since that cycle began
(starts_at). Merits from before go to the local archive, never to the site. report()
makes the calls and decides what the press means for the counts; it changes nothing.
emt_ui/site_report.py applies the Result to the model on the Tk thread.

No tkinter and no emt_models: runs on a worker thread, and tested against a local stub
server in lab/site-report/. The API key is never logged.
"""
import uuid
from dataclasses import dataclass, field
from typing import List, Optional, Tuple
from urllib.parse import urlparse

import requests

from emt_core import database
from emt_core.logging import logger

API = "/api/tool/v1"
TIMEOUT_S = 10
MAX_ENTRIES = 500            # per POST, the site's limit
MAX_MERITS = 9_999_999       # per entry, the site's limit
CYCLE_TRIES = 2              # a 409 naming another cycle: split again, once


@dataclass
class Answer:
    """One HTTP call. kind: 'ok', 'http' (any other status) or 'network'."""
    kind: str
    status: int = 0
    body: dict = field(default_factory=dict)


@dataclass
class Result:
    """What one press means for the counts.

    cycle_id: the site's open cycle, or the stored one when the site was not reached.
    starts_at: when that cycle began, None when the site was not reached.
    older: [(name, address, merits)] earned before starts_at: archive and take off.
    archive_cycle: the cycle `older` is archived under, None when unknown.
    saved: [(name, merits)] the site stored: take exactly these off.
    skipped: names the site did not know; their counts stay.
    batch: batch_id to send again on the next press, or None.
    remaining: systems not sent this press (over MAX_ENTRIES).
    message: one line for the status bar.
    """
    cycle_id: Optional[int]
    message: str
    starts_at: Optional[str] = None
    older: List[Tuple[str, Optional[int], int]] = field(default_factory=list)
    archive_cycle: Optional[int] = None
    saved: List[Tuple[str, int]] = field(default_factory=list)
    skipped: List[str] = field(default_factory=list)
    batch: Optional[str] = None
    remaining: int = 0


def report(url, key, entries, batch, commander, stored_cycle=None):
    """Send one press.

    Args:
        url: The site's base URL, as copied from the site.
        key: The API key, sent as a Bearer token.
        entries: [(name, address or None, merits), ...], merits > 0.
        batch: The batch_id for this press: a fresh uuid4, or the one of an earlier press
            that got no answer. Stored by the caller first, so a crash retries with it.
        commander: Whose credit log the cycle split reads.
        stored_cycle: The site cycle of the last press, None before the first.

    Returns:
        Result. Never raises.
    """
    base = url.strip().rstrip("/")
    if not _safe_url(base):
        return Result(stored_cycle, "The site URL must start with https://; counts kept.",
                      batch=batch)

    for _ in range(CYCLE_TRIES):
        done, batch = _report_to_cycle(base, key, entries, batch, commander, stored_cycle)
        if done is not None:
            return done

    return Result(stored_cycle, "The cycle changed during the report; press Report again.",
                  batch=batch)


def _report_to_cycle(base, key, entries, batch, commander, stored_cycle):
    """One try of report(): GET /cycle, split, POST.

    Returns:
        (Result, batch), or (None, batch) when a 409 names another cycle: try again.
    """
    cycle = _call("GET", f"{base}{API}/cycle", key)
    if cycle.kind != "ok":
        return _failed(cycle, Result(stored_cycle, ""), batch), batch

    current, starts = cycle.body.get("cycle_id"), cycle.body.get("starts_at")
    if not _is_cycle(current, starts):
        return Result(stored_cycle, "The site URL did not answer like the report site; "
                                    "counts kept - check the URL.", batch=batch), batch

    if stored_cycle is not None and current != stored_cycle:
        # The pending batch went to the old cycle; its merits are older now.
        batch = str(uuid.uuid4())

    since = database.credits_since(commander, starts)
    if since is None:
        return Result(stored_cycle, "Could not read the merit log; counts kept - see the log.",
                      batch=batch), batch

    send, older = split(entries, since)
    archive_id = stored_cycle if stored_cycle not in (None, current) else None
    done = Result(current, "", starts_at=starts, older=older, archive_cycle=archive_id)
    if not send:
        return _nothing_new(done, batch), batch

    posted = _post(base, key, current, batch, send[:MAX_ENTRIES])
    if posted.status == 409 and posted.body.get("cycle_id") is not None:
        return None, batch

    if posted.kind != "ok":
        return _failed(posted, done, batch), batch

    return _saved(posted.body, done, len(send) - MAX_ENTRIES), batch


def _safe_url(base):
    """https, or http to this machine only (a local test server): the key travels in it."""
    parts = urlparse(base)
    if parts.scheme == "https" and parts.hostname:
        return True

    return parts.scheme == "http" and parts.hostname in ("127.0.0.1", "localhost")


def _is_cycle(cycle_id, starts_at):
    """Whether GET /cycle answered with the API's fields, not a web page or a portal."""
    if not isinstance(cycle_id, int) or isinstance(cycle_id, bool):
        return False

    if not isinstance(starts_at, str):
        return False

    return database.utc_stamp(starts_at, strict=True) is not None


def split(entries, since):
    """Per system: what was earned since the cycle began, and the rest.

    The count is unreported merits; resets take the oldest first, so the fresh part is
    at most what the credit log holds since the start.

    Args:
        entries: [(name, address, merits), ...].
        since: {name: merits credited since starts_at}.

    Returns:
        (send, older), each [(name, address, merits)] without zero entries.
    """
    send, older = [], []
    for name, address, merits in entries:
        fresh = max(0, min(int(merits), since.get(name, 0)))
        if fresh:
            send.append((name, address, fresh))
        if merits - fresh:
            older.append((name, address, merits - fresh))

    return send, older


def _post(base, key, cycle_id, batch, send):
    body = {
        "cycle_id": cycle_id,
        "batch_id": batch,
        "merits": [{"system_address": address, "system": name,
                    "merits": min(int(merits), MAX_MERITS)}
                   for name, address, merits in send],
    }
    posted = _call("POST", f"{base}{API}/merits", key, body)
    if posted.status == 422:
        logger.warning(f"site_rejected status=422 body={body}")

    return posted


def _nothing_new(done, batch):
    archived = sum(merits for _, _, merits in done.older)
    done.batch = batch
    done.message = (f"Nothing earned since cycle {done.cycle_id} began; "
                    f"{archived:,} older merits archived")

    return done


def _saved(body, done, remaining):
    """A 200. Every line echoes the entry as sent, so `system` is our own name."""
    done.saved = [(row["system"], int(row["merits"])) for row in _lines(body, "saved")]
    done.skipped = [row["system"] for row in _lines(body, "skipped")]
    done.remaining = max(0, remaining)

    parts = [f"Reported {len(done.saved)} systems, {sum(m for _, m in done.saved):,} merits"]
    parts += [f"{name}: not known on the site, kept" for name in done.skipped]
    if done.older:
        parts.append(f"{sum(m for _, _, m in done.older):,} merits from before cycle "
                     f"{done.cycle_id} archived")
    if done.remaining:
        parts.append(f"{done.remaining} more systems: press Report again")
    done.message = " - ".join(parts)

    logger.info(f"site_reported saved={len(done.saved)} skipped={len(done.skipped)} "
                f"archived={len(done.older)} repeat={bool(body.get('repeat'))} "
                f"remaining={done.remaining}")

    return done


def _lines(body, key):
    """The well-formed lines of `saved` or `skipped`; a malformed one is logged, not fatal."""
    lines = body.get(key) if isinstance(body.get(key), list) else []
    good = [row for row in lines if isinstance(row, dict)
            and isinstance(row.get("system"), str) and isinstance(row.get("merits"), int)]
    if len(good) != len(lines):
        logger.warning(f"site_malformed_lines key={key} dropped={len(lines) - len(good)}")

    return good


def _failed(answer, done, batch):
    """Counts stay, and so does the batch: an earlier press with it may have been saved
    without the answer arriving, and only that batch_id keeps the site from counting
    it twice. It goes on a 200 and nowhere else. `done.older` still applies: it holds
    only merits from before the open cycle."""
    done.batch = batch
    if answer.kind == "network":
        done.message = "The site did not answer; counts kept - press Report again."
        return done

    if answer.status >= 500:
        done.message = (f"The site failed (HTTP {answer.status}); counts kept - "
                        f"press Report again later.")
        return done

    defaults = {401: "The API key was refused; create a new key on the site.",
                409: "The site has no open cycle; counts kept - try again later."}
    done.message = (_error_text(answer) or defaults.get(answer.status)
                    or f"The site answered HTTP {answer.status}.")

    return done


def _error_text(answer):
    """The site's sentence: {"error": ...}, or FastAPI's {"detail": [{"msg": ...}]} on 422."""
    if isinstance(answer.body.get("error"), str):
        return answer.body["error"]

    detail = answer.body.get("detail")
    if isinstance(detail, list):
        return "; ".join(str(item.get("msg", "")) for item in detail if isinstance(item, dict))

    if isinstance(detail, str):
        return detail

    return ""


def _call(method, url, key, body=None):
    """One request. Answer, never raises."""
    headers = {"Authorization": f"Bearer {key.strip()}"}
    try:
        response = requests.request(method, url, headers=headers, json=body,
                                    timeout=TIMEOUT_S)
    except requests.RequestException as err:
        logger.warning(f"site_unreachable method={method} error={type(err).__name__}")
        return Answer("network")

    try:
        parsed = response.json()
    except ValueError:
        parsed = {}
    parsed = parsed if isinstance(parsed, dict) else {}
    if response.status_code == 200:
        return Answer("ok", 200, parsed)

    logger.warning(f"site_error method={method} status={response.status_code}")

    return Answer("http", response.status_code, parsed)
