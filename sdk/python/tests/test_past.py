"""``qupai-lab runs``: a lab's past runs, with the person's own sign-in and in a lab project's sandbox."""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from qupai_lab import past
from qupai_lab.cli import main
from qupai_lab.errors import LabError

from test_readings import CALLS, Platform, platform, sandbox  # noqa: F401  (fixtures)

BY_HAND = "0193a1b2-0000-7000-8000-00000000000a"


def job(n: int, **over: Any) -> dict[str, Any]:
    return {"id": f"0193a1b2-0000-7000-8000-{n:012x}", "run_id": f"s-2026122{n % 10}T100000Z-abcd", "program_kind": "session",
            "device_id": "bench-a", "machine": "magnetic", "simulated": False, "label": "field sweep", "owner_name": "Mia", "origin": "member",
            "status": "succeeded", "submitted_at": "2026-12-22T10:00:00Z", "started_at": "2026-12-22T10:00:00Z",
            "finished_at": "2026-12-22T10:12:00Z", "file_count": 2, **over}


def asked(fake: Platform) -> list[dict[str, str]]:
    return [{k: v for k, (v,) in parse_qs(urlsplit(p).query).items()} for m, p in fake.seen if m == "GET" and "/jobs?" in p]


def test_the_runs_of_a_projects_lab(sandbox: Platform, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: F811
    sandbox.jobs = [
        job(10), job(2, machine="magnetic_sim1", simulated=True, label="magnetic_sim1", origin="agent", finished_at="2026-12-22T10:00:42Z",
                     scripts=[{"path": "experiments/loop/run.py", "commit": "abc1234"}]),
        job(3, owner_name=None, gui_user="lab", program_kind="measurement", label="magnetic", finished_at="2026-12-22T13:00:00Z", status="failed"),
    ]
    assert main(["runs"]) == 0
    head, *lines, foot = capsys.readouterr().out.splitlines()
    assert head.split() == ["RUN", "BEGAN", "(UTC)", "TOOK", "BENCH", "PERSON", "ENDED", "WHAT"]
    assert [" ".join(line.split()) for line in lines] == [
        f"{BY_HAND} 2026-12-22 10:00 12 min magnetic Mia succeeded field sweep",
        f"{job(2)['id']} 2026-12-22 10:00 42 s magnetic_sim1 (simulated) Mia succeeded session [experiments/loop/run.py]",
        f"{job(3)['id']} 2026-12-22 10:00 3.0 h magnetic lab failed measurement",
    ]
    assert "qupai-lab readings RUN" in foot and "more" not in foot
    assert ("POST", "/v1/lab-runs-tokens") in sandbox.seen


def test_a_listed_run_is_read_by_its_id(sandbox: Platform, tmp_path: Any, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: F811
    sandbox.jobs = [job(10)]
    assert main(["readings", BY_HAND, "--get", "calls.jsonl", "--to", "out"]) == 0
    assert (tmp_path / "out" / job(10)["run_id"] / "calls.jsonl").read_bytes() == CALLS
    assert main(["readings", job(11)["id"]]) == 1
    assert "NOT_HERE_YET" in capsys.readouterr().err


def test_what_is_asked_for_goes_to_the_service(platform: Platform, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: F811
    platform.jobs = [job(1)]
    assert main(["runs", "--bench", "magnetic", "--person", "Mia", "--since", "2026-12-20", "--until", "2026-12-22", "--json"]) == 0
    assert asked(platform) == [{"machine": "magnetic", "person": "Mia", "since": "2026-12-20T00:00:00+00:00", "until": "2026-12-23T00:00:00+00:00",
                                "limit": "20"}]
    told = json.loads(capsys.readouterr().out)
    assert told["more"] is False and told["runs"] == [{
        "id": job(1)["id"], "record": job(1)["run_id"], "kind": "session", "bench": "magnetic", "simulated": False, "purpose": "field sweep",
        "person": "Mia", "from": "member", "started_at": "2026-12-22T10:00:00Z", "seconds": 720.0, "status": "succeeded", "scripts": [], "files": 2}]
    assert ("POST", "/v1/subsystem-tokens") in platform.seen  # the person's own sign-in


def test_more_runs_than_one_page(platform: Platform, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: F811
    monkeypatch.setattr(past, "PAGE", 2)
    platform.jobs = [job(n) for n in range(1, 8)]
    assert main(["runs", "--limit", "5"]) == 0
    out = capsys.readouterr().out
    assert [a["limit"] for a in asked(platform)] == ["2", "2", "1"] and [j["id"] in out for j in platform.jobs] == [True] * 5 + [False] * 2
    assert "There are more" in out


def test_a_service_that_knows_no_benches_is_said(platform: Platform, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: F811
    """One from before ignores the question, and would answer with every bench's runs."""
    old = job(1)
    del old["machine"], old["simulated"]
    service = type("Old", (), {"get": lambda self, path: {"jobs": [old]}})()
    with pytest.raises(LabError, match="NOT_OFFERED"):
        past.past(service, bench="magnetic")
    assert past.past(service) == ([old], False)


@pytest.mark.parametrize("given", ["yesterday", "2026-13-01", "22.12.2026"])
def test_a_day_that_is_none(platform: Platform, given: str, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: F811
    assert main(["runs", "--since", given]) == 1
    assert "BAD_TIME" in capsys.readouterr().err and platform.seen == []


def test_no_runs(platform: Platform, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: F811
    assert main(["runs"]) == 0 and "No runs yet" in capsys.readouterr().out
    assert main(["runs", "--bench", "x"]) == 0 and "No run matches" in capsys.readouterr().out
    for bad in ("0", "1001", "many"):
        with pytest.raises(SystemExit):
            main(["runs", "--limit", bad])
