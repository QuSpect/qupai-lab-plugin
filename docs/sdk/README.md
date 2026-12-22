# The Lab SDK

`qupai-lab` is a Python package for scripts that work a QuPai lab. Its [README](../../sdk/python/README.md) installs it
and shows a first script; these pages have the rest.

| Page | What it covers |
| --- | --- |
| [Where the lab is](connecting.md) | How a script finds its lab: in a lab project, at the lab PC, on a lab workstation, on your own computer with your `qupai` sign-in |
| [Writing a script](scripts.md) | Looking first (`machines`, `describe`), the calls, where a run's files go, the record and `changes.json`, declaring changes without a rehearsal |
| [Holding a machine](machines.md) | What a `with lab.machine(...)` block holds, waiting in a queue, long runs on a workstation, a session left held |
| [Live runs](live-runs.md) | `qupai-lab run`: what happens after a member approves a run, when its session ends early, the points it sends QuPai |
| [A Moku with the official SDK](moku.md) | `m.moku()`: the manufacturer's `moku` package through the lab |
| [Errors and waiting](errors.md) | `LabError` and its codes, what is sent again, and for how long |

What changed in each version is in the [changelog](../../sdk/python/CHANGELOG.md).
