<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/banner-dark.png">
  <img alt="qupai-lab-plugin: work with a QuPai lab from Claude Code, and the Lab SDK for scripts" src="docs/images/banner-light.png">
</picture>

# qupai-lab-plugin

Work a [QuPai](https://qupai.quspect.com) lab from your own computer. This repository holds two things for people whose
lab runs on QuPai: a **Claude Code plugin** that gives Claude the lab's instruments as tools and the rules for using
them, and the **Lab SDK** (`qupai-lab` on PyPI), a Python package for scripts that work the same lab.

**Status:** released and public. The plugin is at 0.1.8; the Lab SDK's versions are in
[its changelog](sdk/python/CHANGELOG.md).

## Who can use it

Both reach the lab's instruments directly, from outside QuPai. QuPai allows that only where its staff granted it: to
your account, or to the lab workstation you sit at. The grant gives a role on the lab, view or operate, and QuPai checks
it at every call.

Without a grant, ask the lab's own agent instead. It works the lab in QuPai, in your project, with QuPai's approvals:

```sh
npm install -g @quspect/qupai
qupai login
qupai ask -lab <lab id> "measure the T1 of the sample and plot it"
```

## Where it fits

```mermaid
flowchart LR
    CC["Claude Code<br/>with this plugin"] -- "MCP: /mcp/lab-&lt;lab id&gt;" --> G["QuPai's gateway<br/>sign-in, grant, role"]
    PY["Your script<br/>with the Lab SDK"] -- "REST: /rest/lab-&lt;lab id&gt;" --> G
    G --> IC["InstruCore on the lab's PC<br/>limits, sessions, the record"]
    IC --> I["The instruments"]
```

| Part | What it is |
| --- | --- |
| The `lab` tools | The lab PC's own MCP tools, served by InstruCore through QuPai: `machines`, `describe`, `read`, `write`, `sweep`, `measure` (a whole scan in one call), sessions, simulated copies |
| `lab-operator` skill | How Claude works a lab: look first, rehearse on a simulated copy, ask before writing to a real machine, never get around a limit, stop and say so when something looks wrong |
| `/qupai-lab:watch` | Opens the lab's page in QuPai, with its live view, in your browser; `/qupai-lab:watch <bench>` opens one bench |
| The Lab SDK | [`sdk/python`](sdk/python/README.md): simulated copies held for a block, instruments by role, a record of every call, live runs in the lab's queue, and a Moku through the lab with the manufacturer's own `moku` package |

The plugin runs nothing of its own and holds no secret. Claude Code calls QuPai with your sign-in, under your QuPai
deployment's terms.

## Quick start

**The plugin**, in Claude Code:

```
/plugin marketplace add QuSpect/qupai-lab-plugin
/plugin install qupai-lab@qupai-lab
```

It asks for three settings:

| Setting | Value |
| --- | --- |
| QuPai web address | `https://qupai.quspect.com` (the default) |
| QuPai gateway address | The address that serves `/mcp/`, without a trailing slash; for QuPai's own site, the web address |
| Lab id | The lab's id in QuPai, such as `my-lab` |

Then sign in once: `/mcp`, choose `plugin:qupai-lab:lab`, Authenticate. QuPai's own sign-in opens in your browser, and
Claude Code keeps it. Ask "what machines does the lab have?" to see that it works.

**The Lab SDK**, in a terminal:

```sh
pip install qupai-lab
qupai login                              # once, with the qupai command above
qupai-lab machines --lab <lab id>        # reads only: the lab's machines and who holds each
```

A first script is in [the SDK's README](sdk/python/README.md#quick-start).

## Configuration

Change the plugin's settings with `/plugin configure qupai-lab@qupai-lab`, or give them when you install from a shell:

```sh
claude plugin marketplace add QuSpect/qupai-lab-plugin
claude plugin install qupai-lab@qupai-lab --config gateway=https://<gateway> --config lab=<lab id>
```

The SDK reads your `qupai` sign-in, or a lab project's `.env`: [where the lab is](docs/sdk/connecting.md).

## What Claude can do on a lab

One lab PC may serve several benches of the lab, each a real machine of its own with its own instruments. `machines`
lists them by id (a lab with one bench calls it `bench`), and Claude names the one it works on.

- **View:** everything on a simulated copy; reading and watching the real machine.
- **Operate:** also holding the real machine in a session and writing to it. That is also how an instrument is turned
  off: a lab has no machine-wide stop.

A bench you hold no role on is not listed. The lab's limits hold for every caller, and every call shows on the lab's
live view, marked as an agent's.

## Layout

| Path | Holds |
| --- | --- |
| `.claude-plugin/` | The plugin's manifest (its settings and the `lab` MCP server) and its marketplace |
| `skills/` | `lab-operator` and `watch` |
| `sdk/python/` | The Lab SDK: the package, its tests and its changelog |
| `docs/` | The SDK's pages and the boundary |

## Development

```sh
claude plugin validate .          # the plugin
cd sdk/python && python3 -m venv .venv && .venv/bin/pip install -e ".[moku]" pytest && .venv/bin/pytest -q
```

The two are versioned apart: `version` in `.claude-plugin/plugin.json` for the plugin, and the SDK's own, released to
PyPI by merging its [release pull request](sdk/python/README.md#releasing).

## Documentation

- [The Lab SDK](sdk/python/README.md) and [its pages](docs/sdk/README.md): finding the lab, writing a script, holding a
  machine, live runs, a Moku with the official package, errors and waiting.
- [SDK changelog](sdk/python/CHANGELOG.md).
- [Boundary](docs/boundary.md): what this repository owns and what QuPai and the lab decide.

## License

MIT ([LICENSE](LICENSE))
