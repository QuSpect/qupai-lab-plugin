"""A redirect: the person's key stays at the address they named, and a call that changes something is never taken for
done, nor sent on as a question."""

from __future__ import annotations

import json
import os
import shutil
import socket
import tempfile
import threading
import urllib.request
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from socketserver import ThreadingMixIn, UnixStreamServer
from typing import Any

import pytest

from qupai_lab import Lab, LabError, direct
from qupai_lab.moku_forward import Forwarder

KEY = "qpk_person_secret_0123456789"


class Host:
    """An address that sends everything on to ``to``, or answers it."""

    def __init__(self, to: str = "", status: int = 302, unix: str = "") -> None:
        self.to, self.status, self.seen = to, status, []
        self.cut = 0  # how many answers stop in the middle
        self.fails = 0  # the status of every answer, where it is a refusal
        host = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_: Any) -> None:
                pass

            def answer(self) -> None:
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                host.seen.append((self.command, self.path, self.headers.get("Authorization")))
                away = host.to and not self.path.startswith("/here")
                body = b"" if away else json.dumps({"machines": [], "labs": []}).encode()
                self.send_response(host.status if away else host.fails or 200)
                if away:
                    self.send_header("Location", host.to + self.path)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body[: len(body) // 2] if host.cut > 0 else body)
                host.cut -= 1

            do_GET = do_POST = do_PUT = do_DELETE = answer  # noqa: N815

        if unix:
            class Door(ThreadingMixIn, UnixStreamServer):
                daemon_threads = True

                def get_request(self) -> Any:
                    return super().get_request()[0], ("door", 0)

            self.server: Any = Door(unix, Handler)
        else:
            self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def other() -> Iterator[Host]:
    host = Host()
    yield host
    host.close()


@pytest.fixture(params=[301, 302, 303, 307, 308])
def moved(other: Host, request: pytest.FixtureRequest) -> Iterator[Host]:
    host = Host(other.url.replace("127.0.0.1", "localhost"), request.param)
    yield host
    host.close()


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_a_labs_call_is_not_taken_to_another_host(moved: Host, other: Host, method: str) -> None:
    with pytest.raises(LabError) as e:
        Lab(moved.url, KEY, script_ref="").request(method, "/v1/machines", {} if method == "POST" else None)
    assert e.value.code == "MOVED" and "http://localhost:" in e.value.message and KEY not in str(e.value)
    assert len(moved.seen) == 1 and other.seen == []


def test_asking_which_labs_is_not_taken_to_another_host(moved: Host, other: Host, tmp_path: Path,
                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "credentials.json").write_text(json.dumps({"server": moved.url, "api_key": KEY}))
    monkeypatch.setenv(direct.CREDENTIALS_ENV, str(tmp_path / "credentials.json"))
    with pytest.raises(LabError) as e:
        direct.route("sim")
    assert e.value.code == "MOVED" and other.seen == []


def test_the_moku_packages_call_is_not_taken_to_another_host(moved: Host, other: Host) -> None:
    f = Forwarder(moved.url, {"Authorization": f"Bearer {KEY}"}, lambda *_: None)
    try:
        with urllib.request.urlopen(f"http://{f.address}/api/moku/name", timeout=10) as resp:
            said = json.loads(resp.read())
    finally:
        f.close()
    assert said["success"] is False and "MOVED" in json.dumps(said) and other.seen == []


@pytest.mark.parametrize("status", [301, 302, 303])
def test_on_the_same_host_a_question_is_followed_and_a_change_is_not(status: int) -> None:
    host = Host("/here", status)
    try:
        lab = Lab(host.url, KEY, script_ref="")
        assert lab.request("GET", "/v1/machines") == {"machines": [], "labs": []}
        host.seen.clear()
        with pytest.raises(LabError) as e:  # urllib would ask GET /here/… and call that the answer
            lab.request("POST", "/v1/instruments/a/write/x", {"args": {}})
        assert e.value.code == "MOVED" and [m for m, _, _ in host.seen] == ["POST"]
    finally:
        host.close()


@pytest.mark.parametrize("to", ["http://host:abc", "http://[broken"])
def test_a_redirect_to_no_address_is_said(to: str) -> None:
    host = Host(to)
    try:
        with pytest.raises(LabError) as e:
            Lab(host.url, KEY, script_ref="").request("GET", "/v1/machines")
        assert e.value.code == "MOVED"
    finally:
        host.close()


def test_nobody_knows_what_a_303_to_a_write_did() -> None:
    """By HTTP it means "done, the result is over there": "nothing was done" would have somebody do it twice."""
    host = Host("/here", 303)
    try:
        lab = Lab(host.url, KEY, script_ref="")
        with pytest.raises(LabError) as e:
            lab.request("POST", "/v1/instruments/a/write/x", {"args": {}})
        assert "is not known" in e.value.message and "nothing was done" not in e.value.message
        assert "/here/v1/instruments/a/write/x on the same address" in e.value.message
        assert lab.request("GET", "/v1/machines") == {"machines": [], "labs": []}  # a question is just asked there
    finally:
        host.close()


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_an_answer_that_breaks_off_is_a_lab_error(method: str) -> None:
    """A script got http.client's own error. A question is asked again; whether a write was done nobody knows."""
    host = Host()
    host.cut = 1
    try:
        lab = Lab(host.url, KEY, script_ref="")
        lab._sleep = lambda s: None
        if method == "GET":
            assert lab.request("GET", "/v1/machines") == {"machines": [], "labs": []}
            assert len(host.seen) == 2
        else:
            with pytest.raises(LabError) as e:
                lab.request("POST", "/v1/instruments/a/write/x", {"args": {}})
            assert e.value.code == "UNREACHABLE" and e.value.detail.get("broke") is True and len(host.seen) == 1
    finally:
        host.close()


def test_an_address_that_wants_https_is_said_as_that() -> None:
    said = direct.moved("http://q.example/v1/subsystem-tokens", 301, {"Location": "https://q.example/v1/subsystem-tokens"})
    assert "use https://q.example (for the platform: qupai login with it)" in said.message
    other = direct.moved("http://q.example/v1/x", 301, {"Location": "https://else.example/v1/x"})
    assert "your key was not sent there" in other.message


@pytest.mark.skipif(not hasattr(socket, "AF_UNIX"), reason="no Unix sockets on this system")
def test_through_a_door_a_redirect_is_no_answer() -> None:
    folder = tempfile.mkdtemp(prefix="qlab-", dir="/tmp" if os.path.isdir("/tmp") else None)  # a short path
    door = Host("http://elsewhere.example", unix=os.path.join(folder, "lab.sock"))
    try:
        with pytest.raises(LabError) as e:
            Lab("http://lab.example", KEY, script_ref="", unix_socket=os.path.join(folder, "lab.sock")).request(
                "POST", "/v1/instruments/a/write/x", {"args": {}})
        assert e.value.code == "MOVED" and len(door.seen) == 1
    finally:
        door.close()
        shutil.rmtree(folder, ignore_errors=True)
