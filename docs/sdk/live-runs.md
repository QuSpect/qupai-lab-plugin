# Live runs

A live run is one execution of an experiment's script on a live machine, approved by the member first. This page says
what `qupai-lab run` does, what becomes of a run whose session ends early, and what a run tells QuPai as it goes.

When the member approves a live run (QuPai's `lab_run`, or Run on an experiment folder), QuPai writes the run's key
file into the place's repository and starts, in the repository's root:

```
qupai-lab run --key-file .qupai/runs/<run>/key.env --commit <sha> experiments/2026-11-21-freq signal-bench
```

1. It reads `QUPAI_LAB_URL`, `QUPAI_LAB_KEY` (the run's key), `QUPAI_LAB_RUN` (the run's id) and
   `QUPAI_LAB_RUN_MACHINE` from the key file (`KEY=VALUE` lines) and deletes it at once, whatever it holds. The
   machine must be the one named on the command line.
2. It checks the commit out into `/tmp/qupai-run-<run>` (`git worktree add --detach`, in the repository found from
   the working directory). Any committed `data/`, `figures/`, `calls.jsonl` and `changes.json` beside `run.py` (a
   rehearsal's, from before run folders) are removed from that checkout, so what the run keeps is its own.
3. It runs `python run.py <machine>` in `<checkout>/<experiment>` with the Python it runs in, with the four
   settings in place of any other `QUPAI_*` variable and `PYTHONUNBUFFERED=1`. The script's output is the
   command's own, as it is printed, and is also kept as the run's `output.log` (stdout and stderr, the first
   MiB). The script's `Lab.from_env()` gets the run's key and its run folder (`runs/<run>/`), and
   `lab.machine(<machine>)` holds the live machine
   ([what holds a machine](machines.md#what-holds-a-machine)).
4. When the script ends it copies the run folder, and any `data/`, `figures/`, `calls.jsonl` and `changes.json`
   the script wrote beside `run.py` itself, to `<experiment>/runs/<run>/` in the repository. The manifest gets
   the approved commit, the exit code and the status from it, and for a script that did not end well the last
   lines of its stderr as `error` unless the SDK said why already (a short manifest is written when the script left
   none), `experiments/INDEX.md` is written again, and the checkout is removed, also when the script failed.
5. It prints the run's answer as the last line of its stdout, one JSON object, which QuPai's Runtime hands the run's
   job as its output: `{"run": "<run>", "status": "ended" | "failed" | "stopped", "exit_code": n, "error": "…" | null}`
   (`error`: why it did not end well). It exits with the script's exit code (128 + the signal's number when a signal
   ended the script; 1 when the script exited 0 although the run's session ended while it ran).

SIGTERM and SIGINT are passed to the script, which releases the machine and exits; a script that has not ended
20 s later is killed. What it left is still copied and the checkout removed. A run that cannot start (a key file
without the four settings, another machine, no repository, no such commit, no `run.py` in the experiment at that
commit) says why on stderr and in its answer (`"error": "the run could not start: …"`) and exits with 2, after
deleting the key file.

## When the run's session ends while it runs

The run's session is the run's while its block runs, and only the lab ends it early: someone who may end it (the
member from the bench page, the lab's admin), or the lab itself at the run's longest time or after the session's idle
limit. The lab then refuses the run's next write, and every call of the official `moku` package, with `BENCH_NOT_HELD`
(`SESSION_REQUIRED` on a copy, `BENCH_HELD` or `MACHINE_IN_SESSION` once another holds it). Inside a run the SDK looks
at the machine on such a refusal, and when the session there is no longer the run's, the run stops at once:

- It says why on stderr, in a sentence the manifest keeps as `error` (and the machine as `ended`, the run as
  `session_ended`): the machine, since when the run held it, what ended it as far as the run can tell (its longest
  time, its idle limit, or someone other than the run: the bench page or the lab's admin), when the lab refused, and
  who holds the machine now when someone does.
- It tells QuPai `held` 0 and `session_ended` (below), and raises `RunSessionEnded`, a `SystemExit` with exit status 1,
  so `except Exception` (or `except LabError`) does not catch it; from the `moku` package's calls, it is raised in the
  script's main thread as a signal is. Every later call through the same `Lab` raises it again without reaching the
  lab, and the `moku` stand-in refuses every later call (`SESSION_ENDED`) but handing the Moku back.
- The block's end ends nothing: the session is not the run's to end. The manifest's `status` is `failed`, and
  `qupai-lab run` fails the run (exit 1) even when the script caught the exception and exited 0.

A refusal while the session there is still the run's is the lab's own, raised as `LabError` as always.

**Putting the run's settings back** (0.6.1). A script that changes a setting puts it back in a `finally` inside the
machine's block. When the session ended under the run, a call on the run's machine that the script makes while it
stops (in a `finally`, an `except` or a `with` block's exit, as `RunSessionEnded` or the script's own error goes by)
is its clean-up, and the SDK lets it through a session the run takes for it, once, when:

- the machine's block is still open (a clean-up after the block finds it ended),
- the session did not end at the run's longest time (the run's approved time is over then),
- and the machine is free and nobody waits for it (`GET /v1/machines/<id>`: no `session`, an empty `queue`).

That session is `{"purpose": "run <id>: putting back its settings", "queue": false, "max_s": 120}` (the lab gives the
smaller of that and its own limits), the lab checks the run's key and its approved changes in it as in the run, and the
block's end ends it. Otherwise each such call reaches nothing and raises `LabError` `NOT_PUT_BACK`, saying why, so the
script's `except LabError` goes on with the rest of its clean-up. A call outside a handler still raises
`RunSessionEnded` without reaching the lab: a script that swallows the end and carries on with its scan takes nothing.
The official `moku` package's calls after the end are refused by its stand-in as before: put a Moku's settings back
with the lab's own ops (`m.role(...).write(...)`).

The manifest's `restore` says what became of the run's settings: `machine`, `session` (the one taken to put them back,
or null) and `why_not` (why none could be taken), `after_end` (each change of the clean-up after the end: its `role`,
`op` and `args`, `put_back`, and `why` when it did not reach the instrument; for the `moku` package, its `device` and
`call`), and `left_set`, what the run set on the machine and did not put back: the last write of each setting (by role,
op and the argument that says which: `channel`, `slot`, `output`, `port`, `axis`, `index`, `input`, `source`). The
`error` adds what was put back, what did not reach the machine and why, and what is still set, so the run's answer and
its job say it too.

## Points for QuPai (`QUPAI_METRIC`)

Inside a run (`QUPAI_LAB_RUN` set) the SDK prints the run's progress on stdout as lines QuPai's Runtime takes from
a background job's output, one point each:

```
QUPAI_METRIC {"key": "queue_position", "value": 2}
QUPAI_METRIC {"key": "held", "value": 1}
QUPAI_METRIC {"key": "held_since", "value": 1795670719.0}
QUPAI_METRIC {"key": "calls", "value": 14}
QUPAI_METRIC {"key": "held", "value": 0}
```

| Key | When |
| --- | --- |
| `queue_position` | The request's position in the machine's queue, when it is queued and each time it moves |
| `held` | 1 when the run's session starts, 0 when it is released or ended while the run ran |
| `held_since` | With `held` 1: when the session started, as the lab says (`started_at`), in seconds since the epoch |
| `calls` | The instrument calls made so far (reads, writes and checks, refused ones too), at most every 5 s, and when the session is released or ended and the script exits |
| `session_ended` | When the run learned that its session ended while it ran, not by the run (seconds since the epoch; [above](#when-the-runs-session-ends-while-it-runs)) |

They are the run's own machine's: a simulated copy the run's script holds tells nothing. Outside a run nothing is
printed on stdout but the runner's answer.
