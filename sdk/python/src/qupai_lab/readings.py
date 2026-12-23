"""A run's raw readings (``qupai-lab readings``): the records its lab PC sent to QuPai of the sessions the run held.

InstruCore writes down every call of a session with its full answer, values over 64 kB as files of their own, and sends
that record to QuPai when the session has ended (Lab runs, the service behind a lab's Runs page). A run's manifest
names its sessions, and a live run's record names the run, so a run's readings are found by the run's folder, by a live
run's id or by a session's id.

They are read with the person's own ``qupai`` sign-in (``direct.signin``) and nothing else: the platform gives this
program a short-lived token for the service, and the service gives each person what they may open in the browser too, a
member their own runs, an administrator of the lab's organization all. A project's key opens no record, so in a
project's sandbox this says where to look instead. Files that the script itself made, under ``data/raw`` for example,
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
SERVICE = "/lab-api"  # the service's address on the platform's own; another one is QUPAI_LAB_RUNS_URL
SERVICE_ENV = "QUPAI_LAB_RUNS_URL"
PAGE = "/lab/records"  # where a browser finds the same records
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

    def page(self, server: str) -> str:
        return f"{server}{PAGE}?{'&'.join(self.queries())}"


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
    """Lab runs, called as the signed-in person: a token of the platform's for five minutes, taken again when the
    service no longer takes it."""

    def __init__(self, server: str, key: str) -> None:
        self.server, self._key = server, key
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
                    to = urlsplit(e.headers.get("Location") or "").netloc or "another address"
                    raise LabError("MOVED", f"{url} leads to {to}, which your sign-in was not made for, so nothing was sent "
                                   "there; if the platform has a new address, run qupai login with it", status=e.code) from None
                refusal = from_response(e.code, e.read(), e.headers.get("Content-Type", ""))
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

    def open(self, path: str) -> Any:
        for again in (False, True):
            if not self._token:
                given = _json(self._open(self.server + TOKENS, self._key, {"audience": AUDIENCE}), self.server).get("token")
                if not isinstance(given, str) or not given:
                    raise _not_the_platform(self.server)
                self._token = given
            try:
                return self._open(self.url + path, self._token)
            except LabError as e:
                if e.status != 401 or again:
                    raise
                self._token = ""
        raise AssertionError  # not reached

    def get(self, path: str) -> dict[str, Any]:
        return _json(self.open(path), self.url)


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
    ``bytes``, ``sha256`` and, when QuPai lists it and the lab holds it, ``kept_at_lab``."""
    records: dict[str, dict[str, Any]] = {}
    withheld = 0
    for query in what.queries():
        try:
            answer = service.get(f"/v1/jobs/records?{query}")
        except LabError as e:
            if e.status == 404:
                raise LabError("NOT_OFFERED", "this platform cannot be asked for a run's records yet; look for the run in "
                               f"the lab's Runs: {service.server}/lab", status=404) from None
            raise
        withheld += int(answer.get("withheld") or 0)
        for job in answer["jobs"]:
            if job["id"] not in records:
                files = service.get(f"/v1/jobs/{quote(job['id'], safe='')}/files")["files"]
                records[job["id"]] = {"id": job["id"], "record": job.get("run_id") or job["id"], "device": job["device_id"],
                                      "label": job.get("label") or "", "started_at": job.get("started_at"), "files": files}
    return {"records": list(records.values()), "withheld": withheld}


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
            while chunk := resp.read(CHUNK):
                seen.update(chunk)
                out.write(chunk)
        if seen.hexdigest() != file["sha256"]:
            raise LabError("DAMAGED", f"{file['name']} did not arrive whole (its SHA-256 is not the record's); try again")
        part.replace(target)
    except http.client.HTTPException as e:
        raise LabError("DAMAGED", f"{file['name']} did not arrive whole (the connection broke off); try again") from e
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
    return f"{withheld} more: not yours to open (whoever made the run can, and an administrator of the organization)"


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
    if here:
        print(f"{len(here)} file{'s' if len(here) != 1 else ''}, {_size(sum(f['bytes'] for f in here))}. Get all: qupai-lab "
              f"readings {what} --get   Some: --get NAME … ('data/*' too)")


def _no_sign_in(e: LabError, what: Asked) -> LabError:
    """In a project's sandbox nobody is signed in: where the person finds the readings instead."""
    try:
        at = urlsplit(config.settings()[0])
    except LabError:
        return e
    page = what.page(f"{at.scheme}://{at.netloc}")
    return LabError(e.code, f"the readings are read with your own sign-in, and there is none here: open {page} in your "
                    "browser, or run qupai-lab readings on your own computer after qupai login", e.detail)


def main(what: str, get: list[str] | None, to: str | None, as_json: bool) -> int:
    """``qupai-lab readings``: lists a run's readings, or fetches them (``get``: names or patterns, all when empty)."""
    wanted = asked(what)
    try:
        server, key, _ = direct.signin()
    except LabError as e:
        raise _no_sign_in(e, wanted) from None
    service = Service(server, key)
    found = find(service, wanted)
    if not found["records"]:
        if found["withheld"]:
            raise LabError("FORBIDDEN", "the readings are in QuPai, and not yours to open: whoever made the run can, and an "
                           "administrator of the organization")
        raise LabError("NOT_HERE_YET", "QuPai has no readings of it, or you have no role at its lab. The lab's computer sends a "
                       "session's record when the session has ended; if it is offline, it sends it once it is back")
    if get is None:
        if as_json:
            print(json.dumps(found, ensure_ascii=False, indent=2))
        else:
            _show(found, what)
        return 0
    base = Path(to) if to else (wanted.folder / "data" / "raw" / "readings" if wanted.folder else Path("readings"))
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
