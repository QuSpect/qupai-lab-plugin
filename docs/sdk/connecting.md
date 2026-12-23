# Where the lab is

How a script finds its lab: a QuPai lab project, the lab PC, a lab workstation, your own computer.

## In a lab project, or at the lab PC

`Lab.from_env()` reads `QUPAI_LAB_URL` and `QUPAI_LAB_KEY` from the environment, else from the nearest `.env` up
from the working directory, else from `/workspace/project/.env`. In a QuPai lab project the project's `.env`
holds both: the lab's address at the sandbox door and the project key. At a lab PC, give InstruCore's address and
the token of an agent session signed in there: `Lab("http://127.0.0.1:59200", "ics_…")`. An installed InstruCore listens
on 59200, and a token lasts at most a week.

## Outside QuPai, with your own sign-in

`Lab.from_qupai("my-lab")` works a lab you may work directly, with no `.env`: a lab QuPai staff granted to your
account, or to the lab workstation you sit at (QuPai staff may work every lab). It takes `record` and `runs` as
`from_env` does, and the rest of the script is the same as in a QuPai sandbox, except that `lab.machine()` holds
a live machine for its block as your own session ([what holds a machine](machines.md#what-holds-a-machine)).

1. It reads your `qupai` sign-in (`qupai login`): the file `QUPAI_CREDENTIALS` names, else
   `qupai/credentials.json` in your configuration directory (`~/Library/Application Support` on macOS,
   `$XDG_CONFIG_HOME` or `~/.config` on Linux, `%AppData%` on Windows). Its `server` is the platform and its
   `api_key` your personal API key, which goes only into `Authorization` and is never printed or recorded. A device
   sign-in has no key: run `qupai login` again.
2. It asks the platform which labs you may work directly from where you are (`GET /v1/me/lab-access`) and finds the
   lab there, by its id (`my-lab`) or its listing (`lab-my-lab`). A lab it does not list raises
   `NO_DIRECT_ACCESS`, naming the labs you may work directly. For any other lab, ask its agent
   (`qupai ask -lab <lab> "…"`, or the `ask` tool of `qupai mcp`): the agent does the lab work in QuPai.
3. It speaks InstruCore's REST API at `<platform>/rest/<listing>/` with your key, as `Lab(url, key)` does
   (`QUPAI_GATEWAY` names another gateway, as for `qupai mcp`). QuPai's gateway checks your grant at every call, and
   the lab applies its own limits and roles, as for anyone.

**On a lab workstation** every call, the first question included, goes through the workstation's door: a local
socket, `QUPAI_WORKSTATION_LAB_SOCKET`, else `/Library/QuPai/workstation/lab.sock` when it exists. The door adds the
workstation's own credential, which no seat can read, so a grant to the workstation counts on the workstation and
nowhere else; your key on another machine carries no such grant. `m.moku()`'s calls take the same way.
`Lab(url, key, unix_socket=…)` sends a `Lab`'s requests through any such socket.

**On your own linked computer** (`qupai link`) the link's service serves the same kind of socket, `lab.sock` in the
link's folder (`qupai/link` in your configuration directory), and `Lab.from_qupai` uses it when it answers. It adds
your computer's name and a signature made with its key, so QuPai can say through which computer you work a lab; it
gives you nothing you did not have. When the link is off the calls go directly, at once.
