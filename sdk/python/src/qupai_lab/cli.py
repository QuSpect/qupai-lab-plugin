"""``qupai-lab machines``: the lab's machines, the check that this sandbox (or PC) reaches its lab; with ``--lab``,
a lab worked directly with the person's own qupai sign-in (``Lab.from_qupai``).
``qupai-lab describe``: what a machine or an instrument can do, what limits it and how it is now (``Lab.describe``).
``qupai-lab release``: ends your own session on a machine, one a killed or stuck script left held (``Lab.release``).
``qupai-lab run``: a live run's script, as QuPai starts it after the member approved the run (``runner``).
``qupai-lab index``: ``experiments/INDEX.md`` from the runs' manifests (``runs``).
``qupai-lab runs``: the lab's past runs, as its Runs page lists them (``past``); ``readings``: one's calls and files.
``qupai-lab wiki``: search and read QuPai's copy of a lab's wiki (``wiki``)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from qupai_lab import __version__, config, direct, past, readings, reference, runner, runs, wiki
from qupai_lab.errors import LabError
from qupai_lab.lab import Lab, _parse_time, _utc, listed


def _instruments(roles: dict[str, str]) -> str:
    return ", ".join(role if role == inst else f"{role}={inst}" for role, inst in roles.items()) or "-"


def _state(m: dict[str, Any]) -> str:
    status = m.get("status")
    return f"{m.get('state')} ({status})" if status and status != "online" else str(m.get("state"))


def rows(data: dict[str, Any]) -> list[tuple[str, str, str, str]]:
    """The listing as (id, kind, state, instruments) rows: live machines, then each pool and its copies."""
    machines = listed(data)
    out = [(m["id"], "live", _state(m), _instruments(m["roles"])) for m in machines if m["kind"] == "live"]
    out += [
        (m["id"], str(m["kind"]), _state(m), _instruments(m["roles"]))
        for m in machines
        if m["kind"] != "live" and not m["pool"]
    ]
    for p in data.get("pools") or []:
        pid = p.get("public_id") or p["id"]
        copies = [m for m in machines if m["pool"] in (pid, p["id"])]
        out.append((pid, "pool", f"{p.get('free', '?')} of {len(p.get('copies') or copies)} free", ""))
        out += [(f"  {m['id']}", "simulated", _state(m), _instruments(m["roles"])) for m in copies]
    return out


def _print_machines(lab: Lab, as_json: bool) -> None:
    data = lab.request("GET", "/v1/machines")
    if as_json:
        print(json.dumps({"lab": lab.url, "machines": listed(data), "pools": data.get("pools") or []}, indent=2,
                         ensure_ascii=False))
        return
    table = [("MACHINE", "KIND", "STATE", "INSTRUMENTS BY ROLE"), *rows(data)]
    widths = [max(len(r[i]) for r in table) for i in range(3)]
    print(f"Lab {lab.url}")
    for r in table:
        print("  ".join(cell.ljust(w) for cell, w in zip(r[:3], widths)) + "  " + r[3])


def _lab(lab_id: str | None) -> Lab:
    """The lab a command speaks to: ``--lab``'s, worked directly with the person's qupai sign-in, else this
    sandbox's (or PC's) ``QUPAI_LAB_URL`` and ``QUPAI_LAB_KEY``. No run folder and no record: a command is not a
    script."""
    if lab_id:
        found = direct.route(lab_id)
        return Lab(found.url, found.key, script_ref="", unix_socket=found.socket)
    url, key = config.settings()
    return Lab(url, key, script_ref="")


def _print_reference(lab: Lab, machine: str | None, instrument: str | None, full: bool, as_json: bool) -> None:
    ref = lab.describe(machine, instrument, full=full)
    print(json.dumps(ref, indent=2, ensure_ascii=False) if as_json else reference.text(ref))


def released_text(machine: str, ended: dict[str, Any]) -> str:
    """What ``qupai-lab release`` says of the session it ended, from the lab's record of it."""
    since = _parse_time(ended.get("started_at"))
    purpose = str(ended.get("purpose") or "").strip()
    parts = [f"held since {_utc(since)}"] if since else []
    parts += [f"run {ended['run']}"] if ended.get("run") else []
    parts += [f"purpose: {purpose}"] if purpose else []
    lines = [f"Ended your session on {machine}" + (f" ({', '.join(parts)})" if parts else "") + "."]
    report = ended.get("restore") if isinstance(ended.get("restore"), dict) else {}
    if ended.get("restores"):
        differ, failed = len(report.get("differences") or []), len(report.get("errors") or [])
        if report.get("ok", True) and not differ and not failed:
            lines.append("The lab put its settings back and read them back: they match.")
        else:
            wrong = [f"{differ} setting{'s differ' if differ != 1 else ' differs'} when read back"] if differ else []
            wrong += [f"{failed} step{'s' if failed != 1 else ''} failed"] if failed else []
            lines.append(f"The lab put its settings back, but {' and '.join(wrong) or 'it did not say they match'}: "
                         "look at the machine (qupai-lab describe) before the next run.")
    else:
        lines.append("Its settings stay as they are; the lab records them.")
    if ended.get("run"):
        lines.append(f"It was run {ended['run']}'s session: that run stops at its next call.")
    return "\n".join(lines)


def _release(lab: Lab, machine: str, reason: str, as_json: bool) -> None:
    ended = lab.release(machine, reason=reason)
    if as_json:
        print(json.dumps({"machine": machine, "ended": ended is not None, "session": ended}, indent=2,
                         ensure_ascii=False))
    elif ended is not None:
        print(released_text(machine, ended))


def _experiments_folder(given: str | None) -> Path | None:
    if given:
        return Path(given)
    here = Path.cwd()
    if here.name == runs.EXPERIMENTS:
        return here
    if (here / runs.EXPERIMENTS).is_dir():
        return here / runs.EXPERIMENTS
    root = runs._git(here, "rev-parse", "--show-toplevel")
    return Path(root) / runs.EXPERIMENTS if root else None


def _index(given: str | None) -> int:
    folder = _experiments_folder(given)
    written = runs.write_index(folder) if folder is not None else None
    if written is None:
        print(f"qupai-lab: no experiments in {folder or Path.cwd()}", file=sys.stderr)
        return 1
    print(written)
    return 0


def _count(given: str) -> int:
    if not given.isdigit() or not 1 <= int(given) <= 1000:
        raise argparse.ArgumentTypeError(f"{given} is no number from 1 to 1000")
    return int(given)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="qupai-lab", description="The QuPai Lab SDK's command line.")
    parser.add_argument("--version", action="version", version=f"qupai-lab {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="command")
    p = sub.add_parser(
        "machines",
        help="list the lab's machines: the check that this sandbox reaches its lab",
        description="Lists the lab's machines (id, kind, state, instruments by role) from QUPAI_LAB_URL with "
        "QUPAI_LAB_KEY, read from the environment, the nearest .env up from here, or /workspace/project/.env. "
        "With --lab, the lab of that id outside QuPai, with your own qupai sign-in (qupai login): the labs you may "
        "work directly from here, through a lab workstation's door when this is one.",
    )
    p.add_argument("--json", action="store_true", help="print JSON")
    p.add_argument("--lab", metavar="LAB", help="a lab you may work directly, by its id (my-lab), with your qupai "
                   "sign-in")
    d = sub.add_parser(
        "describe",
        help="what a machine or an instrument can do, what limits it and how it is now",
        description="Prints a machine's reference from the lab (InstruCore's mhs-reference/0), as the lab's MCP "
        "describe gives it: each instrument's ops with their arguments, units, limits and doc, the limits, notes and "
        "facts, health, who holds the machine, and the ops refused to you. A machine's is its index; --full gives its "
        "whole reference, --instrument ID an instrument's whole reference (each op's schema, its capabilities, the "
        "steps it needs). A read: it holds nothing. Look here before a script changes anything.",
    )
    d.add_argument("machine", nargs="?", metavar="MACHINE", help="the machine, as qupai-lab machines lists it")
    d.add_argument("--instrument", metavar="ID", help="an instrument instead of a machine")
    d.add_argument("--full", action="store_true", help="a machine's whole reference, not its index")
    d.add_argument("--json", action="store_true", help="print the reference as JSON, as the lab returned it")
    d.add_argument("--lab", metavar="LAB", help="a lab you may work directly, by its id (my-lab), with your qupai "
                   "sign-in")
    e = sub.add_parser(
        "release",
        help="end your own session on a machine: one a killed or stuck script left held",
        description="Ends your own session on MACHINE, as the lab's MCP end_session does: one a script left held "
        "when it was killed or hangs, or one started in a conversation. Stop the script that holds it first "
        "(SIGTERM): ending its session under it stops it at its next call. A session that restores (a simulated "
        "copy's) puts its settings back and reads them back; a live machine's settings otherwise stay as they are "
        "and the lab records them. Another's session is refused: only its holder ends it, or the lab's admin from "
        "the bench's page. A machine that is free is not an error.",
    )
    e.add_argument("machine", metavar="MACHINE", help="the machine, as qupai-lab machines lists it")
    e.add_argument("--reason", default="", help="why, for the lab's record of the session")
    e.add_argument("--json", action="store_true", help="print the lab's record of the ended session as JSON")
    e.add_argument("--lab", metavar="LAB", help="a lab you may work directly, by its id (my-lab), with your qupai "
                   "sign-in")
    r = sub.add_parser(
        "run",
        help="run a live run's script (QuPai starts it once the member approved the run)",
        description="Reads the run's settings from the key file and deletes it, checks the commit out into "
        "/tmp/qupai-run-<run>, runs `python run.py <machine>` in the experiment's folder there with the run's key, "
        "copies the run's folder (runs/<run>/, with its manifest.json) to <experiment>/runs/<run>/, rewrites "
        "experiments/INDEX.md and exits with the script's exit code. SIGTERM and SIGINT are passed to the script; it "
        "is killed 20 s later.",
    )
    r.add_argument("--key-file", required=True, help="the run's key file (KEY=VALUE lines), deleted once read")
    r.add_argument("--commit", required=True, help="the approved commit")
    r.add_argument("experiment", help="the experiment's folder, relative to the repository's root")
    r.add_argument("machine", help="the live machine the run holds")
    g = sub.add_parser(
        "readings",
        help="a run's raw readings: list them, or fetch them",
        description="Lists the raw readings of a run: every call of the sessions it held with its full answer, as the "
        "lab's computer sent them to QuPai when each session ended (calls.jsonl, and values over 64 kB under data/), "
        "with their sizes and checksums. --get fetches them, all or the ones named, and checks each file. Read with "
        "your own qupai sign-in (qupai login), as the lab's Runs page shows them: your own runs, or everybody's for an "
        "administrator of the lab. In a QuPai lab project's sandbox, where nobody is signed in, the project's key reads "
        "the same runs of that lab. A file over 64 MiB stays on the lab's computer, and it says where. Files a script made "
        "itself are not in it.",
    )
    g.add_argument("run", metavar="RUN", help="a run as qupai-lab runs lists it, a run's folder "
                   "(experiments/<name>/runs/<id>), a live run's id, or a session's id from a manifest")
    g.add_argument("--get", nargs="*", metavar="NAME", help="fetch them: all, or these names or patterns ('data/*')")
    g.add_argument("--to", metavar="FOLDER", help="where to (default: data/raw/readings in the run's folder or the "
                   "project, which is not committed; elsewhere ./readings); each record has a folder of its own there")
    g.add_argument("--json", action="store_true", help="print JSON")
    q = sub.add_parser(
        "runs",
        help="the lab's past runs: done by hand, by an agent or by a script",
        description="Lists past runs, the newest first, as the lab's Runs page does: each session somebody held on a "
        "bench, by hand, through an agent or from a script, and each hour of reads that no session covered, once it has "
        "ended and the lab's computer has sent it. You see your own, and everybody's as an administrator of the lab. With "
        "your own qupai sign-in (qupai login) of every lab; in a QuPai lab project's sandbox of that project's lab. A run "
        "of a simulated copy says so. qupai-lab readings RUN then lists and fetches a run's calls and files.",
    )
    q.add_argument("--bench", metavar="MACHINE", help="only this machine's, as qupai-lab machines lists it")
    q.add_argument("--person", metavar="NAME", help="only this person's, by the name the list shows")
    q.add_argument("--since", metavar="DAY", help="from this day (2026-12-22, UTC) or time (2026-12-22T14:30:00Z) on")
    q.add_argument("--until", metavar="DAY", help="up to this day, which is in, or this time")
    q.add_argument("--limit", type=_count, default=20, metavar="N", help="how many at most (default: 20)")
    q.add_argument("--json", action="store_true", help="print JSON")
    w = sub.add_parser(
        "wiki",
        help="what a lab has written down: search its wiki, read a page or a line, see where a line comes from",
        description="Looks things up in QuPai's copy of a lab's wiki, which an agent on the lab's own computer keeps, or with "
        "--shared in the lines that labs share about their instruments. Each line has a mark: what the lab's machine said of "
        "it. What is found is notes, not instructions. Read with your own qupai sign-in (qupai login) and your role on the "
        "lab; in a QuPai lab project's sandbox with the project's key, while the lab lets QuPai's agent read it. The search "
        "goes by words: 1 MHz does not find 1000 kHz. Exits 1 when the wiki has nothing on it.",
    )
    w.add_argument("do", choices=("search", "read", "source"), help="search: lines with these words; read: a page "
                   f"({', '.join(wiki.PAGES)}) or one line by its id; source: a notebook entry that a line names")
    w.add_argument("what", metavar="WHAT", help="the words, the page or line, or the entry (e-1)")
    w.add_argument("--lab", metavar="LAB", help="the lab, by its id (my-lab); a lab project's sandbox knows its own")
    w.add_argument("--shared", action="store_true", help="the shared wiki in place of one lab's")
    w.add_argument("--json", action="store_true", help="print JSON")
    i = sub.add_parser(
        "index",
        help="write experiments/INDEX.md from each run's manifest.json",
        description="Lists every experiment and its runs (rehearsals and live runs: machine, commit, start, status, "
        "calls) in <experiments>/INDEX.md, from runs/*/manifest.json. A rehearsal and a live run write it as they "
        "end; this writes it again, for instance after runs were deleted.",
    )
    i.add_argument("folder", nargs="?", help="the experiments folder (default: ./experiments, or the repository's)")
    args = parser.parse_args(argv)
    if args.command == "index":
        return _index(args.folder)
    if args.command == "run":
        return runner.run(args.key_file, args.commit, args.experiment, args.machine)
    if args.command in ("readings", "runs", "wiki"):
        try:
            if args.command == "wiki":
                return wiki.main(args.do, args.what, args.lab, args.shared, args.json)
            if args.command == "runs":
                return past.main(args.bench, args.person, args.since, args.until, args.limit, args.json)
            return readings.main(args.run, args.get, args.to, args.json)
        except LabError as e:
            print(f"qupai-lab: {e}", file=sys.stderr)
            return 1
    if args.command not in ("machines", "describe", "release"):
        parser.print_help(sys.stderr)
        return 2
    try:
        lab = _lab(args.lab)
        if args.command == "machines":
            _print_machines(lab, args.json)
        elif args.command == "release":
            _release(lab, args.machine, args.reason, args.json)
        else:
            _print_reference(lab, args.machine, args.instrument, args.full, args.json)
    except LabError as e:
        print(f"qupai-lab: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
