"""``Lab.release`` and ``qupai-lab release``: ending your own session on a machine, one a killed or stuck script left
held, as the lab's MCP ``end_session`` does, through every way the SDK reaches a lab. Another's session is never
ended."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from conftest import lines
from fake_instrucore import FakeInstruCore
from test_direct import KEY, SIM, access, door_path, platform, root, sign_in, unix_only  # noqa: F401 (fixtures)

from qupai_lab import Lab, LabError, direct
from qupai_lab.cli import main, released_text

END = "/v1/machines/bench/sessions/end?session_id=s_left"  # the session seen, by its name


def _held_by(fake: FakeInstruCore, key: str, name: str = "Ada", client_id: str = "qupai:t:u", **more: Any) -> None:
    """``key``'s account holds the bench, as a script that was killed would have left it."""
    fake.sessions["bench"] = {"session_id": "s_left", "machine": "bench", "client_id": client_id, "client_name": name,
                              "purpose": "angle scan", "project": None, "started_at": "2026-12-04T05:25:19.000Z",
                              "expires_in_s": 900.0, "max_expires_in_s": 1500.0, **more}
    fake.holders["bench"] = key


def _lab(fake: FakeInstruCore, key: str = "qpk_test", **kw: Any) -> Lab:
    return Lab(fake.url, key, script_ref="", **kw)


def test_your_own_session_is_ended(fake: FakeInstruCore, capsys) -> None:
    _held_by(fake, "qpk_test")
    ended = _lab(fake).release("signal-bench")
    assert ended is not None and ended["session_id"] == "s_left" and ended["reason"] == "released"
    assert "bench" not in fake.sessions
    [end] = fake.calls("POST", END)
    assert end.body == {"reason": "qupai-lab release"}
    assert capsys.readouterr().err == ""


def test_the_reason_goes_into_the_labs_record(fake: FakeInstruCore) -> None:
    _held_by(fake, "qpk_test")
    _lab(fake).release("bench", reason="hold_run hung after SIGTERM")
    assert fake.calls("POST", END)[0].body == {"reason": "qupai-lab release: hold_run hung after SIGTERM"}
    _held_by(fake, "qpk_test")
    _lab(fake).release("bench", reason="x" * 300)
    assert len(fake.calls("POST", END)[1].body["reason"]) == 256


def test_a_free_machine_has_nothing_to_end(fake: FakeInstruCore, capsys) -> None:
    assert _lab(fake).release("signal-bench") is None
    assert capsys.readouterr().err == "qupai-lab: signal-bench is free: no session to end\n"
    assert fake.calls("POST", END) == []


def test_anothers_session_is_refused_and_left_alone(fake: FakeInstruCore) -> None:
    _held_by(fake, "qpk_wang", name="Wang", client_id="qupai:t:wang")
    with pytest.raises(LabError) as e:
        _lab(fake).release("signal-bench")
    assert e.value.code == "NOT_YOURS"
    assert e.value.message == ("signal-bench is held by Wang since 2026-12-04 05:25:19 UTC: not your session. Only its "
                               "holder ends it, or the lab's admin from the bench's page")
    assert e.value.detail["session"]["mine"] is False
    assert fake.calls("POST", END) == [] and fake.holders["bench"] == "qpk_wang"


def test_a_labs_admin_ends_only_their_own_session_here_too(fake: FakeInstruCore) -> None:
    """The lab would let its admin end another's session (``revoked``); the SDK never asks it to."""
    fake.admin_keys.add("qpk_test")
    _held_by(fake, "qpk_wang", name="Wang", client_id="qupai:t:wang")
    with pytest.raises(LabError, match="NOT_YOURS"):
        _lab(fake).release("signal-bench")
    assert fake.calls("POST", END) == []


def test_another_organizations_holder_is_not_named(fake: FakeInstruCore) -> None:
    fake.other_org = True
    _held_by(fake, "qpk_other", name="Mallory", client_id="other")
    with pytest.raises(LabError) as e:
        _lab(fake).release("signal-bench")
    assert e.value.message.startswith("signal-bench is held by someone outside your organization since 2026-12-04 ")
    assert "Mallory" not in e.value.message


def test_an_unknown_machine_names_the_machines_there(fake: FakeInstruCore) -> None:
    with pytest.raises(LabError) as e:
        _lab(fake).release("signal-bench-sim")  # a pool: a copy is what is held
    assert e.value.code == "NOT_FOUND"
    assert e.value.message.endswith("(machines here: signal-bench, signal-bench-sim-1, signal-bench-sim-2)")


def test_a_session_that_ends_before_it_is_asked_to_is_not_an_error(fake: FakeInstruCore, capsys) -> None:
    _held_by(fake, "qpk_test")
    fake.before[("POST", END)] = lambda: fake.sessions.pop("bench")  # its idle limit, say, just then
    assert _lab(fake).release("signal-bench") is None
    assert capsys.readouterr().err == "qupai-lab: the session on signal-bench had already ended\n"


def test_a_copys_session_is_put_back(fake: FakeInstruCore) -> None:
    lab = _lab(fake)
    lab.request("POST", "/v1/machines/signal_bench_sim/sessions", {"purpose": "rehearsal"})
    ended = lab.release("signal-bench-sim-1")
    assert ended is not None and ended["restores"] is True
    assert released_text("signal-bench-sim-1", ended) == (
        "Ended your session on signal-bench-sim-1 (held since 2026-11-21 10:00:00 UTC, purpose: rehearsal).\n"
        "The lab put its settings back and read them back: they match.")


def test_the_text_says_what_differs_and_a_runs_end() -> None:
    ended = {"started_at": "2026-12-04T05:25:19.000Z", "run": "run_01ab", "purpose": "", "restores": True,
             "restore": {"ok": False, "differences": [{"instrument": "a"}, {"instrument": "b"}], "errors": [{}]}}
    assert released_text("bench", ended) == (
        "Ended your session on bench (held since 2026-12-04 05:25:19 UTC, run run_01ab).\n"
        "The lab put its settings back, but 2 settings differ when read back and 1 step failed: look at the "
        "machine (qupai-lab describe) before the next run.\n"
        "It was run run_01ab's session: that run stops at its next call.")
    assert released_text("bench", {"restores": True, "restore": {"ok": False, "differences": [{}], "errors": []}}) \
        .splitlines()[1] == ("The lab put its settings back, but 1 setting differs when read back: look at the machine "
                             "(qupai-lab describe) before the next run.")
    assert released_text("bench", {"restores": False}) == (
        "Ended your session on bench.\nIts settings stay as they are; the lab records them.")


def test_a_scripts_record_has_the_end_not_the_looks(fake: FakeInstruCore, tmp_path: Path) -> None:
    _held_by(fake, "qpk_test")
    lab = _lab(fake, record=tmp_path / "calls.jsonl")
    lab.release("signal-bench")
    lab.close()  # a call that answered a dict is written at the next one or here
    assert [(x["method"], x["path"]) for x in lines(tmp_path / "calls.jsonl")] == [("POST", END)]


def test_the_command_ends_your_session(fake: FakeInstruCore, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    monkeypatch.setenv("QUPAI_LAB_URL", fake.url)
    monkeypatch.setenv("QUPAI_LAB_KEY", "qpk_test")
    _held_by(fake, "qpk_test")
    assert main(["release", "signal-bench", "--reason", "stuck"]) == 0
    assert capsys.readouterr().out == (
        "Ended your session on signal-bench (held since 2026-12-04 05:25:19 UTC, purpose: angle scan).\n"
        "Its settings stay as they are; the lab records them.\n")
    assert fake.calls("POST", END)[0].body == {"reason": "qupai-lab release: stuck"}


def test_the_command_on_a_free_machine_and_json(fake: FakeInstruCore, monkeypatch: pytest.MonkeyPatch,
                                                capsys) -> None:
    monkeypatch.setenv("QUPAI_LAB_URL", fake.url)
    monkeypatch.setenv("QUPAI_LAB_KEY", "qpk_test")
    assert main(["release", "signal-bench", "--json"]) == 0
    out = capsys.readouterr()
    assert json.loads(out.out) == {"machine": "signal-bench", "ended": False, "session": None}
    assert out.err == "qupai-lab: signal-bench is free: no session to end\n"
    _held_by(fake, "qpk_test")
    assert main(["release", "signal-bench", "--json"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got["ended"] is True and got["session"]["session_id"] == "s_left"


def test_the_command_refuses_anothers_session(fake: FakeInstruCore, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    monkeypatch.setenv("QUPAI_LAB_URL", fake.url)
    monkeypatch.setenv("QUPAI_LAB_KEY", "qpk_test")
    _held_by(fake, "qpk_wang", name="Wang", client_id="qupai:t:wang")
    assert main(["release", "signal-bench"]) == 1
    assert capsys.readouterr().err.startswith("qupai-lab: NOT_YOURS: signal-bench is held by Wang since ")
    assert fake.holders["bench"] == "qpk_wang"


def test_the_command_releases_on_a_direct_lab(platform: FakeInstruCore, tmp_path: Path,
                                              monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    sign_in(tmp_path, monkeypatch, root(platform))
    access(platform, [SIM])
    _held_by(platform, KEY)
    assert main(["release", "--lab", "sim", "bench"]) == 0
    assert capsys.readouterr().out.startswith("Ended your session on bench (")
    assert [s.full_path for s in platform.seen] == [
        "/v1/me/lab-access", "/rest/lab-sim/v1/machines/bench", "/rest/lab-sim/v1/machines/bench/reference",
        "/rest/lab-sim" + END]
    assert all(s.headers["Authorization"] == f"Bearer {KEY}" for s in platform.seen)


@unix_only
def test_on_a_workstation_release_goes_through_the_door(platform: FakeInstruCore, door_path: str, tmp_path: Path,
                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    platform.serve_unix(door_path)
    sign_in(tmp_path, monkeypatch, "https://qupai.example")  # an address nothing answers: only the door carries it
    monkeypatch.setenv(direct.SOCKET_ENV, door_path)
    access(platform, [{**SIM, "via": "workstation"}])
    _held_by(platform, KEY)
    lab = Lab.from_qupai("sim", runs=False)
    assert lab.release("signal-bench")["reason"] == "released"
    assert platform.seen[-1].full_path == "/rest/lab-sim" + END
    assert platform.seen[-1].headers["Host"] == "qupai.example"
