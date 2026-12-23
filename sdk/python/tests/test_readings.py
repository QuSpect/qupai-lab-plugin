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
        self.expire_after: int | None = None  # calls after which the first token is no longer taken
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
                assert self.headers["Authorization"] == f"Bearer {KEY}" and asked == {"audience": "qupai-neutral-atom-lab"}
                fake.tokens += 1
                self.say(201, {"token": f"t{fake.tokens}"})

            def do_GET(self) -> None:
                fake.seen.append(("GET", self.path))
                if fake.expire_after is not None and self.headers["Authorization"] == "Bearer t1":
                    fake.expire_after -= 1
                    if fake.expire_after < 0:
                        return self.say(401, {"type": "urn:qupai:problem:unauthenticated", "detail": "expired"})
                at = urlsplit(self.path)
                assert at.path.startswith("/lab-api/v1/jobs/"), self.path
                rest = at.path.removeprefix("/lab-api/v1/jobs/")
                if rest == "records":
                    (kind, (value,)), = parse_qs(at.query).items()
                    ids, withheld = fake.records.get((kind, value), ([], 0))
                    return self.say(200, {"jobs": [{"id": i, "run_id": f"s-{i}", "device_id": "bench-a", "label": "Trap depth",
                                                    "started_at": "2026-12-20T10:00:00Z"} for i in ids], "withheld": withheld})
                _, _, name = rest.partition("/files")
                if not name:
                    return self.say(200, {"files": fake.files})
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


def test_a_projects_sandbox_is_told_where_to_look(platform: Platform, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                  capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv(direct.CREDENTIALS_ENV, str(tmp_path / "none.json"))
    monkeypatch.setenv(config.URL_ENV, "https://qupai.example/rest/lab-sim")
    monkeypatch.setenv(config.KEY_ENV, "qpk_project_secret")
    assert main(["readings", RUN, "--get"]) == 1
    err = capsys.readouterr().err
    assert f"open https://qupai.example/lab/records?run={RUN} in your browser" in err and "qpk_" not in err
    assert platform.seen == []  # the project's key asks for nothing


def test_an_older_platform_is_said(platform: Platform, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv(readings.SERVICE_ENV, platform.url + "/v1/me")  # answers nothing of the service's

    def not_there(self: Any, path: str) -> Any:
        from qupai_lab import LabError
        raise LabError("NOT_FOUND", "no job records", status=404)

    monkeypatch.setattr(readings.Service, "get", not_there)
    assert main(["readings", RUN]) == 1
    assert "NOT_OFFERED" in capsys.readouterr().err
