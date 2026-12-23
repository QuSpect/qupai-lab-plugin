"""An answer that breaks off in the middle: said as what is known of it, and never http.client's own error."""

from __future__ import annotations

import json
import socket
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import pytest
from test_moved import KEY, Host

from qupai_lab import Lab, LabError, direct
from qupai_lab.moku_forward import Forwarder


@pytest.fixture
def host() -> Iterator[Host]:
    h = Host()
    h.cut = 1000
    yield h
    h.close()


@pytest.mark.parametrize("status", [401, 404, 500])
@pytest.mark.parametrize("method", ["GET", "POST"])
def test_a_refusal_that_breaks_off_still_has_its_status(host: Host, status: int, method: str) -> None:
    host.fails = status
    with pytest.raises(LabError) as e:
        Lab(host.url, KEY, script_ref="").request(method, "/v1/instruments/a/write/x" if method == "POST" else "/v1/machines",
                                                  {"args": {}} if method == "POST" else None)
    assert (e.value.status, e.value.code) == (status, f"HTTP_{status}") and len(host.seen) == 1


def test_asking_which_labs_too(host: Host, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    host.fails = 401
    (tmp_path / "credentials.json").write_text(json.dumps({"server": host.url, "api_key": KEY}))
    monkeypatch.setenv(direct.CREDENTIALS_ENV, str(tmp_path / "credentials.json"))
    with pytest.raises(LabError) as e:
        direct.route("sim")
    assert e.value.status == 401 and "run qupai login" in e.value.message


def _package_calls(target: str, method: str) -> tuple[int, bytes]:
    f = Forwarder(target, {"Authorization": f"Bearer {KEY}"}, lambda *_: None)
    try:
        req = urllib.request.Request(f"http://{f.address}/api/moku/x", data=b"{}" if method == "POST" else None, method=method)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()
    finally:
        f.close()


@pytest.mark.parametrize("fails", [0, 500])
@pytest.mark.parametrize(("method", "words"), [("GET", "the Moku was not read"), ("POST", "may have been done at the Moku")])
def test_the_moku_package_hears_what_is_known(host: Host, method: str, words: str, fails: int, capfd: pytest.CaptureFixture[str]) -> None:
    """It saw "Remote end closed connection without response", and a traceback went to stderr."""
    host.fails = fails
    status, said = _package_calls(host.url, method)
    body = json.loads(said)
    assert status == 200 and body["success"] is False and body["code"] == "LAB_UNREACHABLE"
    assert words in body["messages"][0] and "nothing was sent" not in body["messages"][0]
    assert "Traceback" not in capfd.readouterr().err and len(host.seen) == 1


def test_the_moku_package_gets_the_status_of_a_refusal(host: Host) -> None:
    host.fails = 401
    assert _package_calls(host.url, "GET") == (401, b"")


def test_nothing_was_sent_where_nobody_listens() -> None:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    assert "nothing was sent to the Moku" in json.loads(_package_calls(f"http://127.0.0.1:{port}", "POST")[1])["messages"][0]
