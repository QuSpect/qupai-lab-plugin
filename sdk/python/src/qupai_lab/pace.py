"""Waiting before asking the platform again, bounded, for the calls that may be sent again: its ``429 Too Many
Requests``, and the moments the way to the lab is down (a restart of the platform, of its gateway, or of the way to
the lab's PC).

QuPai's gateway answers ``429`` (``urn:qupai:problem:rate``) before it passes a call on to the lab: too many calls
from one address in the minute (``Retry-After: 60``, until the minute ends: a lab workstation's seats share one
address, MCP and REST together), or too many of the member's calls to the lab (``Retry-After`` the seconds left).
Such a call never reached the lab, so it is sent again then, a write included. So is a call the gateway could not
connect for (its ``503`` with ``forwarded: false``, since 2026-12-02), and one this SDK could not open a connection
for (refused, no route, a name that does not resolve, the door's socket gone): nothing of it was sent.

A call that may be sent again whatever became of the first (``repeatable``: a read, the machine list, a session's
start, renewal and end, withdrawing a queue request) is also sent again after any ``429``, after a ``503`` that names
a ``Retry-After``, and when the way to the lab was down after the call may have left: the gateway's ``503``
(``unavailable``), a ``502``, ``503`` or ``504`` of a proxy on the way (a page that is neither the lab's nor the
gateway's, such as the workstation's door's), a connection that broke before the answer. A write is not: it may
have reached the instrument. The lab's own ``502``–``504`` (``DEVICE_ERROR``, ``DEVICE_OFFLINE``,
``DEVICE_TIMEOUT`` …) are the instrument's answers, and a call that timed out may still be running: both are raised
at once, as is every other refusal.

Each wait is the ``Retry-After`` the answer names (seconds or an HTTP date; at least ``MIN_S``), else 2 s doubling
with each try; never more than ``WAIT_MAX_S``. One call waits ``TOTAL_MAX_S`` in all at most, and the refusal is then
raised. Standard library only, as the rest of the Lab SDK.
"""

from __future__ import annotations

import email.utils
import errno
import http.client
import socket
from datetime import datetime, timezone
from typing import Any

WAIT_MAX_S = 60.0  # one wait at most, whatever Retry-After says
TOTAL_MAX_S = 300.0  # all the waits of one call at most
DEFAULT_S = 2.0  # the first wait when the answer names no Retry-After; it doubles with each try
MIN_S = 1.0  # never sooner (a Retry-After of 0 or a date already past)


def retry_after(value: str | None) -> float | None:
    """Seconds from a ``Retry-After`` header (seconds, or an HTTP date); None when there is none or it does not
    parse."""
    if value is None or not str(value).strip():
        return None
    value = str(value).strip()
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        when = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return max(0.0, (when - datetime.now(timezone.utc)).total_seconds())


def from_gateway(detail: dict[str, Any] | None) -> bool:
    """The refusal is the QuPai gateway's own problem document (``errors.from_response`` marks it ``source``
    ``gateway``): the gateway refused the call itself, at its door."""
    return isinstance(detail, dict) and detail.get("source") == "gateway"


# A connection that could not be opened: nothing of the call was sent.
_NOT_OPENED = (errno.ECONNREFUSED, errno.ENOENT, errno.ENETUNREACH, errno.EHOSTUNREACH, errno.ENETDOWN, errno.EHOSTDOWN)
# A connection that broke before the answer was in, or in the middle of it: the call may have left.
_BROKE = (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, http.client.IncompleteRead)


def never_opened(reason: object) -> bool:
    """The reason a connection failed says it was never opened (refused, the door's socket gone, no route, a name
    that does not resolve): nothing of the call was sent."""
    if isinstance(reason, socket.gaierror):
        return True
    return isinstance(reason, OSError) and not isinstance(reason, TimeoutError) and reason.errno in _NOT_OPENED


def broke(reason: object) -> bool:
    """The connection broke before the answer came (reset, aborted, closed by the other end): the call may have
    left. A timeout is not this: the call may still be running at the lab."""
    return isinstance(reason, _BROKE)


def not_sent(status: int, detail: dict[str, Any] | None) -> bool:
    """The refusal says the call never reached the lab: the gateway's own ``429`` (it refuses before it passes a call
    on), its ``503`` that says ``forwarded: false`` (it could not connect to the lab), or a connection this SDK could
    not open (``sent: false``)."""
    if not isinstance(detail, dict):
        return False
    if detail.get("sent") is False:
        return True
    return from_gateway(detail) and (status == 429 or (status == 503 and detail.get("forwarded") is False))


def way_down(status: int, code: str, detail: dict[str, Any] | None) -> bool:
    """The way to the lab was down for a moment, and the call may have reached it: the gateway's ``503`` (the lab
    did not answer it), a ``502``, ``503`` or ``504`` of a proxy on the way (a page that is neither the lab's nor the
    gateway's), or a connection that broke before the answer (``UNREACHABLE``, ``broke``). The lab's own answers
    (an InstruCore error code) are never this."""
    if code == "UNREACHABLE":
        return isinstance(detail, dict) and detail.get("broke") is True
    if status not in (502, 503, 504):
        return False
    if from_gateway(detail):
        return status == 503
    return code == f"HTTP_{status}"


def next_wait(status: int, header: str | None, *, repeatable: bool, not_forwarded: bool, tries: int,
              waited: float, way_down: bool = False) -> float | None:
    """How long to wait before sending the call again after an answer of ``status`` (0: none came) with
    ``Retry-After`` ``header``, or None to raise the refusal now. ``repeatable``: the call may be sent again whatever
    became of the first. ``not_forwarded``: the call never reached the lab (``not_sent``), so it is sent again
    whatever it is. ``way_down``: the way to the lab was down and the call may have reached it (``way_down``).
    ``tries``: the waits so far for this call, ``waited`` their seconds."""
    named = retry_after(header)
    if not_forwarded:
        pass
    elif status == 429 or way_down or (status == 503 and named is not None):
        if not repeatable:
            return None
    else:
        return None
    wait = named if named is not None else DEFAULT_S * 2 ** min(tries, 16)
    wait = min(max(wait, MIN_S), WAIT_MAX_S)
    if waited + wait > TOTAL_MAX_S + 1e-6:
        return None
    return wait


def span(seconds: float) -> str:
    """A time as a sentence says it: ``45 s``, ``4 min 10 s``, ``1 h 5 min``."""
    s = max(0, int(round(seconds)))
    if s < 60:
        return f"{s} s"
    if s < 3600:
        return f"{s // 60} min" + (f" {s % 60} s" if s % 60 else "")
    return f"{s // 3600} h" + (f" {s % 3600 // 60} min" if s % 3600 // 60 else "")


def notice(status: int, message: str, wait: float, what: str) -> str:
    """The one line a call says when it starts waiting: who refused, how long it waits, and what it asks again."""
    if status == 429:
        who = "rate-limited by the platform"
    elif status:
        who = f"the platform is unavailable for now ({status})"
    else:
        who = "the platform could not be reached"
    said = f": {message[:200]}" if message else ""
    return (f"{who}; waiting {span(wait)}, then asking again ({what}{said}). One call waits "
            f"{span(TOTAL_MAX_S)} at most")
