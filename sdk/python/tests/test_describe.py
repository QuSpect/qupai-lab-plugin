"""``Lab.describe`` and ``qupai-lab describe``: a machine's or an instrument's reference, as the lab's MCP ``describe``
gives it, through every way the SDK reaches a lab."""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from fake_instrucore import FakeInstruCore
from test_direct import SIM, access, door_path, platform, root, sign_in, unix_only  # noqa: F401 (fixtures)

from qupai_lab import Lab, LabError, direct
from qupai_lab.cli import main
from qupai_lab.reference import machine_index, text

GEN = {
    "schema": "mhs-reference/0",
    "instrument": "dg822_pro_usb",
    "machine": {"id": "signal-bench", "internal_id": "bench", "kind": "live", "simulated": False, "role": "dg822_pro_usb"},
    "class": "function_generator@1",
    "driver": "rigol.dg822_pro",
    "simulated": False,
    "notes": "Two-channel generator. CH1 feeds the scope's CH1.\nCH2 is not wired and must stay off.",
    "facts": ["The scope input is 1 MΩ: an amplitude set for a 50 Ω load arrives doubled."],
    "capabilities": {"channels": 2, "max_frequency_hz": 25e6},
    "restorable": True,
    "measures": [{"op": "get_waveform", "origin": "standard", "doc": "The channel's waveform.\nMore lines.",
                  "args": {"channel": {"type": "integer"}},
                  "params_schema": {"type": "object"}, "returns_schema": {"type": "object"}}],
    "adjusts": [
        {"op": "set_waveform", "origin": "standard", "doc": "Sets a channel's waveform.",
         "args": {"channel": {"type": "integer"}, "shape": {"one_of": ["sine", "square"]},
                  "frequency_hz": {"type": "number", "unit": "Hz"}, "amplitude_v": {"type": "number", "unit": "Vpp"},
                  "offset_v": {"type": "number", "unit": "V", "default": 0.0}},
         "params_schema": {"type": "object"}, "returns_schema": None},
        {"op": "vendor.set_load", "origin": "vendor", "doc": "Sets the load.", "args": {"ohms": {"type": "number"}}},
    ],
    "limits": {"rig": {"channel": {"in": [1]}, "amplitude_v": [0, 5]}, "agent": {"amplitude_v": [0, 2]},
               "ops_denied": ["vendor.set_load"]},
    "limit_views": ["vendor.set_load"],
    "execution_contract": None,
    "identity": {"expected": "DG8Q281300511"},
}
SCOPE = {
    "schema": "mhs-reference/0", "instrument": "tbs1104_usb",
    "machine": {"id": "signal-bench", "internal_id": "bench", "kind": "live", "simulated": False, "role": "tbs1104_usb"},
    "class": "oscilloscope@1", "driver": "tek.tbs1104", "simulated": False, "notes": "", "facts": [],
    "capabilities": {}, "restorable": True,
    "measures": [{"op": "acquire", "origin": "standard", "doc": "One trace.",
                  "args": {"channel": {"type": "integer"}, "points": {"type": "integer", "default": 2000}}}],
    "adjusts": [{"op": "set_timebase", "origin": "standard", "doc": "",
                 "args": {"scale_s": {"type": "number", "unit": "s"}}}],
    "limits": {"rig": {}, "ops_denied": []}, "limit_views": [],
    "execution_contract": {"kind": "steps", "steps": ["arm", "acquire"]}, "identity": {"expected": None},
}
MACHINE = {
    "schema": "mhs-reference/0",
    "machine": {"id": "signal-bench", "internal_id": "bench", "kind": "live", "simulated": False,
                "name": "Signal bench", "pool": None, "simulates": None},
    "notes": "A generator into a scope.", "facts": ["Both share one ground."],
    "roles": {"dg822_pro_usb": "dg822_pro_usb", "tbs1104_usb": "tbs1104_usb"},
    "wiring": [{"from": "dg822_pro_usb.CH1", "to": "tbs1104_usb.CH1"}],
    "session_settings": {"max_s": 7200},
    "instruments": {"dg822_pro_usb": GEN, "tbs1104_usb": SCOPE},
    "sha256": "d483f614",
    "health": {"dg822_pro_usb": {"state": "online", "last_seen": "2026-12-02T03:12:09Z"},
               "tbs1104_usb": {"state": "degraded", "last_seen": None}},
    "session": {"held": True, "mine": False, "holder": "zhang · claude", "kind": "session", "run": None,
                "since": "2026-12-02T03:01:00Z", "other_org": False},
    "access": {"tier": "agent", "instruments": {
        "dg822_pro_usb": {"set_waveform": {"allowed": True},
                          "vendor.set_load": {"allowed": False, "reason": "limit: ops_denied"}},
        "tbs1104_usb": {"acquire": {"allowed": True}, "set_timebase": {"allowed": True}}}},
    "generated_at": "2026-12-02T03:12:10Z",
}
INSTRUMENT = {**GEN, "sha256": "aa11", "health": {"state": "online", "liveness": "probe", "last_seen": None},
              "session": None, "access": {"tier": "agent", "ops": {
                  "set_waveform": {"allowed": True}, "vendor.set_load": {"allowed": False, "reason": "limit: ops_denied"}}},
              "generated_at": "2026-12-02T03:12:10Z"}


def answer(fake: FakeInstruCore, path: str, body: dict[str, Any], times: int = 5) -> None:
    fake.respond("GET", path, 200, copy.deepcopy(body), times=times)


# ── the index ───────────────────────────────────────────────────────────────────────────────────


def test_a_machines_index_is_what_mcp_describe_gives() -> None:
    before = copy.deepcopy(MACHINE)
    index = machine_index(MACHINE)
    assert MACHINE == before  # the reference itself is not changed
    gen, scope = index["instruments"]["dg822_pro_usb"], index["instruments"]["tbs1104_usb"]
    assert "params_schema" not in gen["measures"][0] and "returns_schema" not in gen["adjusts"][0]
    assert gen["adjusts"][0]["args"]["frequency_hz"] == {"type": "number", "unit": "Hz"}
    assert "capabilities" not in gen and "limit_views" not in gen and gen["held_back"] == ["capabilities", "limit_views"]
    assert gen["limits"] == GEN["limits"] and gen["notes"] == GEN["notes"] and gen["facts"] == GEN["facts"]
    assert "execution_contract" not in scope and scope["held_back"] == ["execution_contract"]
    assert scope["before_operating"].startswith('lab.describe(instrument="tbs1104_usb")')
    assert index["access"] == {"tier": "agent", "others": "allowed",
                               "refused": {"dg822_pro_usb": {"vendor.set_load": {"allowed": False, "reason": "limit: ops_denied"}}}}
    assert index["session"] == MACHINE["session"] and index["health"] == MACHINE["health"]
    assert index["sha256"] == "d483f614" and "index" in index


def test_describe_a_machine_gives_its_index(lab: Lab, fake: FakeInstruCore) -> None:
    answer(fake, "/v1/machines/signal-bench/reference", MACHINE)
    ref = lab.describe("signal-bench")
    assert ref == machine_index(MACHINE)
    assert [(s.method, s.path) for s in fake.seen] == [("GET", "/v1/machines/signal-bench/reference")]
    assert not fake.sessions  # a read: nothing is held


def test_describe_full_gives_the_whole_reference(lab: Lab, fake: FakeInstruCore) -> None:
    answer(fake, "/v1/machines/signal-bench/reference", MACHINE)
    assert lab.describe(machine="signal-bench", full=True) == MACHINE


def test_describe_an_instrument_gives_its_whole_reference(lab: Lab, fake: FakeInstruCore) -> None:
    answer(fake, "/v1/instruments/dg822_pro_usb/reference", INSTRUMENT)
    assert lab.describe(instrument="dg822_pro_usb") == INSTRUMENT
    assert fake.seen[-1].path == "/v1/instruments/dg822_pro_usb/reference"


@pytest.mark.parametrize("kwargs", [{}, {"machine": "signal-bench", "instrument": "dg822_pro_usb"}])
def test_one_of_machine_or_instrument(lab: Lab, kwargs: dict[str, Any]) -> None:
    with pytest.raises(LabError) as caught:
        lab.describe(**kwargs)
    assert caught.value.code == "INVALID_ARGS"
    assert "machines here: signal-bench, signal-bench-sim-1, signal-bench-sim-2" in caught.value.message
    assert caught.value.detail["machines"] == ["signal-bench", "signal-bench-sim-1", "signal-bench-sim-2"]


def test_an_unknown_machine_names_the_machines_there(lab: Lab, fake: FakeInstruCore) -> None:
    fake.respond("GET", "/v1/machines/nope/reference", 404,
                 {"error": {"code": "NOT_FOUND", "message": "机器 nope 不存在", "detail": {"resource": "machine"}}})
    with pytest.raises(LabError) as caught:
        lab.describe("nope")
    assert caught.value.code == "NOT_FOUND" and caught.value.status == 404
    assert caught.value.message == "机器 nope 不存在 (machines here: signal-bench, signal-bench-sim-1, signal-bench-sim-2)"
    assert caught.value.detail["resource"] == "machine"


def test_an_id_cannot_turn_into_another_route(lab: Lab, fake: FakeInstruCore) -> None:
    lab.describe(instrument="../../v1/machines")
    assert fake.seen[-1].path == "/v1/instruments/..%2F..%2Fv1%2Fmachines/reference"


def test_existing_calls_are_as_they_were(lab: Lab, fake: FakeInstruCore) -> None:
    """The calls a member's scripts make (machines, a held machine, a role's read and write) are unchanged."""
    assert [m["id"] for m in lab.machines()] == ["signal-bench", "signal-bench-sim-1", "signal-bench-sim-2"]
    lab.poll_s = 0
    with lab.machine("signal-bench-sim") as m:
        m.role("dg822_pro_usb").write("set_waveform", channel=1, frequency_hz=1000)
    assert not any(s.path.endswith("/reference") for s in fake.seen)


# ── the text ────────────────────────────────────────────────────────────────────────────────────


def test_a_machines_text() -> None:
    out = text(machine_index(MACHINE))
    lines = out.splitlines()
    assert lines[0] == "Machine signal-bench (bench) · Signal bench · live"
    assert lines[1] == "  session: held by zhang · claude, session since 2026-12-02T03:01:00Z"
    assert "  wiring: dg822_pro_usb.CH1 → tbs1104_usb.CH1" in lines
    assert "dg822_pro_usb  function_generator@1  rigol.dg822_pro  [online]" in lines
    assert "  read  get_waveform(channel: integer in [1]) — The channel's waveform." in lines
    assert ("  write set_waveform(channel: integer in [1], shape: sine|square, frequency_hz: number Hz, "
            "amplitude_v: number Vpp [0..2], offset_v: number V = 0.0) — Sets a channel's waveform.") in lines
    assert "  write vendor.set_load(ohms: number) (vendor) — Sets the load." in lines
    assert "  limits (rig): channel in [1]; amplitude_v [0..5]" in lines
    assert "  limits (agent): amplitude_v [0..2]" in lines
    assert "  not allowed for you: vendor.set_load (limit: ops_denied)" in lines
    assert "  held back here: capabilities, limit_views (qupai-lab describe --instrument dg822_pro_usb)" in lines
    assert "tbs1104_usb  oscilloscope@1  tek.tbs1104  [degraded]" in lines
    assert "  read  acquire(channel: integer, points: integer = 2000) — One trace." in lines
    assert "  write set_timebase(scale_s: number s)" in lines
    assert any(x.startswith('  before operating: lab.describe(instrument="tbs1104_usb")') for x in lines)
    assert lines[-1].startswith("This is the machine's index: --full")


def test_an_instruments_text_shows_what_the_index_holds_back() -> None:
    lines = text({**INSTRUMENT, "execution_contract": {"kind": "steps"}}).splitlines()
    assert lines[0] == "dg822_pro_usb  function_generator@1  rigol.dg822_pro  [online]"
    assert lines[1] == "  on machine signal-bench as dg822_pro_usb · session: free"
    assert "  capabilities: channels, max_frequency_hz (--json for the values)" in lines
    assert "  limit views: vendor.set_load" in lines
    assert "  execution contract (the steps this instrument needs):" in lines
    assert "  not allowed for you: vendor.set_load (limit: ops_denied)" in lines


def test_a_rig_caller_is_not_held_to_the_agents_limits() -> None:
    rig = {**MACHINE, "access": {**MACHINE["access"], "tier": "rig"}}
    assert any("amplitude_v: number Vpp [0..5]" in x for x in text(machine_index(rig)).splitlines())


def test_another_organizations_holder_is_not_named() -> None:
    held = {**MACHINE, "session": {"held": True, "mine": False, "holder": None, "kind": None, "run": None,
                                   "since": "2026-12-02T03:01:00Z", "other_org": True}}
    assert text(machine_index(held)).splitlines()[1] == (
        "  session: held by someone of another organization since 2026-12-02T03:01:00Z")


# ── the command line ───────────────────────────────────────────────────────────────────────────


def test_the_command_prints_a_machines_index(fake: FakeInstruCore, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    monkeypatch.setenv("QUPAI_LAB_URL", fake.url)
    monkeypatch.setenv("QUPAI_LAB_KEY", "qpk_test")
    answer(fake, "/v1/machines/signal-bench/reference", MACHINE)
    assert main(["describe", "signal-bench"]) == 0
    assert capsys.readouterr().out == text(machine_index(MACHINE)) + "\n"
    assert "X-InstruCore-Script" not in fake.seen[-1].headers  # the command is not a script


def test_the_command_json_and_full(fake: FakeInstruCore, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    monkeypatch.setenv("QUPAI_LAB_URL", fake.url)
    monkeypatch.setenv("QUPAI_LAB_KEY", "qpk_test")
    answer(fake, "/v1/machines/signal-bench/reference", MACHINE)
    assert main(["describe", "signal-bench", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == machine_index(MACHINE)
    assert main(["describe", "signal-bench", "--full", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == MACHINE


def test_the_command_for_an_instrument(fake: FakeInstruCore, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    monkeypatch.setenv("QUPAI_LAB_URL", fake.url)
    monkeypatch.setenv("QUPAI_LAB_KEY", "qpk_test")
    answer(fake, "/v1/instruments/dg822_pro_usb/reference", INSTRUMENT)
    assert main(["describe", "--instrument", "dg822_pro_usb"]) == 0
    assert capsys.readouterr().out.startswith("dg822_pro_usb  function_generator@1")


def test_the_command_without_a_machine_names_them(fake: FakeInstruCore, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    monkeypatch.setenv("QUPAI_LAB_URL", fake.url)
    monkeypatch.setenv("QUPAI_LAB_KEY", "qpk_test")
    assert main(["describe"]) == 1
    assert capsys.readouterr().err.strip() == (
        "qupai-lab: INVALID_ARGS: give exactly one of machine or instrument "
        "(machines here: signal-bench, signal-bench-sim-1, signal-bench-sim-2)")


def test_the_command_describes_a_direct_lab(platform: FakeInstruCore, tmp_path: Path,
                                            monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    sign_in(tmp_path, monkeypatch, root(platform))
    access(platform, [SIM])
    answer(platform, "/v1/machines/signal-bench/reference", MACHINE)
    assert main(["describe", "--lab", "sim", "signal-bench"]) == 0
    assert capsys.readouterr().out.startswith("Machine signal-bench (bench)")
    assert [s.full_path for s in platform.seen] == ["/v1/me/lab-access", "/rest/lab-sim/v1/machines/signal-bench/reference"]
    assert all(s.headers["Authorization"].startswith("Bearer qpk_person") for s in platform.seen)


def test_from_qupai_describes_through_the_gateway(platform: FakeInstruCore, tmp_path: Path,
                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    sign_in(tmp_path, monkeypatch, root(platform))
    access(platform, [SIM])
    answer(platform, "/v1/instruments/dg822_pro_usb/reference", INSTRUMENT)
    lab = Lab.from_qupai("sim", runs=False)
    assert lab.describe(instrument="dg822_pro_usb") == INSTRUMENT
    assert platform.seen[-1].full_path == "/rest/lab-sim/v1/instruments/dg822_pro_usb/reference"


@unix_only
def test_on_a_workstation_describe_goes_through_the_door(platform: FakeInstruCore, door_path: str, tmp_path: Path,
                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    platform.serve_unix(door_path)
    sign_in(tmp_path, monkeypatch, "https://qupai.example")  # an address nothing answers: only the door carries it
    monkeypatch.setenv(direct.SOCKET_ENV, door_path)
    access(platform, [{**SIM, "via": "workstation"}])
    answer(platform, "/v1/machines/signal-bench/reference", MACHINE)
    lab = Lab.from_qupai("sim", runs=False)
    assert lab.describe("signal-bench") == machine_index(MACHINE)
    assert platform.seen[-1].full_path == "/rest/lab-sim/v1/machines/signal-bench/reference"
    assert platform.seen[-1].headers["Host"] == "qupai.example"
