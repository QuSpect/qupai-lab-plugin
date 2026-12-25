# Holding a machine

What holds a machine and for how long, what a wait says, how to start a long run, and how to end a session a script
left behind.

## What holds a machine

| `lab.machine(…)` names | In the `with` block |
| --- | --- |
| A simulated pool (`signal-bench-sim`) | A free copy is held for the block. When none is free the block waits in the pool's queue, asking again when a copy is offered; `wait_s` gives up and leaves the queue. The copy is released at the block's end, also when the block raises, and reset for the next user |
| One simulated copy (`signal-bench-sim-2`) | That copy, the same way |
| The run's live machine, inside a [live run](live-runs.md) (`QUPAI_LAB_RUN_MACHINE`, by id or public id) | Held for the block: `POST sessions` with `{"purpose": "run <run id>", "queue": true}`. While others hold or wait for it, the block waits in the machine's queue and asks again when it is offered; the lab holds it for the run's longest time. Released at the block's end, as a copy is. A session that ends while the block runs, not by the run, stops the run ([when the run's session ends](live-runs.md#when-the-runs-session-ends-while-it-runs)) |
| Any other live machine (`signal-bench`) | Nothing is held. The member holds a live machine, in the conversation; the lab answers a script's session there with `RUN_REQUIRED` and a write the member did not allow with `APPROVAL_REQUIRED` |
| A live machine of a lab worked directly ([`Lab.from_qupai`](connecting.md#outside-qupai-with-your-own-sign-in)) | Held for the block as your own session: `POST sessions` with `{"purpose": <the block's purpose, else the script>, "queue": true}`, waiting in the machine's queue while others hold it. Your role on the bench decides (operate holds it; view is `FORBIDDEN`), and the lab's limits hold. A session you already held when the block began (`start_session` in `qupai mcp`, say) is used and stays held at the block's end |

In a QuPai sandbox, code holds a live machine only as a run the member approved; outside QuPai, only on a lab you
may work directly. Rehearse on a copy first when the lab has one.

## A wait says what it waits for

When the lab puts the block in a queue (`202`), it says on stderr what it waits for, as the lab says it: who holds
the machine and since when, or how many copies of a pool are free, and its place in the queue.

```
qupai-lab: queued for optics-bench at position 1; waiting for its turn: held by Ada since 2026-11-26 05:25:19 UTC; its session ends in 25 min at the latest. It says how the wait goes every 30 s; SIGINT or SIGTERM leaves the queue
qupai-lab: still waiting for optics-bench (44 s): position 1; held by Ada since 2026-11-26 05:25:19 UTC; …
qupai-lab: optics-bench is held after waiting 4 min 12 s in its queue
```

A line comes when its place moves and every 30 s while it waits (the holder looked up again); a member who holds as
many simulated sessions as a member may is told that this is why. It looks at its request every 2 s at first, then
less often while its place does not move, up to every 15 s: a wait never runs in a tight loop. The run's manifest
keeps each wait in `waits` as it goes, so a run folder says what a run that seems stuck is waiting for.

## A long run on a lab workstation: detached

A run that holds a bench for minutes must outlive what started it: a closed browser tab, a dropped connection or the
end of the coding agent's command would otherwise stop it halfway, with the bench's settings changed.

1. Look at the bench first (`qupai-lab machines --lab <lab>`, or the `machines` tool): free, or held by whom. Never
   start a second run while one holds the bench or waits for it, yours included.
2. Start the run detached, in its own session, from the experiment's folder, with its output in a log:

   ```
   lab-detach run.log python3 run.py <bench>      # when the workstation has it (command -v lab-detach)
   nohup python3 -c 'import os,sys; os.fork() and os._exit(0); os.setsid(); os.execvp(sys.argv[1], sys.argv[1:])' \
     python3 -u run.py <bench> > run.log 2>&1 < /dev/null &
   ```

3. Follow the log now and then (`tail -n 20 run.log`), not with a `tail -f` that never returns: the SDK says there
   what it waits for and how the wait goes, and the run's `runs/<id>/manifest.json` has `status` `running` until the
   run ends. To stop it, send SIGTERM (`pkill -TERM -f 'run.py <bench>'`): the script's `finally` puts back what it
   changed and the block releases the bench. Never SIGKILL it: the session would stay held until its idle limit.
   If it was killed anyway, or it does not end after SIGTERM, end the session yourself:
   `qupai-lab release <bench> --lab <lab>` ([below](#a-session-left-held)).

SIGTERM and SIGINT while a block holds a machine (a copy, or a run's live machine) release it before the script
exits: the first one raises `SystemExit(143)` (SIGTERM) or `KeyboardInterrupt` (SIGINT) in the block, the block's
end releases the session with the reason `qupai-lab: stopped by SIGTERM`, and a request still in the queue is
withdrawn. A signal that comes while a session starts or ends waits until that call is done; a repeat while the
script stops is ignored. The handlers are installed when the block starts and the script's own are back at its
end (a signal the script ignores stays ignored). Only the main thread installs them.

## A session you held before

A script, or a live run, on a machine that you hold already works in your session and leaves it held at the end. From
InstruCore 0.91.0 a run and your own script never work in one session at the same time: the later one waits. As the last
block of your script on that machine ends, the SDK tells the lab that it has finished (`sessions/leave`), so the other goes
on at once. A script that was killed says nothing; the lab stops counting it after the session's idle limit. What a child
process does in a block of its parent (`multiprocessing`, `os.fork`) counts for that block, and is over when the block ends:
wait for the children inside it.

Two of your own scripts can still work in one session. When one of them ends, the session goes on for the other, and the SDK
says that the machine stays held.

## A session left held

A script that was killed (SIGKILL, a closed terminal, a crash of the machine it ran on) or that hangs while it stops
leaves its session held: nobody else gets the machine until the lab's idle limit ends it. End it yourself:

```
$ qupai-lab release signal-bench --lab my-lab --reason "run.py hung after SIGTERM"
Ended your session on signal-bench (held since 2026-12-04 05:25:19 UTC, purpose: angle scan).
Its settings stay as they are; the lab records them.
```

It is the lab's MCP `end_session`, from a shell: the lab ends the session as it ends any. A session that restores (a
simulated copy's, or a live machine's set to restore) puts the settings back and reads them back, and says so when
something differs; a live machine's other session leaves the settings as they are, and the lab records them. The
machine then goes to the next in its queue. Stop the script that holds it first, with SIGTERM: a script whose
session is ended under it is refused at its next call and stops. A free machine, or a session that ended just
before, is said on stderr and is not an error (exit 0).

The command ends the session it saw, by its name, whoever of yours is using it. A script's own clean-up names none: from
InstruCore 0.91.0 the lab then ends the session only when no other script or run of yours still works in it, and never one
that the script has no part in.

Only your own session: one your account holds, from any of your scripts, conversations or keys. Another's is
refused (`NOT_YOURS`, naming its holder as the lab may, exit 1); only they end it, or the lab's admin from the
bench's page. `--json` prints the lab's record of the ended session (`restores`, `restore`); from Python,
`lab.release(machine, reason="…")` answers the same, or None. Without `--lab`, the lab of `QUPAI_LAB_URL`.
