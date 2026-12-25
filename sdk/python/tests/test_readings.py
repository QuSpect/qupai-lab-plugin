"""``qupai-lab readings``: a run's raw readings, listed and fetched with the person's own sign-in."""

from __future__ import annotations

import hashlib
import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

import pytest
from qupai_lab import config, direct, readings
from qupai_lab.cli import main

KEY = "qpk_person_secret_0123456789"
PROJECT_KEY = "qpk_project_secret_0123456789"
RUN = "0193a1b2-0000-7000-8000-000000000001"
CALLS, TRACE = b'{"op": "read", "ok": true}\n', bytes(range(256)) * 9000


def entry(name: str, data: bytes, **more: Any) -> dict[str, Any]:
    return {"name": name, "role": "data", "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data),
            "media_type": "application/octet-stream", **more}


class Platform:
    """The platform's token door and Lab runs on one address."""

    def __init__(self) -> None:
        self.seen: list[tuple[str, str]] = []
        self.bytes = {"calls.jsonl": CALLS, "data/trace 1.bin": TRACE}
        self.files = [entry("calls.jsonl", CALLS), entry("data/trace 1.bin", TRACE), entry("data/video.bin", b"x", kept_at_lab=True)]
        self.records = {("run", RUN): (["job-1"], 0), ("session", "ses_1"): (["job-1"], 1), ("session", "ses_2"): (["job-1", "job-2"], 0)}
        self.tokens = 0
        self.redirect: tuple[int, str] | None = None
        self.record: str | None = None  # the record's own name, where it is not s-<job>
        self.token: dict[str, Any] | None = None  # the token door's answer, where it is not a token
        self.cut, self.page = "", False
        self.expire_after: int | None = None  # calls after which the first token is no longer taken
        self.deleted: list[dict[str, Any]] = []  # what stays of the runs asked for that were deleted
        self.jobs: list[dict[str, Any]] = []  # what the list of runs has, the newest first
        self.of_projects: int | str = 201  # how a project's key is answered: a token, or this status ("old": Lab runs refuses it)
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_: Any) -> None:
                pass

            def answer(self, status: int, body: bytes, kind: str = "application/json") -> None:
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def say(self, status: int, body: Any) -> None:
                self.answer(status, json.dumps(body).encode())

            def do_POST(self) -> None:
                asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.seen.append(("POST", self.path))
                if fake.redirect:
                    self.send_response(fake.redirect[0])
                    self.send_header("Location", fake.redirect[1])
                    self.send_header("Content-Length", "0")
                    return self.end_headers()
                if self.path == "/v1/lab-runs-tokens":
                    assert self.headers["Authorization"] == f"Bearer {PROJECT_KEY}" and asked == {}
                    if isinstance(fake.of_projects, int) and fake.of_projects != 201:
                        return self.say(fake.of_projects, {"type": "urn:qupai:problem:refused", "detail": "you hold no role on this lab"})
                else:
                    assert self.path == "/v1/subsystem-tokens" and self.headers["Authorization"] == f"Bearer {KEY}"
                    assert asked == {"audience": "qupai-neutral-atom-lab"}
                fake.tokens += 1
                self.say(201, {"token": f"t{fake.tokens}"} if fake.token is None else fake.token)

            def do_GET(self) -> None:
                fake.seen.append(("GET", self.path))
                if fake.expire_after is not None and self.headers["Authorization"] == "Bearer t1":
                    fake.expire_after -= 1
                    if fake.expire_after < 0:
                        return self.say(401, {"type": "urn:qupai:problem:unauthenticated", "detail": "expired"})
                if fake.page:
                    return self.answer(200, b"<!doctype html><title>QuPai</title>", "text/html")
                if fake.of_projects == "old":
                    return self.say(403, {"title": "the token lacks the nalab.member scope", "status": 403})
                at = urlsplit(self.path)
                if at.path == "/lab-api/v1/jobs":
                    asked = {k: v for k, (v,) in parse_qs(at.query).items()}
                    first, most = int(asked.get("cursor", 0)), int(asked["limit"])
                    found = [j for j in fake.jobs if asked.get("machine") in (None, j.get("machine"))]
                    left = first + most < len(found)
                    return self.say(200, {"jobs": found[first:first + most], "next_cursor": str(first + most) if left else None})
                assert at.path.startswith("/lab-api/v1/jobs/"), self.path
                rest = at.path.removeprefix("/lab-api/v1/jobs/")
                if rest == "records":
                    (kind, (value,)), = parse_qs(at.query).items()
                    ids, withheld = fake.records.get((kind, value), ([], 0))
                    return self.say(200, {"jobs": [{"id": i, "run_id": f"s-{i}" if fake.record is None else fake.record, "device_id": "bench-a", "label": "Trap depth",
                                                    "started_at": "2026-12-20T10:00:00Z"} for i in ids], "withheld": withheld, **({"deleted": fake.deleted} if fake.deleted else {})})
                if "/" not in rest:
                    one = [j for j in fake.jobs if j["id"] == rest]
                    return self.say(200, one[0]) if one else self.say(404, {"type": "urn:qupai:problem:not-found", "detail": "no job"})
                _, _, name = rest.partition("/files")
                if not name:
                    return self.say(200, {"files": fake.files})
                if fake.cut and unquote(name[1:]) == fake.cut:  # in chunks, and it stops
                    self.protocol_version = "HTTP/1.1"
                    self.send_response(200)
                    self.send_header("Transfer-Encoding", "chunked")
                    self.end_headers()
                    self.wfile.write(b"1388\r\n" + b"x" * 20)
                    self.wfile.flush()
                    self.close_connection = True
                    return
                self.answer(200, fake.bytes[unquote(name[1:])], "application/octet-stream")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def platform(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Platform]:
    fake = Platform()
    path = tmp_path / "credentials.json"
    path.write_text(json.dumps({"server": fake.url, "api_key": KEY}))
    monkeypatch.setenv(direct.CREDENTIALS_ENV, str(path))
    monkeypatch.delenv(readings.SERVICE_ENV, raising=False)
    monkeypatch.chdir(tmp_path)
    yield fake
    fake.server.shutdown()
    fake.server.server_close()


def folder(tmp_path: Path, run: str, machines: Any) -> Path:
    at = tmp_path / "experiments" / "trap" / "runs" / run
    at.mkdir(parents=True)
    (at / "manifest.json").write_text(json.dumps({"machines": machines}))
    return at


def test_the_readings_of_a_live_run_are_listed_first(platform: Platform, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["readings", RUN]) == 0
    out = capsys.readouterr().out
    assert "s-job-1  Trap depth  (bench-a, 2026-12-20T10:00:00Z)" in out
    assert "2.3 MB  sha256 " + hashlib.sha256(TRACE).hexdigest()[:16] in out
    assert "kept at the lab, on its computer, in the record's folder s-job-1" in out
    assert "2 files, 2.3 MB. Get all: qupai-lab readings " + RUN + " --get" in out
    assert not any("/files/" in path for _, path in platform.seen)  # nothing is fetched by a list
    assert main(["readings", RUN, "--json"]) == 0
    found = json.loads(capsys.readouterr().out)
    assert [f["name"] for f in found["records"][0]["files"]] == ["calls.jsonl", "data/trace 1.bin", "data/video.bin"]


def test_a_runs_folder_names_the_run_or_its_sessions(platform: Platform, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    live = folder(tmp_path, RUN, [])
    assert main(["readings", str(live)]) == 0
    direct_run = folder(tmp_path, "20261122-021116-a3f9", [{"session": "ses_1"}, {"session": "ses_2"}, {"session": None}, {"session": "ses_1"}])
    capsys.readouterr()
    assert main(["readings", str(direct_run / "manifest.json"), "--json"]) == 0
    found = json.loads(capsys.readouterr().out)
    assert [r["id"] for r in found["records"]] == ["job-1", "job-2"] and found["withheld"] == 1
    assert [p for _, p in platform.seen if "records?" in p] == [
        f"/lab-api/v1/jobs/records?run={RUN}", "/lab-api/v1/jobs/records?session=ses_1", "/lab-api/v1/jobs/records?session=ses_2"]


def test_they_are_fetched_checked_and_not_twice(platform: Platform, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run = folder(tmp_path, RUN, [])
    assert main(["readings", str(run), "--get"]) == 0
    at = run / "data" / "raw" / "readings" / "s-job-1"  # what a project does not commit
    assert (at / "calls.jsonl").read_bytes() == CALLS and (at / "data" / "trace 1.bin").read_bytes() == TRACE
    assert sorted(p.name for p in at.rglob("*") if p.is_file()) == ["calls.jsonl", "trace 1.bin"]
    assert "data/video.bin: kept at the lab" in capsys.readouterr().err
    before = len([p for _, p in platform.seen if "/files/" in p])
    (at / "calls.jsonl").write_bytes(b"changed")
    assert main(["readings", str(run), "--get"]) == 0
    assert len([p for _, p in platform.seen if "/files/" in p]) == before + 1  # only the one that differs
    assert (at / "calls.jsonl").read_bytes() == CALLS
    assert main(["readings", RUN, "--get", "data/*", "--to", str(tmp_path / "out")]) == 0
    assert [p.name for p in (tmp_path / "out" / "s-job-1").rglob("*") if p.is_file()] == ["trace 1.bin"]
    assert main(["readings", RUN, "--get", "nothing.csv"]) == 1
    assert "NO_SUCH_FILE" in capsys.readouterr().err


def test_a_file_that_did_not_arrive_whole_is_not_kept(platform: Platform, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    platform.bytes["calls.jsonl"] = CALLS[:-3]
    assert main(["readings", RUN, "--get"]) == 1
    assert "DAMAGED" in capsys.readouterr().err
    assert [p.name for p in (tmp_path / "readings").rglob("*") if p.is_file()] == ["trace 1.bin"]


@pytest.mark.parametrize("name", ["../key", "/etc/passwd", "data/../../key", "data\\key", "c:key", ""])
def test_no_file_is_written_outside_its_folder(platform: Platform, tmp_path: Path, name: str, capsys: pytest.CaptureFixture[str]) -> None:
    platform.files = [entry(name, CALLS)]
    assert main(["readings", RUN, "--get"]) == 1
    assert "BAD_NAME" in capsys.readouterr().err and not (tmp_path / "readings").exists()


def test_without_readings_it_says_which_of_the_two(platform: Platform, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    platform.records[("run", RUN)] = ([], 0)
    assert main(["readings", RUN]) == 1
    assert "NOT_HERE_YET" in capsys.readouterr().err
    platform.records[("run", RUN)] = ([], 2)
    assert main(["readings", RUN]) == 1
    assert "not yours to open" in capsys.readouterr().err
    assert main(["readings", str(folder(tmp_path, "20261122-021116-a3f9", [{"session": None}]))]) == 1
    assert "held no machine" in capsys.readouterr().err
    assert main(["readings", str(tmp_path)]) == 1
    assert "NOT_A_RUN" in capsys.readouterr().err


def test_a_token_that_has_ended_is_taken_again(platform: Platform) -> None:
    platform.expire_after = 2
    assert main(["readings", RUN, "--get"]) == 0
    assert platform.tokens == 2


@pytest.fixture
def sandbox(platform: Platform, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Platform:
    """A lab project's sandbox: nobody is signed in, and its .env has the lab's address and the project's key."""
    monkeypatch.setenv(direct.CREDENTIALS_ENV, str(tmp_path / "none.json"))
    monkeypatch.delenv(config.URL_ENV, raising=False)
    monkeypatch.delenv(config.KEY_ENV, raising=False)
    (tmp_path / ".env").write_text(f"{config.URL_ENV}={platform.url}/lab/lab-sim\n{config.KEY_ENV}={PROJECT_KEY}\n")
    return platform


def test_a_projects_sandbox_reads_with_the_projects_key(sandbox: Platform, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["readings", RUN, "--get", "calls.jsonl"]) == 0
    assert (tmp_path / "data" / "raw" / "readings" / "s-job-1" / "calls.jsonl").read_bytes() == CALLS  # what a project does not commit
    assert ("POST", "/v1/lab-runs-tokens") in sandbox.seen and ("POST", "/v1/subsystem-tokens") not in sandbox.seen
    assert PROJECT_KEY not in "".join(capsys.readouterr())


@pytest.mark.parametrize("answer", [404, "old"])
def test_a_platform_from_before_says_where_to_look(sandbox: Platform, answer: int | str, capsys: pytest.CaptureFixture[str]) -> None:
    sandbox.of_projects = answer
    assert main(["readings", RUN]) == 1
    err = capsys.readouterr().err
    assert "NOT_OFFERED" in err and f"open {sandbox.url}/lab in your browser" in err


def test_a_project_without_a_role_on_its_lab_is_told_so(sandbox: Platform, capsys: pytest.CaptureFixture[str]) -> None:
    sandbox.of_projects = 403
    assert main(["readings", RUN]) == 1
    assert "you hold no role on this lab" in capsys.readouterr().err


@pytest.mark.parametrize("url", ["http://192.0.2.7:7100", "https://qupai.example/rest/lab-sim", "https://qupai.example/lab/lab-sim/x"])
def test_another_address_than_a_projects_is_no_project(sandbox: Platform, monkeypatch: pytest.MonkeyPatch, url: str,
                                                       capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv(config.URL_ENV, url)
    assert main(["readings", RUN]) == 1
    assert "NOT_SIGNED_IN" in capsys.readouterr().err and sandbox.seen == []


def test_a_deleted_run_is_said_to_be_one(platform: Platform, capsys: pytest.CaptureFixture[str]) -> None:
    platform.deleted = [{"id": "job-9", "run_id": "s-9", "deleted_at": "2026-12-25T09:00:00Z", "deleted_by": "Grete"}]
    assert main(["readings", RUN]) == 0  # one of the run's two records
    assert "deleted from QuPai by an administrator of the lab: s-9 on 2026-12-25 by Grete" in capsys.readouterr().out
    platform.records = {}
    assert main(["readings", RUN]) == 1
    err = capsys.readouterr().err
    assert "DELETED" in err and "by Grete" in err and "NOT_HERE_YET" not in err


def test_an_older_platform_is_said(platform: Platform, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv(readings.SERVICE_ENV, platform.url + "/v1/me")  # answers nothing of the service's

    def not_there(self: Any, path: str) -> Any:
        from qupai_lab import LabError
        raise LabError("NOT_FOUND", "no job records", status=404)

    monkeypatch.setattr(readings.Service, "get", not_there)
    assert main(["readings", RUN]) == 1
    assert "NOT_OFFERED" in capsys.readouterr().err


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
def test_no_key_goes_to_another_host(platform: Platform, status: int, capsys: pytest.CaptureFixture[str]) -> None:
    """urllib takes ``Authorization`` along to wherever an answer sends it, and the key is the person's whole account."""
    other = Platform()
    elsewhere = other.url.replace("127.0.0.1", "localhost")
    platform.redirect = (status, elsewhere + "/taken")
    try:
        assert main(["readings", RUN]) == 1
        assert other.seen == []
        err = capsys.readouterr().err
        assert "MOVED" in err and elsewhere.removeprefix("http://") in err and KEY not in err
    finally:
        other.server.shutdown()
        other.server.server_close()


@pytest.mark.parametrize(("old", "new", "follows"), [
    ("https://q.example/a", "https://q.example/b", True), ("http://q.example/a", "https://q.example/a", True),
    ("https://q.example/a", "http://q.example/a", False), ("http://q.example/a", "https://q.example:8443/a", False),
    ("http://q.example:8100/a", "http://q.example:8101/a", False), ("https://q.example/a", "https://q.example:8443/a", False),
    ("https://q.example/a", "https://q.example.evil/a", False), ("https://q.example/a", "https://evil/q.example", False)])
def test_where_a_key_may_follow(old: str, new: str, follows: bool) -> None:
    import urllib.request
    asked = urllib.request.Request(old, headers={"Authorization": "Bearer x"})
    assert (direct._SameHost().redirect_request(asked, None, 302, "Found", {}, new) is not None) == follows


@pytest.mark.parametrize("record", ["../../outside", "/tmp/outside", "..", ""])
def test_no_record_is_written_outside_the_folder(platform: Platform, tmp_path: Path, record: str,
                                                 capsys: pytest.CaptureFixture[str]) -> None:
    platform.record = record
    deep = tmp_path / "a" / "b"
    before = {p for p in tmp_path.rglob("*")}
    assert main(["readings", RUN, "--get", "--to", str(deep)]) == (1 if record else 0)  # without a name: the job's id
    if record:
        assert "BAD_NAME" in capsys.readouterr().err and {p for p in tmp_path.rglob("*")} == before
    else:
        assert (deep / "job-1" / "calls.jsonl").is_file()


def test_a_connection_that_breaks_off_is_said_and_the_next_file_is_fetched(platform: Platform, tmp_path: Path,
                                                                           capsys: pytest.CaptureFixture[str]) -> None:
    platform.cut = "calls.jsonl"
    assert main(["readings", RUN, "--get"]) == 1
    err = capsys.readouterr().err
    assert "DAMAGED" in err and "Traceback" not in err
    assert [p.name for p in (tmp_path / "readings").rglob("*") if p.is_file()] == ["trace 1.bin"]


def test_a_connection_that_is_reset_is_not_the_disks_fault(platform: Platform, monkeypatch: pytest.MonkeyPatch,
                                                           capsys: pytest.CaptureFixture[str]) -> None:
    class Reset:
        def __enter__(self) -> Reset:
            return self

        def __exit__(self, *_: Any) -> None:
            pass

        def read(self, _: int) -> bytes:
            raise ConnectionResetError(54, "Connection reset by peer")

    whole = readings.Service.open
    monkeypatch.setattr(readings.Service, "open", lambda self, path: Reset() if "/files/" in path else whole(self, path))
    assert main(["readings", RUN, "--get", "calls.jsonl"]) == 1
    err = capsys.readouterr().err
    assert "DAMAGED" in err and "NOT_WRITTEN" not in err


def test_a_page_instead_of_an_answer_is_said(platform: Platform, capsys: pytest.CaptureFixture[str]) -> None:
    platform.page = True
    assert main(["readings", RUN]) == 1
    assert "NOT_THE_PLATFORM" in capsys.readouterr().err


def test_an_answer_without_a_token_is_said(platform: Platform, capsys: pytest.CaptureFixture[str]) -> None:
    platform.token = {}
    assert main(["readings", RUN]) == 1
    assert "NOT_THE_PLATFORM" in capsys.readouterr().err and len(platform.seen) == 1


@pytest.mark.parametrize("what", ["experiments/trap/runs/20261122-021116-a3f8", "manifest.json", "runs/x/manifest.json", "C:\\runs\\x"])
def test_a_mistyped_folder_is_no_session(platform: Platform, what: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["readings", what]) == 1
    assert "there is no folder" in capsys.readouterr().err and platform.seen == []


def test_a_file_where_the_folder_should_be_is_said(platform: Platform, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "taken").write_text("mine")
    assert main(["readings", RUN, "--get", "--to", str(tmp_path / "taken")]) == 1
    assert "NOT_WRITTEN" in capsys.readouterr().err and (tmp_path / "taken").read_text() == "mine"


def test_fetching_says_what_was_withheld_too(platform: Platform, capsys: pytest.CaptureFixture[str]) -> None:
    platform.records[("run", RUN)] = (["job-1"], 2)
    assert main(["readings", RUN, "--get", "calls.jsonl"]) == 0
    assert "2 more: not yours to open" in capsys.readouterr().err


@pytest.mark.parametrize("name", ["data/NUL", "aux.txt", "COM1.csv", "data/ends.", "ends ", "what?.csv", 'a"b'])
def test_windows_own_names_are_refused_there(platform: Platform, name: str, monkeypatch: pytest.MonkeyPatch,
                                             capsys: pytest.CaptureFixture[str]) -> None:
    platform.files, platform.bytes = [entry(name, CALLS)], {name: CALLS}
    monkeypatch.setattr(readings, "WINDOWS", True)
    assert main(["readings", RUN, "--get"]) == 1 and "BAD_NAME" in capsys.readouterr().err
    monkeypatch.setattr(readings, "WINDOWS", False)
    assert main(["readings", RUN, "--get"]) == 0


@pytest.mark.parametrize(("first", "second"), [("A.json", "a.json"), ("caf\u00e9.csv", "cafe\u0301.csv")])
def test_two_names_that_are_one_file_here_do_not_replace_each_other(platform: Platform, tmp_path: Path, first: str, second: str,
                                                                    capsys: pytest.CaptureFixture[str]) -> None:
    platform.files, platform.bytes = [entry(first, b"1"), entry(second, b"2")], {first: b"1", second: b"2"}
    (tmp_path / first).write_bytes(b"")
    one = (tmp_path / second).exists()  # whether this disk tells them apart
    assert main(["readings", RUN, "--get"]) == (1 if one else 0)
    assert (tmp_path / "readings" / "s-job-1" / first).read_bytes() == b"1"
    assert ("for one file" in capsys.readouterr().err) == one
