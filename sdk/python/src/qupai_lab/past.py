"""``qupai-lab runs``: a lab's past runs, as its Runs page lists them.

A run here is what a lab's computer reported when it had ended: a session somebody held on a bench, by hand, through
an agent or a script, or an hour's reads that no session covered. Listed are the runs the caller may open
(``readings.lab_runs``): a person's own, and everybody's for an administrator of the lab or of its organization; the code
in a lab's project gets the same of its own lab alone. ``qupai-lab readings <id>`` then has a run's calls and files.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode

from qupai_lab import readings
from qupai_lab.errors import LabError
from qupai_lab.lab import _parse_time

PAGE = 200  # the most rows the service gives at once
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def moment(given: str, *, end: bool = False) -> str:
    """A day (``2026-12-22``, in UTC: its start, or with ``end`` the next day's, so the day is in) or a time."""
    try:
        if _DAY.match(given):
            day = datetime.combine(date.fromisoformat(given), datetime.min.time(), timezone.utc)
            return (day + timedelta(days=1 if end else 0)).isoformat()
        when = _parse_time(given)
    except (ValueError, OverflowError):
        when = None
    if when is None:
        raise LabError("BAD_TIME", f"{given!r} is no day (2026-12-22) and no time (2026-12-22T14:30:00Z)")
    return when.isoformat()


def past(service: readings.Service, *, bench: str | None = None, person: str | None = None, since: str | None = None,
         until: str | None = None, limit: int = 20) -> tuple[list[dict[str, Any]], bool]:
    """The newest ``limit`` runs that match, the newest first, and whether there are more."""
    asked = {"machine": bench, "person": person, "since": moment(since) if since else None,
             "until": moment(until, end=True) if until else None}
    query = {k: v for k, v in asked.items() if v}
    rows: list[dict[str, Any]] = []
    cursor = None
    while True:
        more = {"cursor": cursor} if cursor else {}
        page = service.get(f"/v1/jobs?{urlencode({**query, **more, 'limit': min(limit - len(rows), PAGE)})}")
        jobs = page["jobs"]
        if bench and any("machine" not in j and j.get("program_kind") in ("session", "measurement") for j in jobs):
            raise LabError("NOT_OFFERED", "this platform cannot be asked for one bench's runs yet: ask without --bench")
        rows += jobs
        cursor = page.get("next_cursor")
        if not cursor or not jobs or len(rows) >= limit:
            return rows[:limit], bool(cursor)


def row(job: dict[str, Any]) -> dict[str, Any]:
    """One run as this command gives it."""
    began, ended = _parse_time(job.get("started_at")), _parse_time(job.get("finished_at"))
    return {
        "id": job["id"], "record": job.get("run_id"), "kind": job.get("program_kind"), "bench": job.get("machine"),
        "simulated": bool(job.get("simulated")), "purpose": job.get("label") or "",
        "person": job.get("owner_name") or job.get("gui_user") or "", "from": job.get("origin"),
        "started_at": job.get("started_at"), "seconds": round((ended - began).total_seconds(), 3) if began and ended else None,
        "status": job.get("status"), "scripts": job.get("scripts") or [], "files": job.get("file_count"),
    }


def _took(seconds: float | None) -> str:
    if seconds is None:
        return "-"
    if seconds < 60:
        return f"{seconds:.0f} s"
    return f"{seconds / 60:.0f} min" if seconds < 5400 else f"{seconds / 3600:.1f} h"


def _line(r: dict[str, Any]) -> tuple[str, ...]:
    began = _parse_time(r["started_at"])
    what = r["purpose"] if r["purpose"] and r["purpose"] != r["bench"] else str(r["kind"] or "-")
    if r["scripts"]:
        what += f"  [{', '.join(s['path'] for s in r['scripts'])}]"
    return (r["id"], began.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M") if began else "-", _took(r["seconds"]),
            f"{r['bench'] or '-'}{' (simulated)' if r['simulated'] else ''}", r["person"] or "-", str(r["status"]), what)


def main(bench: str | None, person: str | None, since: str | None, until: str | None, limit: int, as_json: bool) -> int:
    jobs, more = past(readings.lab_runs(), bench=bench, person=person, since=since, until=until, limit=limit)
    rows = [row(j) for j in jobs]
    if as_json:
        print(json.dumps({"runs": rows, "more": more}, ensure_ascii=False, indent=2))
        return 0
    if not rows:
        asked = bench or person or since or until
        print("No run matches." if asked else "No runs yet: a run is here once it has ended and the lab's computer has sent it.")
        return 0
    table = [("RUN", "BEGAN (UTC)", "TOOK", "BENCH", "PERSON", "ENDED", "WHAT"), *map(_line, rows)]
    widths = [max(len(t[i]) for t in table) for i in range(6)]
    for t in table:
        print("  ".join(cell.ljust(w) for cell, w in zip(t[:6], widths)) + "  " + t[6])
    print(("There are more: --limit N, or --until a day. " if more else "") + "A run's calls and files: qupai-lab readings RUN")
    return 0
