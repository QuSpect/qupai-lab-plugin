"""Inside a live run (``QUPAI_LAB_RUN``, ``QUPAI_LAB_RUN_MACHINE``): the run's live machine is held through its
queue, any other live machine is not, and the run's points are ``QUPAI_METRIC`` lines."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest
from fake_instrucore import FakeInstruCore

from qupai_lab import Lab, LabError
from qupai_lab import lab as lab_module

RUN_KEY = "qrk_run_7"
# The fake's sessions start at 2026-11-21T10:00:00.000Z: the run's held_since, in seconds since the epoch.
SINCE = 1795255200.0
# The QuPai Runtime's rule (qupai_runtime/platform/jobs.py, metric_points): a line that starts with this marker and
# a JSON object; {"key": k, "value": v} is one point of k, a name of these characters, v a finite number.
MARKER = "QUPAI_METRIC "
METRIC_KEY = re.compile(r"^[A-Za-z0-9_./-]{1,100}$")


def points(out: str) -> list[tuple[str, float]]:
    found = []
    for line in out.splitlines():
        if not line.startswith(MARKER):
            continue
        record = json.loads(line[len(MARKER):])
        assert set(record) == {"key", "value"} and METRIC_KEY.match(record["key"])
        assert isinstance(record["value"], (int, float)) and not isinstance(record["value"], bool)
        found.append((record["key"], record["value"]))
    return found


def run_lab(fake: FakeInstruCore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, machine: str) -> Lab:
    monkeypatch.setenv("QUPAI_LAB_RUN", "job_7")
    monkeypatch.setenv("QUPAI_LAB_RUN_MACHINE", machine)
    fake.run_keys.add(RUN_KEY)
    lab = Lab(fake.url, RUN_KEY, record=tmp_path / "calls.jsonl", script_ref="experiments/x/run.py@abc1234")
    lab.poll_s = 0
    lab._sleep = lambda s: None
    return lab


def test_the_runs_live_machine_is_held_through_its_queue(
    fake: FakeInstruCore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    lab = run_lab(fake, tmp_path, monkeypatch, "signal-bench")
    fake.polls_until_offer, fake.start_position = 3, 3
    with lab.machine("signal-bench") as m:
        assert (m.id, m.public_id, m.kind, m.held) == ("bench", "signal-bench", "live", True)
        assert m.session["machine"] == "bench" and "bench" in fake.sessions
        assert m.role("dg822_pro_usb").write("set_waveform", channel=1, frequency_hz=1000) is None
    order = [(s.method, s.path) for s in fake.seen if s.method != "GET" or "session-requests" in s.path]
    assert order == [
        ("POST", "/v1/machines/signal-bench/sessions"),
        ("GET", "/v1/session-requests/q_0001"),
        ("GET", "/v1/session-requests/q_0001"),
        ("GET", "/v1/session-requests/q_0001"),
        ("POST", "/v1/machines/signal-bench/sessions"),  # within the offer: starts the session
        ("POST", "/v1/instruments/dg822_pro_usb/write/set_waveform"),
        ("POST", "/v1/machines/bench/sessions/end"),
    ]
    assert [s.body for s in fake.calls("POST", "/v1/machines/signal-bench/sessions")] == [
        {"purpose": "run job_7", "queue": True}] * 2  # no simulated flag
    assert fake.calls("POST", "/v1/machines/bench/sessions/end")[0].body == {
        "reason": "qupai-lab: the script's block ended"}
    assert fake.sessions == {} and not m.held
    out = capsys.readouterr()
    assert points(out.out) == [("queue_position", 3), ("queue_position", 2), ("queue_position", 1), ("held", 1),
                               ("held_since", SINCE), ("calls", 1), ("held", 0)]
    assert "queued for signal-bench at position 3; waiting for its turn" in out.err


def test_the_runs_machine_by_its_internal_id(fake: FakeInstruCore, tmp_path: Path,
                                             monkeypatch: pytest.MonkeyPatch) -> None:
    lab = run_lab(fake, tmp_path, monkeypatch, "bench")
    with lab.machine("signal-bench") as m:  # 201 at once: the machine is free and nobody waits
        assert m.held and m.id == "bench"
    assert len(fake.calls("POST", "/v1/machines/bench/sessions/end")) == 1


def test_a_run_that_took_its_members_own_session_leaves_it_held(
    fake: FakeInstruCore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    fake.taken = True
    lab = run_lab(fake, tmp_path, monkeypatch, "bench")
    with lab.machine("signal-bench") as m:
        assert m.held and m.taken
    assert fake.calls("POST", "/v1/machines/bench/sessions/end") == []
    assert "stays held" in capsys.readouterr().err
    # The lab is told that the run has finished with it, so the member's own script need not wait
    assert len(fake.calls("POST", "/v1/machines/bench/sessions/leave")) == 1


@pytest.mark.parametrize("status, code", [(404, "NOT_FOUND"), (405, "METHOD_NOT_ALLOWED"), (422, "INVALID_ARGS")])
def test_a_lab_that_knows_no_leaving_changes_nothing(
    fake: FakeInstruCore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, status: int, code: str
) -> None:
    fake.taken = True
    fake.respond("POST", "/v1/machines/bench/sessions/leave", status, {"error": {"code": code, "message": "no"}})
    lab = run_lab(fake, tmp_path, monkeypatch, "bench")
    slept: list[float] = []
    lab._sleep = slept.append
    with lab.machine("signal-bench") as m:
        assert m.taken
    assert not m.held and slept == []  # asked once, and the script ends as it would have
    assert len(fake.calls("POST", "/v1/machines/bench/sessions/leave")) == 1


@pytest.mark.parametrize("status", [429, 503])
def test_leaving_is_said_again_when_the_platform_was_busy(
    fake: FakeInstruCore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    fake.taken = True
    fake.respond("POST", "/v1/machines/bench/sessions/leave", status, {"error": {"code": "RATE", "message": "later"}},
                 headers={"Retry-After": "1"})
    lab = run_lab(fake, tmp_path, monkeypatch, "bench")
    slept: list[float] = []
    lab._sleep = slept.append
    with lab.machine("signal-bench"):
        pass
    assert slept and len(fake.calls("POST", "/v1/machines/bench/sessions/leave")) == 2


def test_the_projects_code_leaves_the_conversations_session_only_when_it_changed_something(
    fake: FakeInstruCore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lab = run_lab(fake, tmp_path, monkeypatch, "other-bench")
    fake.sessions["bench"] = fake._session("bench", "by hand", "someone")
    with lab.machine("signal-bench") as m:
        m.role("dg822_pro_usb").read("get_output", channel=1)
    assert fake.calls("POST", "/v1/machines/") == []
    monkeypatch.setattr(fake, "_not_holding", lambda *_: None)  # the holder allowed the change
    with lab.machine("signal-bench") as m:
        m.role("dg822_pro_usb").write("set_waveform", channel=1, frequency_hz=1000)
    assert [c.path for c in fake.calls("POST", "/v1/machines/")] == ["/v1/machines/bench/sessions/leave"]


def test_a_live_machine_that_is_not_the_runs_is_not_held(
    fake: FakeInstruCore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    lab = run_lab(fake, tmp_path, monkeypatch, "other-bench")
    with lab.machine("signal-bench") as m:
        assert (m.id, m.kind, m.held) == ("bench", "live", False)
        with pytest.raises(LabError) as e:
            m.role("dg822_pro_usb").write("set_waveform", channel=1, frequency_hz=1000)
    assert e.value.code == "APPROVAL_REQUIRED"
    assert fake.calls("POST", "/v1/machines/") == []  # neither a session nor its end
    assert points(capsys.readouterr().out) == [("calls", 1)]


def test_a_runs_session_is_released_when_the_block_raises(
    fake: FakeInstruCore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    lab = run_lab(fake, tmp_path, monkeypatch, "signal-bench")
    with pytest.raises(RuntimeError):
        with lab.machine("signal-bench"):
            raise RuntimeError("the script failed")
    end = fake.calls("POST", "/v1/machines/bench/sessions/end")
    assert [s.body["reason"] for s in end] == ["qupai-lab: the script's block raised"]
    assert fake.sessions == {}
    assert points(capsys.readouterr().out) == [("held", 1), ("held_since", SINCE), ("held", 0)]


def test_a_refused_run_session_is_passed_through(
    fake: FakeInstruCore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    lab = run_lab(fake, tmp_path, monkeypatch, "signal-bench")
    fake.run_keys.clear()  # the lab does not take this key as the run's
    with pytest.raises(LabError) as e:
        with lab.machine("signal-bench"):
            pytest.fail("the block must not run")
    assert e.value.code == "RUN_REQUIRED"
    assert points(capsys.readouterr().out) == []


def test_the_calls_point_is_said_at_most_every_few_seconds_and_at_the_end(
    fake: FakeInstruCore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    monkeypatch.setattr(lab_module, "CALLS_EVERY_S", 3600.0)
    lab = run_lab(fake, tmp_path, monkeypatch, "signal-bench")
    with lab.machine("signal-bench") as m:
        gen = m.role("dg822_pro_usb")
        for f in (100, 300, 1000, 3000):
            gen.write("set_waveform", channel=1, frequency_hz=f)
        gen.read("get_waveform", channel=1)
    assert points(capsys.readouterr().out) == [("held", 1), ("held_since", SINCE), ("calls", 1), ("calls", 5),
                                               ("held", 0)]


def test_outside_a_run_nothing_is_printed_on_stdout(lab: Lab, fake: FakeInstruCore, capsys) -> None:
    fake.polls_until_offer = 3
    with lab.machine("signal-bench-sim") as m:
        m.role("dg822_pro_usb").write("set_output", channel=1, on=True)
    assert capsys.readouterr().out == ""


def test_the_last_block_of_a_script_is_the_one_that_leaves(
    fake: FakeInstruCore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The lab knows a script's process and not its blocks: one that ends inside another would take it along."""
    fake.taken = True
    left = lambda: len(fake.calls("POST", "/v1/machines/bench/sessions/leave"))  # noqa: E731
    lab, other = (run_lab(fake, tmp_path / n, monkeypatch, "bench") for n in ("a", "b"))
    with lab.machine("signal-bench"):
        with other.machine("signal-bench"):
            pass
        assert left() == 0
    assert left() == 1
    with lab.machine("signal-bench"):
        pass
    assert left() == 2


def test_each_process_says_which_it_is(
    fake: FakeInstruCore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lab = run_lab(fake, tmp_path, monkeypatch, "bench")
    lab.request("GET", "/v1/machines")
    monkeypatch.setattr("os.getpid", lambda: 4242)  # a child that was forked
    lab.request("GET", "/v1/machines")
    first, second = (s.headers["User-Agent"] for s in fake.seen[-2:])
    said = re.compile(r"\bqupai-lab/\S+ \(process ([0-9a-z-]{4,64})\)")  # as InstruCore reads it (api/deps.py)
    assert said.search(first) and said.search(second) and first != second
    assert second.endswith("-1092)")


def test_a_write_that_failed_at_the_instrument_was_a_use(
    fake: FakeInstruCore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lab = run_lab(fake, tmp_path, monkeypatch, "other-bench")
    fake.sessions["bench"] = fake._session("bench", "by hand", "someone")
    monkeypatch.setattr(fake, "_not_holding", lambda *_: None)
    write = "/v1/instruments/dg822_pro_usb/write/set_waveform"
    left = lambda: len(fake.calls("POST", "/v1/machines/bench/sessions/leave"))  # noqa: E731
    for status, code, told in ((403, "APPROVAL_REQUIRED", 0), (502, "DEVICE_ERROR", 1)):
        fake.respond("POST", write, status, {"error": {"code": code, "message": "no"}})
        with lab.machine("signal-bench") as m:
            with pytest.raises(LabError):
                m.role("dg822_pro_usb").write("set_waveform", channel=1, frequency_hz=1000)
        assert left() == told


def test_a_child_forked_inside_a_block_works_in_that_block(
    fake: FakeInstruCore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The lab is told by the process that opened the block, and the child's calls are the block's: nothing of the child
    is left behind."""
    fake.taken = True
    lab = run_lab(fake, tmp_path, monkeypatch, "bench")
    with lab.machine("signal-bench") as m:
        gen = m.role("dg822_pro_usb")
        gen.write("set_waveform", channel=1, frequency_hz=1000)
        with monkeypatch.context() as child:
            child.setattr("os.getpid", lambda: 4242)
            gen.write("set_waveform", channel=1, frequency_hz=1000)
            # The child falls out of its parent's block: a copy of the block and of the count, as a fork makes them.
            count = {k: list(v) for k, v in lab_module._borrowed.items()}
            child.setattr(lab_module, "_borrowed", count)
            copy.copy(m)._give_back(True)
            assert count == {} and not fake.calls("POST", "/v1/machines/bench/sessions/leave")
            with lab.machine("signal-bench"):  # a block of the child's own: it says so itself
                pass
        child_left = fake.calls("POST", "/v1/machines/bench/sessions/leave")
        assert len(child_left) == 1 and child_left[0].headers["User-Agent"].endswith("-1092)")
    left = fake.calls("POST", "/v1/machines/bench/sessions/leave")
    writes = [s.headers["User-Agent"] for s in fake.calls("POST", "/v1/instruments/")]
    assert len(left) == 2 and left[1].headers["User-Agent"] == writes[0]  # the parent, as its block ends
    assert len(set(writes)) == 1 and not writes[0].endswith("-1092)")


@pytest.mark.parametrize("because, says", [
    ("in_use", "another script or run of yours is still using the session"),
    ("call_running", "a call of this script is still running there"),
    ("borrowed", "the session there now is one you hold yourself"),
])
def test_a_block_whose_session_goes_on_says_why_the_machine_stays_held(
    fake: FakeInstruCore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
    because: str, says: str
) -> None:
    lab = run_lab(fake, tmp_path, monkeypatch, "bench")
    with lab.machine("signal-bench") as m:
        fake.respond("POST", "/v1/machines/bench/sessions/end", 200,
                     {"left": True, "because": because, "session_id": "s_1"})
    assert not m.held and f"stays held: {says}" in capsys.readouterr().err
