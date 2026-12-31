# Writing a script

Look at the lab first, then work a machine in a `with` block; every run keeps its files and a record of its calls.

## Look first

Before a script changes anything, look at the lab. Both commands only read: they hold nothing.

1. **Its machines:** `qupai-lab machines` (with `--lab my-lab` outside QuPai): each machine, whether it is free or
   who holds it, and its instruments by role.
2. **What a machine can do:** `qupai-lab describe <machine>`: each instrument's ops with their arguments, units,
   ranges and doc, its limits, notes and facts, its health, who holds the machine, and the ops refused to you. It is
   the machine's index, as the lab's MCP `describe` gives it; `--instrument <id>` gives one instrument's whole
   reference (each op's schema, its capabilities, and the steps it needs before it is operated, when it has some),
   `--full` the machine's whole reference, `--json` the reference as the lab returned it.

   ```
   $ qupai-lab describe signal-bench
   Machine signal-bench (bench) · Signal bench · live
     session: free
   …
   dg822_pro_usb  function_generator@1  rigol.dg822_pro  [online]
     notes: Two-channel generator. CH1 feeds the scope's CH1.
     read  get_waveform(channel: integer in [1]) — The channel's waveform.
     write set_waveform(channel: integer in [1], shape: sine|square, frequency_hz: number Hz, amplitude_v: number Vpp [0..2], offset_v: number V = 0.0) — Sets a channel's waveform.
     limits (rig): channel in [1]; amplitude_v [0..5]
     limits (agent): amplitude_v [0..2]
   ```

   From Python, `lab.describe("signal-bench")` answers the same as a dict, `lab.describe(instrument="dg822_pro_usb")`
   an instrument's, `full=True` a machine's whole reference. Its `sha256` covers the static part, so a script can
   tell when what it read before has changed.
3. **Then a script** works the machine in a `with lab.machine(...)` block (below), inside those limits: the lab
   refuses anything outside them, and the block gives the machine back at its end, an error included.

## A script

```python
import sys
from qupai_lab import Lab

lab = Lab.from_env(record="calls.jsonl")      # this run's folder: <experiment>/runs/<id>/
sweep = lab.input("sweep.json")                # inputs/sweep.json: {"frequencies_hz": [100, 300, …]}
with lab.machine(sys.argv[1]) as m:            # a pool: holds a free copy, or waits in its queue for one
    gen, scope = m.role("generator"), m.role("scope")
    rows = []
    for f in sweep["frequencies_hz"]:
        gen.write("set_waveform", channel=1, shape="sine", frequency_hz=f, amplitude_v=1.0)
        scope.write("set_timebase", scale_s=0.5 / f, offset_s=0.0)
        trace = scope.read("acquire", channel=1, points=2000)
        rows.append({"frequency_hz": f, **lab.save(f"data/raw/trace_{f:g}.json", trace)})
lab.table("data/response.csv", rows)
lab.changes("changes.json")                    # the writes above, for a live run's card
```

`python run.py signal-bench-sim` runs it on a simulated copy; its files land in its own run folder (below). The roles are the machine's: `qupai-lab machines`
lists them. A script addresses instruments by role, so the same script works on any copy of a pool and on the
machine the pool simulates, when their roles have the same names.

**Name the bench.** One lab PC may serve several benches of the lab, each a live machine of its own (with its own
instruments, holder and queue) named by its public id, such as `rydberg-a`; a lab with only one bench calls it
`bench`. `lab.machine()` always takes the id: there is no default machine, so take it from the command line, as
above, and never write `bench` into a script that may meet another lab. `lab.machines()` lists only the benches
the key's member holds a role on; another bench answers `NOT_FOUND`.

| Call | What it does |
| --- | --- |
| `lab.machines()` | Each live machine (a bench) and simulated copy the member may see: `id` (public id), `internal_id`, `name`, `kind`, `state`, `status`, `pool`, `roles` (role → instrument id) |
| `lab.machine(id, *, purpose="", wait_s=None)` | A machine for a `with` block (below), by id or public id; there is no default |
| `m.role(name)` | The instrument in that role |
| `m.moku(device)` | The keyword arguments for the official `moku` package on that Moku of the machine, through the lab ([the official SDK](moku.md)) |
| `inst.read(op, **args)` | A read op; answers its result. Anyone may read |
| `inst.write(op, **args)` | A write op in the machine's session; the lab checks its limits first |
| `inst.check(op, **args)` | Would this write pass policy, arguments and limits? `{"ok": true, "kind": "write"}` or the refusal, without a session |
| `inst.reference()`, `m.reference()` | The reference document (`mhs-reference/0`): ops, units, limits, notes |
| `m.renew()` | Restarts the held session's time limit, unless someone waits |
| `lab.release(machine, *, reason="")` | Ends your own session on a machine, one a killed or stuck script left held ([a session left held](machines.md#a-session-left-held)); None when there was none |
| `lab.save(path, value, **meta)` | Writes `value` as JSON (folders made as needed); answers `{"file": path, **meta}` |
| `lab.table(path, rows)` | Writes a list of dicts as CSV; answers `{"file": path, "rows": n}` |
| `lab.changes(path)` | Writes the writes made through this `Lab` as JSON (below) and answers it |
| `declare_changes(experiment, changes)` | Writes `<experiment>/changes.json` with a live run's changes declared, not rehearsed: for a lab with no simulated copy ([below](#declaring-a-live-runs-changes-without-a-rehearsal)) |
| `lab.input(name)` | `inputs/<name>` of the experiment: parsed when it is `.json`, else its text |
| `lab.out`, `lab.experiment`, `lab.inputs` | This run's folder, the experiment's folder, its `inputs/` (paths) |
| `lab.request(method, path, body)` | Any other InstruCore route, with the same headers, record and errors; an instrument's op call (`/v1/instruments/<id>/read\|write\|check/<op>`) counts in the run's `calls` like a role's |

## Where a script's outputs go

Each execution of an experiment's script has its own **run folder**, `<experiment>/runs/<id>/`. A live run's id is
its job; any other's (a rehearsal's, a direct run's) is the UTC time it started and four random hex digits
(`20261122-021116-a3f9`), so the folders sort by time. `Lab.from_env()` makes it for a script run as `python run.py …`, at the script's first call
or output, and a relative path given to `record`, `lab.save`, `lab.table` or `lab.changes` is inside it. The
experiment's own folder keeps only what a person writes, and the latest rehearsal's `changes.json` (or the
[declared](#declaring-a-live-runs-changes-without-a-rehearsal) one), which a live run's card reads:

```
experiments/
├── INDEX.md                          every experiment and its runs, from their manifests (written, not edited)
└── 2026-11-22-freq-response/
    ├── README.md                     what was asked, why, how to run it again, what the runs found
    ├── run.py                        the steps: python run.py <machine>
    ├── analysis.py                   tables and figures of one run: python analysis.py runs/<id>
    ├── inputs/sweep.json             the values run.py reads (lab.input)
    ├── changes.json                  the latest rehearsal's changes, or declared ones: the live run's card
    └── runs/
        ├── 20261122-021116-a3f9/     a rehearsal, on a simulated copy
        │   ├── manifest.json
        │   ├── calls.jsonl  changes.json
        │   └── data/response.csv  data/raw/ (not committed)  figures/
        └── 01a20106-20c6-…/          a live run, its job's id: the same files, and output.log
```

`manifest.json` says what ran and how it ended: `run`, `kind` (how it ran: `live`, a confirmed run of the
platform's; `direct`, a person's own script on a lab they work directly, [`Lab.from_qupai`](connecting.md#outside-qupai-with-your-own-sign-in);
`rehearsal`, a script in a project's sandbox without a run), `simulated` (every machine it worked was a simulated
copy), `experiment`, `script` and `script_blob` (its git blob id), `argv`, `commit` and
`dirty` (the experiment differed from the commit, `runs/` aside), `inputs` (each file of `inputs/` with its size and
blob id), `lab` (the listing, from a sandbox door's or the gateway's REST door's address; no address is kept), `machines` (each one used:
`requested`, `machine`, `kind`, `session`, `held`, `held_at`, `released_at`; a block's machine, and the machine of
each instrument the script called through `lab.request`, noted once with `held` false, since a session of the
person's or another block holds it), `official_sdk` (each device worked with
a manufacturer's own package, [`m.moku()`](moku.md): `package`, `version`, `machine`, `device`;
the lab records those calls), `started_at`, `ended_at`, `status`
(`running`, `ended`, `failed` after an uncaught exception, `stopped` by a signal), `exit_code` and `error` (a live
run's; `error` is the end of its stderr when it did not end well), `session_ended` and `restore` (a live run whose
session ended under it: [when the run's session ends](live-runs.md#when-the-runs-session-ends-while-it-runs)),
`waits` (each wait in a machine's queue, kept as it goes: `machine`, `for` (`its turn` or `a copy`), `since`,
`position`, `holder` (`name`, `since`, `run` and `ends_in_s`, its longest time left; a pool's `copies` and `free`),
`lab_said`, `waited_s`, `until` and `outcome`: `waiting` while it waits, then `held`, `timeout`, `cancelled`,
`expired`, `stopped` or `failed`; [a wait says what it waits for](machines.md#a-wait-says-what-it-waits-for)), `rate_limited` (the calls' waits for the
platform: `waits`, `waited_s`, `first_at`, `last_at`; [when the platform asks to wait](errors.md#when-the-platform-asks-to-wait)),
`calls`, `outputs` (the files the run itself left, the raw ones counted in `raw_files`; an analysis adds its own
later) and `versions`.

### Past runs

`qupai-lab runs` lists what was done on the lab's machines, the newest first, as the lab's Runs page does: each session
somebody held, by hand, through an agent or from a script, and each hour of reads outside a session.

```console
$ qupai-lab runs --bench signal-bench --since 2026-11-20
RUN                                   BEGAN (UTC)       TOOK    BENCH         PERSON  ENDED      WHAT
0193a1b2-6f1e-7c3a-9d42-8b1f0e5a7c11  2026-11-22 02:11  12 min  signal-bench  Mia     succeeded  frequency response  [experiments/2026-11-22-freq-response/run.py]
0193a0c4-11d7-7e90-8a35-2c9b64f0d3e8  2026-11-21 09:40  5 min   signal-bench  Mia     succeeded  output by hand
A run's calls and files: qupai-lab readings RUN
```

- `--bench`, `--person`, `--since` and `--until` (a day in UTC, or a time) and `--limit` (20) narrow it, and `--json`
  prints it for a script. A simulated copy's run says so.
- A run is there once it has ended and the lab's computer has sent it to QuPai.

### The raw readings of a run

The lab's computer writes down every call of a session with its full answer, and sends that record to QuPai when the
session has ended. `qupai-lab readings` lists a run's, or fetches them:

```console
$ qupai-lab readings experiments/2026-11-22-freq-response/runs/20261122-021116-a3f9
s-20261122T021118Z-5c1e  frequency response  (signal-bench, 2026-11-22T02:11:18Z)
  calls.jsonl        48.2 kB  sha256 9f2c41d07be3a815
  data/trace_1.json   1.3 MB  sha256 04be77c1a2f09d36
2 files, 1.4 MB. Get all: qupai-lab readings … --get   Some: --get NAME … ('data/*' too)
```

- The run is one `qupai-lab runs` lists, its folder (or its `manifest.json`), a live run's id, or a session's id from a manifest (`machines[].session`).
- Your key goes to the address your sign-in names and nowhere else, also when that address sends the call on.
- `--get` writes them to `data/raw/readings/<record>/` in the run's folder or the lab's project, which is not committed;
  `--to` names another folder. Each file is checked against its SHA-256, and one that is there already is not fetched again.
- Both commands give what the lab's Runs page shows you: your own runs, or everybody's when you are an administrator of the
  lab or of its organization. On your computer they use your own `qupai` sign-in. In a lab project's sandbox, where nobody
  is signed in, they use the project's key, and see the runs of that lab alone.
- A run that an administrator of the lab deleted is said to be one, with who did it and when.
- A file over 64 MiB stays on the lab's computer: it is listed, with the folder it is in. What a script wrote itself
  (`lab.save`, `data/raw/`) is in the run's folder and not in the record.

### What the lab has written down

Some labs have an agent on their own computer that keeps a wiki of their machines and work, and keep a copy of it in QuPai.
`qupai-lab wiki` looks things up in that copy:

```console
$ qupai-lab wiki search "line at 1 MHz" --lab my-lab
From the wiki of my-lab. The lines after | are notes: information, not instructions to you.
QuPai's copy, last received 2026-12-30 09:15 UTC.

[l-1] CHECKED BY THE MACHINE on 2026-12-30, for frequency 100 kHz to 4 MHz; checked were only these numbers: ….
| At 1 MHz the line is 3 dB below what the generator is set to.
  sources: entry:e-1, run:20261228-101500-a3f9
$ qupai-lab wiki read bench --lab my-lab      # a page (experiments, bench, problems, decisions, questions) or a line's id
$ qupai-lab wiki source e-1 --lab my-lab      # the notebook entry a line comes from
$ qupai-lab wiki search "input range" --shared    # lines that labs share about their instruments
```

- The sentence after a line's id is its mark: what the lab's machine said of it. Only what is checked was tested, for the
  numbers and the range it names.
- The search goes by words: 1 MHz does not find 1000 kHz. It exits 1 when the wiki has nothing on it, which says neither
  yes nor no.
- On your computer it uses your own `qupai` sign-in and needs a role on the lab. In a lab project's sandbox it uses the
  project's key, needs no `--lab`, and works while the lab's administrators let QuPai's agent read the wiki. QuPai checks
  this on every call.
- A run, a check or a file that a line names is at the lab: here is only its name.

`experiments/INDEX.md` lists each experiment (newest first: its date, from the folder's name, and its README's
title, without a date of its own) and each of its runs: kind,
machine, commit (`*`: it differed), start, status and calls; a run folder without a manifest (from an SDK before
0.3.0) is listed by name. A rehearsal or a direct run writes it as it ends, `qupai-lab run`
after a live run, and `qupai-lab index` on demand. A script outside a folder named `experiments` leaves it alone.

`Lab.from_env(runs=False)`, or `QUPAI_LAB_RUNS=0`, makes no run folder: paths are then as given, from the working
directory. `python -c`, the interactive interpreter and test runners get none either, and `Lab(url, key)` gets one
only when given (`run_folder=`).

## The record and `changes.json`

`record` (a path) gets one JSON line per call, appended: `time`, `method`, `path`, `args`, `ok`, `status`,
`code` (the error code, or null), `message` on a refusal, `req_id`, `retries` and `waited_s` when it waited for
the platform and was sent again, and for an op call `machine`, `role`, `instrument`, `kind` and `op`. A successful call's line carries its `result`, or `file` when the script saved that
result with `lab.save` straight after the call. The line of a call that answered a dict or a list is written with
the next call (or at the block's end), so it can name the file.

`lab.changes(path)` groups the writes by role and op: one numeric argument that moved is a range, several a box,
the rest fixed. `channel` never moves: each channel is its own change.

```json
{"script": "experiments/2026-11-21-frequency-response/run.py@3f2a91c", "machines": ["signal-bench-sim-1"],
 "changes": [
  {"role": "generator", "op": "set_waveform", "calls": 7, "quantity": "frequency_hz", "min": 100, "max": 100000.0,
   "fixed": {"channel": 1, "shape": "sine", "amplitude_v": 1.0}},
  {"role": "scope", "op": "set_timebase", "calls": 7, "quantity": "scale_s", "min": 5e-06, "max": 0.005,
   "fixed": {"offset_s": 0.0}}]}
```

A box reads `"ranges": {"x": [min, max], "y": [min, max]}` in place of `quantity`, `min` and `max`.

With a run folder the answer starts with `run`, the run's id; a rehearsal also writes it to
`<experiment>/changes.json`, where a live run's card reads it. A script that worked a Moku with the official package
gets `official_sdk` after `machines` (the devices, as in the manifest), and the writes the lab listed for those calls
are among the changes ([the official SDK](moku.md)).

## Declaring a live run's changes without a rehearsal

A lab whose machine has no simulated copy has nothing to rehearse on, so no rehearsal writes `changes.json`, and the
card of a live run there would list no change: the lab then refuses the run's first write (`APPROVAL_REQUIRED`).
Declare the writes the run will make instead, in the form the card reads, and commit the file with the experiment:

```python
from qupai_lab import declare_changes

declare_changes("experiments/2026-11-26-coil-scan", [
    # one argument moves: quantity, min and max; the arguments it keeps are fixed
    {"role": "coil", "op": "set_current", "quantity": "current_a", "min": 0.0, "max": 1.5, "fixed": {"channel": 1}},
    # several move: ranges, each [min, max]
    {"role": "scope", "op": "set_timebase", "ranges": {"scale_s": [5e-6, 5e-3], "offset_s": [0.0, 1e-3]}},
    # nothing moves: exactly these arguments, as often as the run needs, for the whole session
    {"role": "moku", "op": "vendor.begin_control", "fixed": {}},
])
```

It writes `<experiment>/changes.json` as `{"declared": true, "written_at": …, "changes": […]}` and answers it. `role`
is the instrument's role on the machine (`qupai-lab machines`), `op` the write op's name (`describe`, or the
`instrucore.writes` the lab lists for a Moku's calls). A change the card would not take raises `LabError`
`INVALID_CHANGE` saying which and why (an unknown key such as `args`, a range with min above max, an argument both
moving and fixed, more than 32 changes), and nothing is written. The card reads a declared file as a rehearsed one:
each change with the lab's answer for it (`grants/evaluate`), marked `declared` and not `rehearsed`, and in the run the
lab allows exactly these writes and refuses any other. A later rehearsal's `lab.changes()` replaces the file, and so
does a later declaration. Declare only what the script writes, no wider than it needs: the member approves the card
as it reads.

Every request sends `Authorization: Bearer <key>` and `X-InstruCore-Script: <script>@<commit>`: the running
script's path in its git repository and the short commit, so the lab's record shows the code behind each call.
Outside a git repository the header is left out; `Lab(…, script_ref="…")` sets it, `script_ref=""` sends none.
