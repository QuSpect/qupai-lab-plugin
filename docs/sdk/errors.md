# Errors and waiting

A refusal raises `LabError`, with `code`, `message` (the lab's sentence as it sent it), `detail` and `status`
(the HTTP status, 0 when no answer came). It reads InstruCore's `{"error": {code, message, detail}}` and the QuPai
gateway's problem documents (`urn:qupai:problem:rate` becomes `RATE`, `invalid-key` `INVALID_KEY`).

## When the platform asks to wait

QuPai's gateway answers `429 Too Many Requests` before it passes a call on to the lab: too many calls from one
address in the minute (`Retry-After: 60`, until the minute ends; a lab workstation's seats share one address, MCP and
REST together), or too many of the member's calls to the lab. InstruCore answers no `429` itself. The SDK then waits
and sends the same call again, said once on stderr:

```
qupai-lab: rate-limited by the platform; waiting 1 min, then asking again (GET /v1/machines: Too many requests from this address; retry in a minute). One call waits 5 min at most
```

The way to the lab can be down for a moment too, while the platform, its gateway or the way to the lab's PC
restarts. The SDK waits that out the same way:

```
qupai-lab: the platform is unavailable for now (503); waiting 5 s, then asking again (POST /v1/instruments/moku/read/vendor.get_data: The service is unreachable; retry shortly). One call waits 5 min at most
```

- **What is sent again, whatever it is**: a call that never reached the lab. That is a call refused by the gateway's
  own `429` (its `urn:qupai:problem:rate` document), one the gateway could not connect to the lab for (its `503`
  `unavailable` with `forwarded: false`), and one the SDK could not open a connection for (refused, the door's
  socket gone, no route, a name that does not resolve).
- **What else is sent again**: a call that may be sent again whatever became of the first. That is every GET (the
  machine list, a machine, a queue request, a reference), an instrument's `read` and `check` ops, a session's
  start, renewal and end, and withdrawing a queue request. They are sent again after any `429`, after a `503` that
  names a `Retry-After`, and when the way to the lab broke after the call may have left: the gateway's `503`
  `unavailable`, a `502`, `503` or `504` of a proxy on the way (a page that is neither the lab's nor the gateway's,
  such as the workstation door's), or a connection that broke before the answer.
- **Never sent twice**: a write refused any other way, since it may have reached the instrument. It raises at once,
  and says so. Neither is a call that timed out (it may still be running at the lab), nor one the lab itself refused:
  InstruCore's `DEVICE_ERROR` (502), `DEVICE_OFFLINE` (503) and `DEVICE_TIMEOUT` (504) are the instrument's answers.
- **How long**: the `Retry-After` the answer names (seconds or an HTTP date), else 2 s doubling with each try; at
  least 1 s and at most 60 s each time, 5 minutes in all for one call. Then the refusal is raised, with `retries` and
  `waited_s` in its `detail`, and said on stderr. The record's line has `retries` and `waited_s` too, and the manifest
  counts the waits (`rate_limited`).
- A signal while a session's start waits stops the script at once: nothing was started. The block's end (`sessions/end`)
  waits as long as it must, within the 5 minutes, so a bench is not left held because the platform was busy.
- `Lab.from_qupai`'s first question (`GET /v1/me/lab-access`) waits the same way, a restart included. The official
  `moku` package's calls wait for the gateway's `429` at their stand-in, within the package's patience
  ([the official SDK](moku.md)).

| Code | What it means |
| --- | --- |
| `LIMIT_EXCEEDED`, `POLICY_DENIED`, `FORBIDDEN` | The lab refuses this value or op. Save what you have and report the limit; never retry with another value or through another op |
| `APPROVAL_REQUIRED` | A write on a live machine the member has not allowed |
| `RUN_REQUIRED` | A script asked to hold a live machine: only a run the member approved holds one |
| `SESSION_REQUIRED`, `BENCH_NOT_HELD`, `MACHINE_IN_SESSION`, `BENCH_HELD` | The write needs your session on that machine, or someone else holds it. Inside a run, on the run's machine, they mean the run's session ended: `RunSessionEnded` (below) |
| `SESSION_ENDED` (`RunSessionEnded`, a `SystemExit`) | Inside a live run: the run's session ended while it ran, not by the run; the run stops ([when the run's session ends](live-runs.md#when-the-runs-session-ends-while-it-runs)) |
| `NOT_PUT_BACK` | Inside a live run whose session ended: a call of the script's clean-up that could not be put through a session of the run's own, and why; the manifest's `restore` lists it ([when the run's session ends](live-runs.md#when-the-runs-session-ends-while-it-runs)) |
| `INVALID_KEY`, `FORBIDDEN`, `RATE`, `UNAVAILABLE` (the gateway's) | The key, your role on the lab, too many calls (still, after 5 minutes of waiting: [above](#when-the-platform-asks-to-wait)), the lab not reachable through QuPai |
| `NOT_FOUND` | No such machine or instrument, or a bench you hold no role on |
| `UNREACHABLE`, `NOT_CONFIGURED` | No answer from the address; no address or key found |
| `MOVED` | The address sends the call on to another one. Your key is not taken there and nothing was done: use the address the message names, if it is right. Only a write that was answered with 303 may have been done, and the message says so |
| `UNKNOWN_ROLE`, `NOT_HELD`, `WAIT_TIMEOUT`, `REQUEST_EXPIRED`, `REQUEST_CANCELLED` | The SDK's own: no such role, the machine used outside `with`, no copy offered in `wait_s`, the queue request ended |
| `INVALID_MACHINE`, `INVALID_DEVICE`, `INVALID_URL` | `m.moku()`'s own: not a plain machine or device id; the lab's address is not http(s)://host[:port][/path] |
| `INVALID_CHANGE` | `declare_changes`'s own: a change the card would not take |
| `NOT_SIGNED_IN`, `NO_DIRECT_ACCESS`, `NOT_OFFERED` | `Lab.from_qupai`'s own: no `qupai` sign-in with a personal key here (run `qupai login`); a lab you may not work directly from here (the message names the labs you may; ask the lab's agent for the others); a platform that does not say which labs yet (`GET /v1/me/lab-access` answered 404) |
