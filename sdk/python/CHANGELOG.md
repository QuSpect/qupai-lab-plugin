# Changelog: the Lab SDK (`qupai-lab`)

## [0.12.0](https://github.com/QuSpect/qupai-lab-plugin/compare/sdk-v0.11.0...sdk-v0.12.0) (2026-12-26)


### Features

* **sdk:** qupai-lab runs lists a lab's past runs, and a lab project reads them with its key ([6ebaa06](https://github.com/QuSpect/qupai-lab-plugin/commit/6ebaa067c9c21d59dce81b371394fd879de42f2f))
* **sdk:** qupai-lab runs lists a lab's past runs, and a lab project reads them with its key ([c5978cd](https://github.com/QuSpect/qupai-lab-plugin/commit/c5978cd4cb12fbbfc1abbd42f3fb5b4cc28decd1))
* **sdk:** readings says when a run was deleted, by whom and when ([07340bb](https://github.com/QuSpect/qupai-lab-plugin/commit/07340bb059452ac93f8e48aa5508f1a31ec55483))

## [0.11.0](https://github.com/QuSpect/qupai-lab-plugin/compare/sdk-v0.10.0...sdk-v0.11.0) (2026-12-25)


### Features

* **sdk:** a script says when it has finished with a session it did not begin ([134bd82](https://github.com/QuSpect/qupai-lab-plugin/commit/134bd825736184b3c7c502f7e928ea4bd9f5a66c))
* **sdk:** a script says when it has finished with a session it did not begin ([debb922](https://github.com/QuSpect/qupai-lab-plugin/commit/debb9223eb87256da694baa8652bcf6e159b1574))
* **sdk:** a script says which process it is, and a person's release names the session ([6af2874](https://github.com/QuSpect/qupai-lab-plugin/commit/6af287452be00569a77d2bbdf1552fdbe7f7cd92))


### Bug Fixes

* **sdk:** a script that leaves is heard, whatever its last write did, and its children count as its own ([a67117a](https://github.com/QuSpect/qupai-lab-plugin/commit/a67117aced9d2351df098acf1024ecaf81772efb))
* **sdk:** the messages name qupai ask &lt;lab&gt; ([#31](https://github.com/QuSpect/qupai-lab-plugin/issues/31)) ([70ec7ce](https://github.com/QuSpect/qupai-lab-plugin/commit/70ec7cec2090adfd6af3d99bef23a8b8f039cb67))

## [0.10.0](https://github.com/QuSpect/qupai-lab-plugin/compare/sdk-v0.9.0...sdk-v0.10.0) (2026-12-24)

`pip install --upgrade qupai-lab` brings it. A QuPai sandbox has a version of its own.

**New: a run's raw readings on your own computer**

- `qupai-lab readings RUN` lists what the lab's computer kept of a run: every call with its full answer. RUN is the
  run's folder, a live run's id or a session's id. `--get` fetches the files, all or some, and checks each one against
  its checksum.
- It works with your own `qupai` sign-in and shows what the lab's Runs page shows you. In a project's sandbox there is
  no such sign-in; there it says which page to open.

**Repairs**

- **Calls stay at the address you signed in to.** The SDK follows a redirect only on the same host, so your key goes
  nowhere else. Any other redirect is the new error `MOVED`, which says where it leads.
- **When an answer breaks off, the error says what is known:** whether the call was not sent, or may have been done
  and is worth a look before you send it again. A question is asked again by itself, a call that changes something is
  not.

## 0.9.0

On a person's own linked computer (`qupai link`, the `qupai` command from its release after v0.8.42) the link's
service serves a lab socket, as a lab workstation's door does. A lab call through it carries the computer's name and a
signature made with the computer's key, so QuPai can say through which computer a lab is worked: the staff console's
graph then draws the person, their computer and the lab. It grants nothing.

- **`Lab.from_qupai` finds the link's socket by itself**: `qupai/link/lab.sock` in the configuration directory, the
  folder the command uses. Before, only `QUPAI_WORKSTATION_LAB_SOCKET` named it, and a terminal the person opened
  themselves, or one the Deck started without that variable, called directly and unnamed.
- **A link that is off never stops a call.** When the link's socket does not take a connection within half a second
  (the link's service is not running, or a terminal outlived it), the call goes directly at once. Before, a variable
  naming a dead socket made `from_qupai` wait up to five minutes and then fail. A workstation's door that does not
  answer is waited for as before: only through it does the workstation's grant count.
- A workstation's door is used before a link's socket on a computer that has both. Nothing changes on a lab
  workstation, in a sandbox, or for a `Lab(url, key)` made by hand.

## 0.8.1

On a lab workstation, 2026-12-04, updating the seat reinstalled `qupai-lab[moku]==0.8.0`, whose extra pinned
`moku==4.3.0.1`: it took the workstation's `moku` from 4.4.0.0 back to 4.3.0.1, while its Mokus run MokuOS 4.4, which
needs the 4.4 package. Nothing had failed yet; the member's agent was about to use the datalogger through `m.moku()`.

- **The `moku` extra is a range, `moku>=4.3.0.1,<4.5`**: an install keeps the package a computer has, and a new one
  gets the newest 4.4. The tests run with both generations, as before.
- **A Moku's streams go through the lab** (InstruCore's Moku plugin 1.7.0, instrucore-plugin-moku#3). The README
  no longer says streaming bypasses it: the package's `get_stream_data` and `stream_to_file` run `mokucli` against
  the stand-in's address, mokucli reads `GET /api/v2/render` and `POST /api/v2/get_chunk`, and the stand-in, which
  passes every `/api/…` call on, passes both on and their answers back as they came. It says what this computer
  needs (`mokucli`, at least 4.0.1), that a stream is read only in the hold that started it, and the rate through the
  network. No code changes: a test now shows the stand-in passing a chunk's bytes, an empty chunk, the render graph
  and a refusal's own status back unchanged.

## 0.8.0

On a lab workstation, 2026-12-04, a member's script that held a lab's bench hung while it stopped and kept the
bench held. The member's agent ended the session with the lab's MCP `end_session`. A workstation that works a lab
through this SDK alone (0.7.0) had no way to do that: `Machine.release()` ends only the hold of its own block.

- **`Lab.release(machine, *, reason="")`** ends your own session on a machine (public or internal id), as the lab's
  MCP `end_session` does: `POST /v1/machines/<id>/sessions/end` with the reason `qupai-lab release[: reason]` (256
  characters at most). It looks first: a free machine answers None (said on stderr), and a session that is not the
  caller's account's (the machine reference's `session.mine`, InstruCore 0.2.0 on) is refused with `NOT_YOURS`,
  naming the holder as the lab may, without asking the lab to end it, also for the lab's admin. An unknown machine's
  `NOT_FOUND` names the machines, as `describe`'s does. A session that ended before the end was asked answers None.
  It answers the lab's record of the ended session (`restores`, `restore`). In a script's record only the end is a
  line, not the looks.
- **`qupai-lab release <machine>`**, `--reason`, `--json`, `--lab`: the same from a shell; it says whether the lab
  put the settings back and whether they matched, or that they stay as they are, and that a run whose session it
  was stops. Exit 0 when the session ended or there was none, 1 when refused.
- The README says when to use it: a detached run that was killed or does not end after SIGTERM.
- Nothing else changes: every existing call, its arguments and its answers are as in 0.7.0.

## 0.7.0

Agents with a shell (Codex, Claude Code on a lab workstation) work a lab through this SDK alone, without the lab's MCP
tools (the owner, 2026-12-02). What they still needed MCP for was looking at what a machine can do.

- **`Lab.describe(machine=None, instrument=None, full=False)`**: a machine's or an instrument's reference
  (InstruCore's `mhs-reference/0`) from `GET /v1/machines/<id>/reference` or `/v1/instruments/<id>/reference`, as the
  lab's MCP `describe` gives it. A machine's is its index unless `full`: each instrument's ops (doc, args), limits,
  notes and facts, health and the session, and of `access` the ops refused to the caller; each op's JSON Schemas and
  an instrument's capabilities, limit views and execution contract are left out, named in `held_back`, and
  `before_operating` says when an instrument's steps must be read first. Give exactly one of machine or instrument
  (`INVALID_ARGS` names the machines); an unknown machine's `NOT_FOUND` names them too. A read: no session, nothing
  held; it works wherever the SDK reaches a lab (`from_env`, `from_qupai` through the gateway, a workstation's door,
  `Lab(url, key)`).
- **`qupai-lab describe <machine>`**, `--instrument <id>`, `--full`, `--json`, `--lab`: the same as short lines,
  each op as `read|write op(arg: type unit [min..max] = default) — doc`, where the range is the one that applies to
  the caller (`access.tier`), then the limits, the ops denied and those refused to the caller.
- Nothing else changes: every existing call, its arguments and its answers are as in 0.6.4.

## 0.6.4

On a lab workstation, 2026-12-01, the platform was updated while a member's scripts worked a lab's bench. The
gateway answered some calls `503` ("UNAVAILABLE: The service is unreachable; retry shortly", no `Retry-After`) for a
few seconds at a time. The scripts raised, and two hour-long runs stopped half way and were measured again. The
member's agent then wrote its own retry around every call. Every one of those runs' manifests said
`kind: rehearsal` and `machines: []`, though each worked the live bench.

- **A restart is waited out.** A call that never reached the lab is sent again whatever it is, a write included:
  - the gateway's `503` `unavailable` with `forwarded: false` (qupai-gateway, 2026-12-02: it could not connect to the
    lab);
  - a connection the SDK could not open (refused, the door's socket gone, no route, a name that does not resolve).

  A call that may be sent again (a GET, a `read` or `check` op, a session's start, renewal and end) is also sent
  again when the way to the lab broke after it may have left: the gateway's `503` `unavailable` with or without
  `Retry-After`, a proxy's `502`, `503` or `504` (a page that is neither InstruCore's nor the gateway's, such as the
  workstation door's), or a connection that broke before the answer. Before, it was sent again only after a `503`
  that named a `Retry-After`. The waits, their bounds (5 minutes in all per call) and what is said on stderr are
  0.6.2's; a connection that never opened is said as "the platform could not be reached". A write that may have
  reached the lab is still never sent twice. InstruCore's own `502`–`504` (`DEVICE_ERROR`, `DEVICE_OFFLINE`,
  `DEVICE_TIMEOUT`) and a call that timed out still raise at once.
- `Lab.from_qupai`'s first question (`GET /v1/me/lab-access`) waits out a restart the same way. It raised at once
  when the platform could not be reached; now it says so once and waits, 5 minutes at most.
- The gateway's problem document's `forwarded` member is kept in `LabError.detail`; a connection that failed says
  `sent: false` (never opened) or `broke: true` in its `UNREACHABLE` error's `detail`.
- **A direct run says so.** A run of `Lab.from_qupai` (a lab workstation, or anywhere with a grant) is
  `kind: direct`, not `rehearsal`; `experiments/INDEX.md` counts direct runs apart.
- **A raw call's machine is in the manifest.** `lab.request` on an instrument's op notes the instrument's machine in
  the manifest's `machines` once, as the lab lists it, with `held: false`. It asks the lab's machine list once per
  script, unrecorded, and never waits for it. A machine a block of the script holds is not noted twice.
- `simulated` is judged from every machine the run worked, held or not. A run that worked a live machine it did not
  hold was `simulated: null` when it held nothing, or `true` beside a simulated copy; it is now `false`.

## 0.6.3

On a lab workstation, 2026-11-27 to 2026-11-29, a member's scripts worked the bench for three days through
`lab.request("POST", "/v1/instruments/<id>/read|write/<op>", …)`, and every run's manifest said `calls: 0`.

- `lab.request` on an instrument's op (`/v1/instruments/<id>/read|write|check/<op>`) counts in the run's `calls`
  (the manifest, and a live run's `QUPAI_METRIC` `calls`), a refused call too, as a role's calls (`Instrument.read`,
  `write`, `check`) always did. Other routes still don't count. A role's call is still counted once.

## 0.6.2

On a lab workstation, 2026-11-26, QuPai's gateway answered every call `429 Too Many Requests` ("too many requests
from this address", `Retry-After: 60`) for about 30 s after a burst of calls; a script working a lab's bench
raised, and its clean-up failed too. Another run printed nothing for 8 minutes while it waited, until it was killed.

- The platform's `429`, and a `503` that names a `Retry-After`, is waited for and the same call sent again when that
  is safe: every GET (the machine list, a machine, a queue request), an instrument's `read` and `check` ops, a
  session's start, renewal and end, withdrawing a queue request; and a write after the gateway's own `429`
  (`urn:qupai:problem:rate`), which it answers before the call reaches the lab (qupai-gateway's REST door: the
  address's calls per minute and the member's calls to the lab; InstruCore answers no `429`). A write refused any
  other way is never sent twice. Each wait is the `Retry-After` named (seconds or an HTTP date), else 2 s doubling;
  at least 1 s and at most 60 s each, 5 minutes in all per call (it was 5 tries, 2 s apart without a header, and a
  write was sent again after any `429`). The first wait of a call is said once on stderr ("rate-limited by the
  platform; waiting 1 min, then asking again (…)"), and so is giving up. The record's line gets `retries` and
  `waited_s`, the raised error's `detail` too, and the manifest counts the waits (`rate_limited`). A signal while a
  session's start waits stops the script at once (`stop.unshielded`): nothing was started.
- `Lab.from_qupai`'s first question (`GET /v1/me/lab-access`) waits the same way; it raised at the first `429`.
- The official `moku` package's calls (`m.moku()`): the stand-in waits for the gateway's `429` and sends the call
  again while the waits fit in 20 s, under the package's own read timeout, and while the package still waits;
  otherwise the package gets the refusal in the Moku's envelope (`RATE`, with the platform's sentence) instead of
  "Unknown exception. Status code: 429", said once on stderr.
- A block that waits in its machine's queue says so: on stderr, what it waits for when it starts waiting (who holds
  the machine and since when, and when its session ends at the latest, or how many copies of a pool are free; its
  place in the queue), a line when its place moves, `still waiting for <machine> (4 min 30 s): position 1; held by …`
  every 30 s (the holder looked up again), and when it holds the machine. The manifest keeps each wait in `waits` as
  it goes (`machine`, `for`, `since`, `position`, `holder`, `lab_said`, `waited_s`, `until`, `outcome`). Its looks at
  the queue keep their backoff (2 s, then up to every 15 s while its place does not move).
- The README says how to start a long run on a lab workstation detached (`lab-detach`, else `nohup` in its own
  session), follow its log and stop it with SIGTERM; so does the `lab-operator` skill (plugin 0.1.5).

## 0.6.1

- A live run whose session ended under it (the member released the bench from the bench page, or the lab ended it
  after its idle limit) puts back what its clean-up can. A call on the run's machine that the script makes while it
  stops (in a `finally`, an `except` or a `with` block's exit, as `RunSessionEnded` or its own error goes by) goes
  through a session the run takes for that, `{"purpose": "run <id>: putting back its settings", "queue": false,
  "max_s": 120}`, once and only while the machine's block is open, the machine is free, nobody waits for it and the
  run's longest time is not over; the block's end ends it. The lab checks the run's key and its card as in the run.
  Otherwise the call reaches nothing and raises `LabError` `NOT_PUT_BACK` saying why (who holds the machine now,
  someone waiting, the run's longest time, the block already ended), so the script's own `except LabError` goes on
  with the rest of its clean-up. A script that swallows the end and carries on outside a handler still reaches
  nothing (`RunSessionEnded`, as in 0.6.0). On a lab, 2026-11-26, a run's `finally` could not put the Moku's input
  back (`BENCH_NOT_HELD`) and left it on DC / 400 mVpp, twice.
- The manifest's `restore` says what became of the run's settings: the `session` taken to put them back (or
  `why_not`), each change of the clean-up after the end (`after_end`, with `put_back` and, when it did not reach the
  instrument, `why`; the official `moku` package's calls the stand-in refused that would have changed something are
  listed too), and `left_set`, what the run set on the machine and did not put back (the last write of each setting,
  by role, op and the argument that says which: `channel`, `slot`, `output`, …). Its `error`, and so the run's answer
  and job, adds a sentence on each: what was put back, what did not reach the machine and why, and what is still set.

## 0.6.0

- A live run tells QuPai `held_since` (when its session started, as the lab says) with `held` 1, so the run's job
  says it holds the bench since then. `held` and `queue_position` are the run's own machine's only: a simulated copy
  the run's script holds no longer toggles them.
- A live run whose session ended while it ran, not by the run (the member released it from the bench page on
  2026-11-26 while the run wrote; the run carried on into refusals), now stops at once. On the lab's refusal
  (`BENCH_NOT_HELD`, `SESSION_REQUIRED`, `BENCH_HELD`, `MACHINE_IN_SESSION`, also for the `moku` package's calls)
  the SDK looks at the machine, and when the session is no longer the run's it says why (its longest time, its idle
  limit, or someone other than the run; when the lab refused; who holds it now), keeps that as the manifest's `error`,
  tells QuPai `held` 0 and `session_ended`, and raises `RunSessionEnded` (a `SystemExit`, exit status 1, in the main
  thread for the `moku` package's calls). Later calls raise it again without reaching the lab; the block's end ends
  nothing. `qupai-lab run` fails such a run even when the script caught it and exited 0.
- `qupai-lab run` prints the run's answer as its last line, `{"run", "status", "exit_code", "error"}`, which QuPai's
  Runtime hands the run's job as its output: the job then says why a run failed or could not start.
- `declare_changes(experiment, changes)` writes `<experiment>/changes.json` with a live run's changes declared
  rather than rehearsed (`"declared": true`), checked against what the card takes (`INVALID_CHANGE`): for a lab with no
  simulated copy, whose run's card was empty and whose first write the lab refused (`APPROVAL_REQUIRED`,
  2026-11-26).

## 0.5.0

- `Lab.from_qupai("my-lab")` works a lab outside QuPai with the person's own `qupai` sign-in, with no `.env`
  (direct lab access, DL8). It reads the sign-in `qupai login` keeps (`QUPAI_CREDENTIALS`, else
  `qupai/credentials.json` in the user's configuration directory: its `server` and `api_key`; the key is never
  printed), asks the platform which labs the person may work directly from where they are
  (`GET /v1/me/lab-access`), and speaks InstruCore's REST API at `<platform>/rest/<listing>/` with the person's key
  (`QUPAI_GATEWAY` names another gateway). A lab not listed raises `NO_DIRECT_ACCESS`, naming the labs the person may
  work directly and saying that asking the lab's agent is the way for the others; no sign-in, or a device sign-in
  without a key, raises `NOT_SIGNED_IN`; a platform without the route, `NOT_OFFERED`.
- On a lab workstation every call goes through the workstation's door, HTTP over the Unix socket
  `QUPAI_WORKSTATION_LAB_SOCKET`, else `/Library/QuPai/workstation/lab.sock` when it exists, `m.moku()`'s included.
  `Lab(url, key, unix_socket=…)` sends any `Lab`'s requests through such a socket.
- A lab worked directly holds a live machine in `with lab.machine(…)` as the person's own session
  (`{"purpose": …, "queue": true}`, waiting in the queue), so the same experiment code runs on the workstation and
  as a live run in a QuPai sandbox. A session the person already held when the block began stays held at its end.
  `Lab(…, direct=True)` asks for the same. In a sandbox nothing changes: a live machine is held only for its run.
- `qupai-lab machines --lab <lab>` lists a lab worked this way. The manifest's `lab` names the listing of a
  `/rest/<listing>` address too.

## 0.4.2

- `m.moku(device)` works with the official `moku` package 4.4.0.0 as well as 4.3.0.1. The package now talks to a
  local stand-in for the Moku (`qupai_lab.moku_forward`, one per device until the block ends), which passes every
  call on to `<lab>/v1/moku/<machine>/<device>/api/…` with this Lab's key, script header and user agent and keeps the
  writes the lab lists. 4.4's fast transport kept only the host and port of the address it was given and sent no
  headers, so its calls missed the lab (`MissingApiServer` on a lab's MokuOS 4.4 Pro, 2026-11-24).
  `m.moku()` answers `ip` (`127.0.0.1:<port>`), `manage_bitstreams=False`, `session_trust_env=False` and
  `session_proxies={}`; `session_headers` and `session_hooks` are gone. It sets `MOKU_API_DISABLE_BITSTREAM_MANAGEMENT=1`,
  which 4.4 reads in place of `manage_bitstreams`. Needs InstruCore 0.27.1 for 4.4's calls (its `client_name` and
  its two questions before a deploy).
- A lab at an https address works too (the stand-in makes the call); `HTTP_ONLY` is gone, an address that is not
  http(s) raises `INVALID_URL`. `moku_address` is now `moku_target` (the full URL of the lab's endpoint).

## 0.4.1

- A rehearsal's `changes.json` lists the writes code made with the official `moku` package (`m.moku()`), so a live
  run's card can approve them. Before, it left them out and every such write of a live run was refused
  `APPROVAL_REQUIRED`. `m.moku()` gives the package a response hook (`session_hooks`), which reads the writes the
  lab lists in each answer (`instrucore.writes`: instrument, op and arguments, exactly as the lab matches a run's
  permission; InstruCore 0.26.2 on) and keeps them under the instrument's role on the machine. A lab whose answers
  list none is said once on stderr, and `official_sdk` gets `"writes_listed": false`.
- `qupai-lab run` keeps the script's stdout and stderr as the run's `output.log` (the first MiB), still passing them
  on as before, and a run that did not end well gets the last lines of its stderr in the manifest (`error`).
  Before, a failed run's folder did not say why it failed.

## 0.4.0

- `m.moku(device)`: the keyword arguments for the official `moku` package on a Moku of the machine in the block,
  so its instruments, `MultiInstrument` and `Moku` work through the lab as at the device:
  `SpectrumAnalyzer(**m.moku("moku"))`. `ip` is the lab's address without `http://` plus
  `/v1/moku/<machine>/<device>`, where `<machine>` is the machine in the block by its public id (the live machine, or
  the simulated copy held); `session_headers` are this `Lab`'s `Authorization`, `X-InstruCore-Script` and
  `User-Agent`, a new dict each call; `manage_bitstreams=False`. It calls nothing. A lab at an https address raises `HTTP_ONLY` (the package speaks
  http only); a machine or device id that is not letters, digits, `_` and `-` raises `INVALID_MACHINE` or
  `INVALID_DEVICE`.
- The run's manifest names each device worked this way (`official_sdk`: `package`, `version`, `machine`, `device`)
  and the package's version (`versions.moku`); `changes.json` carries the same when there is any. The lab records
  the package's calls; this SDK's record, `calls` and changes do not.
- The extra `qupai-lab[moku]` installs `moku==4.3.0.1`; `qupai-lab` itself stays standard library only.

Earlier versions: the repository's history (`git log -- sdk/python`).
