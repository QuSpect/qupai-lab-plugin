# QuPai Lab SDK (`qupai-lab`)

Work a QuPai lab's instruments from Python: the lab's machines, sessions on simulated copies, instruments by
role, the files an experiment keeps, and live runs in the lab's queue. One script runs in a QuPai lab project's
sandbox, at the lab PC, and outside QuPai with your own `qupai` sign-in on a lab you may work directly. It needs Python
3.10 or later and nothing beyond the standard library.

**Status:** released on [PyPI](https://pypi.org/project/qupai-lab/) and in use on real labs. The
[changelog](https://github.com/QuSpect/qupai-lab-plugin/blob/main/sdk/python/CHANGELOG.md) says what each version
changed.

## Install

```sh
pip install qupai-lab
pip install "qupai-lab[moku]"     # with the manufacturer's package for a Moku
```

A QuPai sandbox has it already. From a checkout of this repository: `pip install ./sdk/python`.

## Quick start

Look first. These commands only read:

```
$ qupai-lab machines
Lab http://door.example/lab/lab-sim
MACHINE               KIND       STATE        INSTRUMENTS BY ROLE
signal-bench-sim      pool       3 of 4 free
  signal-bench-sim-1  simulated  free         generator=signal_bench_sim_1_generator, scope=signal_bench_sim_1_scope
  …
$ qupai-lab describe signal-bench-sim-1     # its instruments' ops, units and limits, and who holds it
```

In a lab project they find the lab by themselves; outside QuPai, add `--lab <lab id>`. Then a script:

```python
import sys
from qupai_lab import Lab

lab = Lab.from_env()                           # outside QuPai: Lab.from_qupai("<lab id>")
with lab.machine(sys.argv[1]) as m:            # holds the machine for the block, and gives it back after an error too
    gen, scope = m.role("generator"), m.role("scope")
    rows = []
    for f in (100, 300, 1000, 3000):
        gen.write("set_waveform", channel=1, shape="sine", frequency_hz=f, amplitude_v=1.0)
        scope.write("set_timebase", scale_s=0.5 / f, offset_s=0.0)
        trace = scope.read("acquire", channel=1, points=2000)
        rows.append({"frequency_hz": f, **lab.save(f"data/raw/trace_{f}.json", trace)})
lab.table("data/response.csv", rows)
lab.changes("changes.json")                    # the writes above, for a live run's card
```

`python run.py signal-bench-sim` runs it on a free simulated copy and keeps its files in a run folder of its own. The lab
checks every write against its limits before it reaches an instrument.

| Command | Does |
| --- | --- |
| `qupai-lab machines` | Lists the lab's machines, who holds each, and its instruments by role |
| `qupai-lab describe <machine>` | What a machine or an instrument (`--instrument <id>`) can do, what limits it and how it is now |
| `qupai-lab release <machine>` | Ends your own session on a machine, one a killed or stuck script left held |
| `qupai-lab runs` | The lab's past runs, done by hand, by an agent or by a script: when, on which machine, whose and what for |
| `qupai-lab readings <run>` | A run's raw readings, as the lab's computer sent them to QuPai: lists them, `--get` fetches them |
| `qupai-lab wiki` | Searches and reads what a lab has written down, where it keeps a copy of its wiki in QuPai |
| `qupai-lab run` | A live run's script, as QuPai starts it after the member approved the run |
| `qupai-lab index` | Writes `experiments/INDEX.md` from the runs' manifests |

## Documentation

- [Where the lab is](https://github.com/QuSpect/qupai-lab-plugin/blob/main/docs/sdk/connecting.md): a lab project, the
  lab PC, a lab workstation, your own computer.
- [Writing a script](https://github.com/QuSpect/qupai-lab-plugin/blob/main/docs/sdk/scripts.md): every call, where a
  run's files go, the record and `changes.json`.
- [Holding a machine](https://github.com/QuSpect/qupai-lab-plugin/blob/main/docs/sdk/machines.md): queues, long runs, a
  session left held.
- [Live runs](https://github.com/QuSpect/qupai-lab-plugin/blob/main/docs/sdk/live-runs.md).
- [A Moku with the official SDK](https://github.com/QuSpect/qupai-lab-plugin/blob/main/docs/sdk/moku.md).
- [Errors and waiting](https://github.com/QuSpect/qupai-lab-plugin/blob/main/docs/sdk/errors.md).

## Development

### Tests

```sh
cd sdk/python
python3 -m venv .venv && .venv/bin/pip install -e ".[moku]" pytest
.venv/bin/pytest -q
```

They run against a fake InstruCore in a thread (`tests/test_direct.py`: the same fake as the platform's REST door,
over TCP and over a Unix socket as a workstation's door). `tests/test_moku_official.py` drives the official `moku`
package through `m.moku()` and is skipped when the package is not installed. `qupai-lab run`'s tests make git
repositories under the test's temporary folder and checkouts in `/tmp/qupai-run-<run>`, and send signals to scripts in
subprocesses. `tests/test_integration.py` also runs against a real InstruCore with a simulated pool when
`QUPAI_LAB_IT_URL` and `QUPAI_LAB_IT_KEY` (a read-write key) are set; `QUPAI_LAB_IT_POOL` picks the pool.

### Releasing

Merge the release pull request, "chore(main): release sdk X.Y.Z". The platform's `releases` workflow keeps it open while
there is something to release, with the version and the changelog written from the titles of the merged pull requests
(`fix: …` a patch, `feat: …` a minor version; squash-merge them). Edit its changelog last, since a later merge writes it
again. Merging it makes the tag `sdk-vX.Y.Z`, equal to `qupai_lab.__version__`. The tag runs
`.github/workflows/sdk-release.yml`: it tests the SDK on Python 3.10 and 3.13, builds the sdist and the wheel, checks the
tag against them, and publishes to PyPI through Trusted Publishing (no token is kept anywhere).

## License

MIT
