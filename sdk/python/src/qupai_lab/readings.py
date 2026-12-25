"""A run's raw readings (``qupai-lab readings``): the records its lab PC sent to QuPai of the sessions the run held.

InstruCore writes down every call of a session with its full answer, values over 64 kB as files of their own, and sends
that record to QuPai when the session has ended (Lab runs, the service behind a lab's Runs page). A run's manifest
names its sessions, and a live run's record names the run, so a run's readings are found by the run's folder, by a live
run's id or by a session's id.

They are read with the person's own ``qupai`` sign-in (``direct.signin``) or, in the sandbox of a QuPai lab project,
with that project's key (``project``): the platform gives this program a short-lived token for the service, and the
service gives each person what they may open in the browser too, a member their own runs, an administrator of the lab or
of its organization all. A project's key opens the same runs of its own lab alone. Files that the script itself made, under ``data/raw`` for example,
are not in a record. Standard library only.
"""

from __future__ import annotations

import fnmatch
import hashlib
import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode, urlsplit

from qupai_lab import __version__, config, direct, pace
from qupai_lab.errors import LabError, from_response
from qupai_lab.runs import MANIFEST

AUDIENCE = "qupai-neutral-atom-lab"
TOKENS = "/v1/subsystem-tokens"
PROJECT_TOKENS = "/v1/lab-runs-tokens"  # the same for the code in a lab's project, which sends the project's key
SERVICE = "/lab-api"  # the service's address on the platform's own; another one is QUPAI_LAB_RUNS_URL
SERVICE_ENV = "QUPAI_LAB_RUNS_URL"
TIMEOUT_S = 60.0
CHUNK = 1 << 20
_LIVE_RUN = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_sleep: Callable[[float], None] = time.sleep  # tests give their own


class Asked:
    """What readings are asked for: a live run (``run``), or sessions; and the run's folder, when it was given."""

    def __init__(self, run: str | None = None, sessions: Iterable[str] = (), folder: Path | None = None) -> None:
        self.run, self.sessions, self.folder = run, list(dict.fromkeys(sessions)), folder

    def queries(self) -> list[str]:
        return [urlencode({"run": self.run})] if self.run else [urlencode({"session": s}) for s in self.sessions]


def asked(what: str) -> Asked:
    """``what`` is a run's folder (or its ``manifest.json``), a live run's id, or a session's id at the lab."""
    path = Path(what)
    folder = path.parent if path.name == MANIFEST else path
    if (folder / MANIFEST).is_file():
        folder = folder.resolve()
        if _LIVE_RUN.match(folder.name):
            return Asked(run=folder.name, folder=folder)
        try:
            machines = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))["machines"]
            sessions = [m["session"] for m in machines if m.get("session")]
        except (OSError, ValueError, LookupError, TypeError, AttributeError) as e:
            raise LabError("NOT_READABLE", f"{folder / MANIFEST} could not be read as a run's manifest: {e}") from None
        if not sessions:
            raise LabError("NO_READINGS", f"the run in {folder} held no machine, so there are no readings of it")
        return Asked(sessions=sessions, folder=folder)
    if not path.exists() and (path.name == MANIFEST or re.search(r"[\\/]", what)):
        raise LabError("NOT_A_RUN", f"there is no folder {folder}")
    if path.is_dir():
        raise LabError("NOT_A_RUN", f"{what} is no run's folder: it has no {MANIFEST} (a run's is "
                       "experiments/<name>/runs/<id>)")
    return Asked(run=what) if _LIVE_RUN.match(what) else Asked(sessions=[what])


class Service:
    """Lab runs, called as the signed-in person or, with ``of_project``, as the code of their project of a lab: a token of
    the platform's for five minutes, taken again when the service no longer takes it."""

    def __init__(self, server: str, key: str, *, of_project: bool = False) -> None:
        self.server, self._key, self.of_project = server, key, of_project
        self.url = os.environ.get(SERVICE_ENV, "").strip().rstrip("/") or server + SERVICE
        self._token = ""
        self._send = direct.careful_opener()

    def _open(self, url: str, token: str, body: Any = None) -> Any:
        data = None if body is None else json.dumps(body).encode()
        headers = {"Authorization": f"Bearer {token}", "User-Agent": f"qupai-lab/{__version__}",
                   **({} if data is None else {"Content-Type": "application/json"})}
        tries, waited = 0, 0.0
        while True:
            try:
                return self._send(urllib.request.Request(url, data=data, headers=headers), timeout=TIMEOUT_S)
            except urllib.error.HTTPError as e:
                if 300 <= e.code < 400:
                    raise direct.moved(url, e.code, e.headers, "GET" if data is None else "POST") from None
                refusal = from_response(e.code, direct.error_body(e), e.headers.get("Content-Type", ""))
                wait = pace.next_wait(e.code, e.headers.get("Retry-After"), repeatable=True, not_forwarded=False,
                                      tries=tries, waited=waited, way_down=pace.way_down(e.code, refusal.code, refusal.detail))
                if wait is None:
                    raise refusal from None
                if tries == 0:
                    print(f"qupai-lab: {pace.notice(e.code, refusal.message, wait, 'the readings')}", file=sys.stderr, flush=True)
            except (OSError, http.client.HTTPException) as e:  # URLError is an OSError
                raise LabError("UNREACHABLE", f"{url} is unreachable: {getattr(e, 'reason', e)}") from e
            _sleep(wait)
            tries, waited = tries + 1, waited + wait

    def _given(self) -> str:
        asked = (PROJECT_TOKENS, {}) if self.of_project else (TOKENS, {"audience": AUDIENCE})
        try:
            given = _json(self._open(self.server + asked[0], self._key, asked[1]), self.server).get("token")
        except LabError as e:
            if self.of_project and e.status == 404:
                raise self._not_yet() from None
            raise
        if not isinstance(given, str) or not given:
            raise _not_the_platform(self.server)
        return given

    def _not_yet(self) -> LabError:
        return LabError("NOT_OFFERED", "this platform does not let a project's code read past runs yet: open "
                        f"{self.server}/lab in your browser, or run qupai-lab on your own computer after qupai login")

    def open(self, path: str) -> Any:
        for again in (False, True):
            self._token = self._token or self._given()
            try:
                return self._open(self.url + path, self._token)
            except LabError as e:
                if self.of_project and e.status == 403:  # Lab runs from before it took a project's token
                    raise self._not_yet() from None
                if e.status != 401 or again:
                    raise
                self._token = ""
        raise AssertionError  # not reached

    def get(self, path: str) -> dict[str, Any]:
        return _json(self.open(path), self.url)


_PROJECT_LAB = re.compile(r"^(https?://.+)/lab/[A-Za-z0-9._-]+$")


def project() -> Service | None:
    """Lab runs for the code in a QuPai lab project: ``QUPAI_LAB_URL`` is the platform's ``/lab/<lab>`` there, and
    ``QUPAI_LAB_KEY`` the project's key. None anywhere else, a lab PC's own address included."""
    try:
        url, key = config.settings()
    except LabError:
        return None
    at = _PROJECT_LAB.match(url.rstrip("/"))
    return Service(at[1], key, of_project=True) if at and key.startswith("qpk_") else None


def lab_runs() -> Service:
    """Lab runs, as whoever is here: the person whose ``qupai`` sign-in this computer has, else the lab's project."""
    try:
        server, key, _ = direct.signin()
    except LabError:
        found = project()
        if found is None:
            raise
        return found
    return Service(server, key)


def _json(resp: Any, where: str) -> dict[str, Any]:
    """An answer's JSON object. A page, or an answer that broke off, is said as what it is."""
    try:
        with resp:
            data = json.loads(resp.read())
    except (OSError, http.client.HTTPException) as e:
        raise LabError("UNREACHABLE", f"the answer of {where} broke off ({type(e).__name__}); try again") from e
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise _not_the_platform(where)
    return data


def _not_the_platform(where: str) -> LabError:
    return LabError("NOT_THE_PLATFORM", f"{where} answered with something else than the platform does: is the address in your "
                    "sign-in right?")


def find(service: Service, what: Asked) -> dict[str, Any]:
    """``{records: [{id, record, device, label, started_at, files}], withheld}``: each file with its ``name``,
    ``bytes``, ``sha256`` and, when QuPai lists it and the lab holds it, ``kept_at_lab``. ``deleted`` beside them when an
    administrator of the lab deleted some: who did and when."""
    records: dict[str, dict[str, Any]] = {}
    withheld = 0
    deleted: list[dict[str, Any]] = []

    def add(job: dict[str, Any]) -> None:
        if job["id"] not in records:
            files = service.get(f"/v1/jobs/{quote(job['id'], safe='')}/files")["files"]
            records[job["id"]] = {"id": job["id"], "record": job.get("run_id") or job["id"], "device": job["device_id"],
                                  "label": job.get("label") or "", "started_at": job.get("started_at"), "files": files}

    for query in what.queries():
        try:
            answer = service.get(f"/v1/jobs/records?{query}")
        except LabError as e:
            if e.status == 404:
                raise LabError("NOT_OFFERED", "this platform cannot be asked for a run's records yet; look for the run in "
                               f"the lab's Runs: {service.server}/lab", status=404) from None
            raise
        withheld += int(answer.get("withheld") or 0)
        deleted += answer.get("deleted") or []
        for job in answer["jobs"]:
            add(job)
    if what.run and not what.folder and not records and not withheld and not deleted:  # an id of `qupai-lab runs`, which looks the same
        try:
            add(service.get(f"/v1/jobs/{quote(what.run, safe='')}"))
        except LabError as e:
            if e.status != 404:
                raise
    return {"records": list(records.values()), "withheld": withheld, **({"deleted": deleted} if deleted else {})}


# What Windows keeps for itself, or changes, in a file's name.
_WINDOWS_KEEPS = re.compile(r"^(con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³])(\..*)?$|[<>:\"|?*\x00-\x1f]|[. ]$", re.IGNORECASE)
WINDOWS = sys.platform == "win32"


def _inside(folder: Path, name: str) -> Path:
    """``name`` in ``folder``: a record's file names are relative paths, and one that is not is not written, nor one that
    Windows would write somewhere else."""
    parts = name.split("/")
    if name.startswith("/") or "\\" in name or ":" in name or any(p in ("", ".", "..") for p in parts):
        raise LabError("BAD_NAME", f"the record gives the name {name!r}, which is no path inside its folder; it is not written")
    if WINDOWS and any(_WINDOWS_KEEPS.search(p) for p in parts):
        raise LabError("BAD_NAME", f"Windows cannot write a file named {name!r}; fetch it on another computer")
    return folder.joinpath(*parts)


def _sha256(path: Path) -> str:
    seen = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(CHUNK):
            seen.update(chunk)
    return seen.hexdigest()


def _chunks(resp: Any, name: str) -> Iterable[bytes]:
    try:
        while chunk := resp.read(CHUNK):
            yield chunk
    except (OSError, http.client.HTTPException) as e:  # the connection's, not the disk's
        raise LabError("DAMAGED", f"{name} did not arrive whole (the connection broke off); try again") from e


def fetch(service: Service, record: dict[str, Any], file: dict[str, Any], to: Path) -> tuple[Path, bool]:
    """Writes one file of a record under ``to``, once its bytes have the SHA-256 the record says; False beside the path
    when it was there already."""
    target = _inside(to, file["name"])
    if target.is_file() and target.stat().st_size == file["bytes"] and _sha256(target) == file["sha256"]:
        return target, False
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise LabError("NOT_WRITTEN", f"{file['name']}: {e}") from e
    part = target.with_name(target.name + ".part")
    seen = hashlib.sha256()
    path = "/".join(quote(p, safe="") for p in file["name"].split("/"))
    try:
        with service.open(f"/v1/jobs/{quote(record['id'], safe='')}/files/{path}") as resp, part.open("wb") as out:
            for chunk in _chunks(resp, file["name"]):
                seen.update(chunk)
                out.write(chunk)
        if seen.hexdigest() != file["sha256"]:
            raise LabError("DAMAGED", f"{file['name']} did not arrive whole (its SHA-256 is not the record's); try again")
        part.replace(target)
    except OSError as e:
        raise LabError("NOT_WRITTEN", f"{file['name']}: {e}") from e
    finally:
        part.unlink(missing_ok=True)
    return target, True


def _on_disk(path: Path) -> tuple[int, int] | None:
    """Which file this is to the disk, whatever its name is written like; None when there is none."""
    try:
        at = path.stat()
    except OSError:
        return None
    return at.st_dev, at.st_ino


def _size(n: int) -> str:
    size = float(n)
    for unit in ("B", "kB", "MB"):
        if size < 1000:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1000
    return f"{size:.1f} GB"


def _at_the_lab(record: dict[str, Any]) -> str:
    return f"kept at the lab, on its computer, in the record's folder {record['record']}"


def _others(withheld: int) -> str:
    return f"{withheld} more: not yours to open (whoever made the run can, and an administrator of the lab)"


def _deleted(lines: list[dict[str, Any]]) -> str:
    said = "; ".join(f"{d.get('run_id')} on {str(d.get('deleted_at'))[:10]} by {d.get('deleted_by')}" for d in lines)
    return f"deleted from QuPai by an administrator of the lab: {said}. The lab's own computer still has it"


def _show(found: dict[str, Any], what: str) -> None:
    here = [f for r in found["records"] for f in r["files"] if not f.get("kept_at_lab")]
    for r in found["records"]:
        print(f"{r['record']}  {r['label']}  ({r['device']}, {r['started_at']})")
        width = max((len(f["name"]) for f in r["files"]), default=0)
        for f in r["files"]:
            where = f"  {_at_the_lab(r)}" if f.get("kept_at_lab") else ""
            print(f"  {f['name']:<{width}}  {_size(f['bytes']):>9}  sha256 {f['sha256'][:16]}{where}")
    if found["withheld"]:
        print(_others(found["withheld"]))
    if found.get("deleted"):
        print(_deleted(found["deleted"]))
    if here:
        print(f"{len(here)} file{'s' if len(here) != 1 else ''}, {_size(sum(f['bytes'] for f in here))}. Get all: qupai-lab "
              f"readings {what} --get   Some: --get NAME … ('data/*' too)")


def main(what: str, get: list[str] | None, to: str | None, as_json: bool) -> int:
    """``qupai-lab readings``: lists a run's readings, or fetches them (``get``: names or patterns, all when empty)."""
    wanted = asked(what)
    service = lab_runs()
    found = find(service, wanted)
    if not found["records"]:
        if found.get("deleted"):
            raise LabError("DELETED", _deleted(found["deleted"]), status=410)
        if found["withheld"]:
            raise LabError("FORBIDDEN", "the readings are in QuPai, and not yours to open: whoever made the run can, and an "
                           "administrator of the lab or of its organization")
        raise LabError("NOT_HERE_YET", "QuPai has no readings of it that you may open: it is another person's run, or it has "
                       "not arrived. The lab's computer sends a session's record when the session has ended; if it is "
                       "offline, it sends it once it is back")
    if get is None:
        if as_json:
            print(json.dumps(found, ensure_ascii=False, indent=2))
        else:
            _show(found, what)
        return 0
    raw = Path("data", "raw", "readings")  # what a lab's project does not commit, in any folder
    base = Path(to) if to else wanted.folder / raw if wanted.folder else raw if service.of_project else Path("readings")
    picked = [(r, f) for r in found["records"] for f in r["files"]
              if not get or any(fnmatch.fnmatchcase(f["name"], p) for p in get)]
    if not picked:
        raise LabError("NO_SUCH_FILE", f"no file of these readings is named {' or '.join(get)}; list them with qupai-lab "
                       f"readings {what}")
    if found["withheld"]:
        print(_others(found["withheld"]), file=sys.stderr)
    out, failed = [], 0
    written: dict[tuple[int, int] | None, str] = {}
    for r, f in picked:
        entry = {"record": r["record"], "name": f["name"], "bytes": f["bytes"], "sha256": f["sha256"]}
        if f.get("kept_at_lab"):
            entry["kept_at_lab"] = True
            print(f"{f['name']}: {_at_the_lab(r)}", file=sys.stderr)
        else:
            try:
                folder = _inside(base, str(r["record"]))
                # Two names that this disk takes for one (A.json and a.json): the second would take the first one's place.
                there = _on_disk(_inside(folder, f["name"]))
                if there is not None and there in written:
                    raise LabError("BAD_NAME", f"this disk takes {f['name']} and {written[there]} for one file; it is not written")
                path, new = fetch(service, r, f, folder)
                written[_on_disk(path)] = f["name"]
                entry["path"] = str(path)
                if not as_json:
                    print(f"{path}  {_size(f['bytes'])}{'' if new else '  (was here)'}")
            except LabError as e:
                failed += 1
                entry["error"] = str(e)
                print(f"qupai-lab: {f['name']}: {e}", file=sys.stderr)
        out.append(entry)
    if as_json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    return 1 if failed else 0
