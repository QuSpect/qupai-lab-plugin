"""A machine's or an instrument's reference document (InstruCore's ``mhs-reference/0``): what it can do, what limits
it and how it is now. ``Lab.describe`` reads it; ``qupai-lab describe`` prints it.

``machine_index`` condenses a machine's reference the way InstruCore's MCP ``describe`` tool does (InstruCore
``mcp/server.py``, ``machine_index``, at eab18d3): a machine's whole reference is 67k characters on the Magnetic lab
and 137k on CsMOT, more than an agent reads in one answer. ``text`` writes either kind as short lines a person and
an agent can read; ``--json`` prints the reference as the lab returned it.
"""

from __future__ import annotations

import json
from typing import Any

# What the index leaves out, as InstruCore's MCP describe does: each op's JSON Schemas (they repeat args), and the
# instrument's capabilities, limit views and execution contract, which describe(instrument=…) gives.
OP_HELD_BACK = ("params_schema", "returns_schema")
INSTRUMENT_HELD_BACK = ("capabilities", "limit_views", "execution_contract")
DOC_CHARS = 160  # an op's doc in the text: its first line, at most this long


def machine_index(ref: dict[str, Any]) -> dict[str, Any]:
    """A machine's index: each instrument's ops (doc, args), limits, notes and facts, health and the session; of
    ``access`` only the ops refused to the caller (``refused``). ``ref`` is not changed."""
    out = dict(ref)
    instruments: dict[str, Any] = {}
    for role, inst in (ref.get("instruments") or {}).items():
        entry = {k: v for k, v in inst.items() if k not in INSTRUMENT_HELD_BACK}
        for group in ("measures", "adjusts"):
            if isinstance(inst.get(group), list):
                entry[group] = [{k: v for k, v in op.items() if k not in OP_HELD_BACK} for op in inst[group]]
        held = [k for k in INSTRUMENT_HELD_BACK if inst.get(k)]
        if held:
            entry["held_back"] = held
        if inst.get("execution_contract"):
            name = inst.get("instrument") or role
            entry["before_operating"] = (
                f'lab.describe(instrument="{name}") (qupai-lab describe --instrument {name}) first: '
                "its execution_contract gives the steps this instrument needs"
            )
        instruments[role] = entry
    out["instruments"] = instruments
    access = ref.get("access")
    if isinstance(access, dict) and isinstance(access.get("instruments"), dict):
        refused = {
            role: {op: e for op, e in ops.items() if not e.get("allowed")}
            for role, ops in access["instruments"].items()
        }
        out["access"] = {
            **{k: v for k, v in access.items() if k != "instruments"},
            "refused": {role: ops for role, ops in refused.items() if ops},
            "others": "allowed",
        }
    out["index"] = (
        "the machine's index: each instrument's ops (doc, args), limits, health and session. "
        "lab.describe(instrument=…) gives an instrument's whole reference (each op's schema, its capabilities, "
        "execution_contract); lab.describe(machine=…, full=True) the machine's whole reference. sha256 is the "
        "whole reference's."
    )
    return out


# ── text ───────────────────────────────────────────────────────────────────────────────────────


def _num(v: Any) -> str:
    return f"{v:g}" if isinstance(v, float) else str(v)


def _range(limit: Any) -> str | None:
    """A limit as text: ``[lo..hi]``, ``in [a, b]``; a per-channel map is said in the limits line only."""
    if isinstance(limit, list) and len(limit) == 2:
        return f"[{_num(limit[0])}..{_num(limit[1])}]"
    if isinstance(limit, dict) and isinstance(limit.get("in"), list):
        return "in [" + ", ".join(_num(x) for x in limit["in"]) + "]"
    return None


def _narrowest(limits: dict[str, Any], arg: str, tier: Any = "agent") -> str | None:
    """The range an argument has for the caller: for an agent (``access.tier``) the tighter of the rig's and the
    agent's ``[lo, hi]``, else whichever one there is; for the rig, the rig's alone."""
    rig = (limits.get("rig") or {}).get(arg)
    agent = (limits.get("agent") or {}).get(arg) if tier != "rig" else None
    if isinstance(rig, list) and isinstance(agent, list) and len(rig) == 2 and len(agent) == 2:
        try:
            return _range([max(rig[0], agent[0]), min(rig[1], agent[1])])
        except TypeError:
            pass
    return _range(agent if agent is not None else rig)


def _arg(name: str, spec: Any, limits: dict[str, Any], tier: Any) -> str:
    spec = spec if isinstance(spec, dict) else {}
    if isinstance(spec.get("one_of"), list):
        kind = "|".join(_num(x) for x in spec["one_of"])
    else:
        t = spec.get("type")
        kind = "|".join(t) if isinstance(t, list) else str(t or "any")
    parts = [f"{name}: {kind}"]
    if spec.get("unit"):
        parts.append(str(spec["unit"]))
    bound = _narrowest(limits, name, tier)
    if bound:
        parts.append(bound)
    text = " ".join(parts)
    if "default" in spec:
        text += f" = {json.dumps(spec['default'], ensure_ascii=False)}"
    return text


def _doc(doc: Any) -> str:
    first = str(doc or "").strip().splitlines()[0].strip() if str(doc or "").strip() else ""
    return first if len(first) <= DOC_CHARS else first[: DOC_CHARS - 1] + "…"


def _op(kind: str, op: dict[str, Any], limits: dict[str, Any], tier: Any) -> str:
    args = op.get("args") if isinstance(op.get("args"), dict) else {}
    sig = ", ".join(_arg(n, s, limits, tier) for n, s in args.items())
    doc = _doc(op.get("doc"))
    vendor = " (vendor)" if op.get("origin") == "vendor" else ""
    return f"{kind:<5} {op.get('op')}({sig}){vendor}" + (f" — {doc}" if doc else "")


def _limit_text(name: str, value: Any) -> str:
    plain = _range(value)
    if plain:
        return f"{name} {plain}"
    if isinstance(value, dict):  # per channel (or per key): each its own limit
        inner = ", ".join(f"{k}: {_range(v) or json.dumps(v, ensure_ascii=False)}" for k, v in value.items())
        return f"{name} {{{inner}}}"
    return f"{name} {json.dumps(value, ensure_ascii=False)}"


def _limits_lines(limits: Any) -> list[str]:
    if not isinstance(limits, dict):
        return []
    out = []
    for tier in ("rig", "agent"):
        values = limits.get(tier)
        if isinstance(values, dict) and values:
            out.append(f"limits ({tier}): " + "; ".join(_limit_text(k, v) for k, v in values.items()))
    if limits.get("ops_denied"):
        out.append("ops denied: " + ", ".join(map(str, limits["ops_denied"])))
    if limits.get("ops_unchecked"):
        out.append("ops unchecked: " + ", ".join(map(str, limits["ops_unchecked"])))
    if limits.get("tables"):
        out.append("table limits: " + json.dumps(limits["tables"], ensure_ascii=False))
    return out


def _session(session: Any) -> str:
    if not isinstance(session, dict) or not session.get("held"):
        return "free"
    if session.get("other_org"):
        who = "someone of another organization"
    else:
        who = str(session.get("holder") or "someone")
        if session.get("mine"):
            who += " (you)"
        kind = session.get("kind")
        if kind:
            who += f", {kind}" + (f" {session['run']}" if kind == "run" and session.get("run") else "")
    return f"held by {who} since {session.get('since')}"


def _notes(notes: Any, facts: Any, pad: str) -> list[str]:
    out = []
    if str(notes or "").strip():
        out += [f"{pad}notes: {line}" if i == 0 else f"{pad}       {line}"
                for i, line in enumerate(str(notes).strip().splitlines())]
    for fact in facts or []:
        out.append(f"{pad}fact: {fact}")
    return out


def _instrument_lines(role: str, inst: dict[str, Any], *, health: Any, refused: dict[str, Any], whole: bool,
                      tier: Any) -> list[str]:
    name = inst.get("instrument") or role
    head = name if role == name else f"{role} = {name}"
    state = health.get("state") if isinstance(health, dict) else None
    bits = [str(inst.get("class") or "?"), str(inst.get("driver") or "")]
    if inst.get("simulated"):
        bits.append("simulated")
    lines = [f"{head}  {'  '.join(b for b in bits if b)}" + (f"  [{state}]" if state else "")]
    if str(inst.get("doc") or "").strip():
        lines.append(f"  {_doc(inst['doc'])}")
    lines += _notes(inst.get("notes"), inst.get("facts"), "  ")
    limits = inst.get("limits") if isinstance(inst.get("limits"), dict) else {}
    for op in inst.get("measures") or []:
        lines.append("  " + _op("read", op, limits, tier))
    for op in inst.get("adjusts") or []:
        lines.append("  " + _op("write", op, limits, tier))
    lines += ["  " + x for x in _limits_lines(limits)]
    if refused:
        lines.append("  not allowed for you: " + "; ".join(
            f"{op} ({e.get('reason')})" if e.get("reason") else str(op) for op, e in refused.items()))
    if inst.get("before_operating"):
        lines.append(f"  before operating: {inst['before_operating']}")
    elif inst.get("held_back"):
        lines.append(f"  held back here: {', '.join(inst['held_back'])} (qupai-lab describe --instrument {name})")
    if whole:
        if inst.get("capabilities"):
            caps = inst["capabilities"]
            keys = ", ".join(caps) if isinstance(caps, dict) else json.dumps(caps, ensure_ascii=False)
            lines.append(f"  capabilities: {keys} (--json for the values)")
        if inst.get("limit_views"):
            lines.append("  limit views: " + ", ".join(map(str, inst["limit_views"])))
        if inst.get("execution_contract"):
            lines.append("  execution contract (the steps this instrument needs):")
            lines += ["    " + x for x in json.dumps(inst["execution_contract"], indent=2, ensure_ascii=False).splitlines()]
    return lines


def text(ref: dict[str, Any]) -> str:
    """A machine's or an instrument's reference (index or whole) as short lines."""
    if isinstance(ref.get("instruments"), dict):  # a machine
        m = ref.get("machine") if isinstance(ref.get("machine"), dict) else {}
        mid = m.get("id") or "?"
        inner = m.get("internal_id")
        head = f"Machine {mid}" + (f" ({inner})" if inner and inner != mid else "")
        kind = "simulated" if m.get("simulated") else (m.get("kind") or "")
        head += "".join(f" · {x}" for x in (m.get("name"), kind, m.get("pool") and f"pool {m['pool']}") if x)
        lines = [head, f"  session: {_session(ref.get('session'))}"]
        lines += _notes(ref.get("notes"), ref.get("facts"), "  ")
        for w in ref.get("wiring") or []:
            lines.append(f"  wiring: {w.get('from')} → {w.get('to')}" + (f" ({w['note']})" if w.get("note") else ""))
        health = ref.get("health") if isinstance(ref.get("health"), dict) else {}
        access = ref.get("access") if isinstance(ref.get("access"), dict) else {}
        if isinstance(access.get("refused"), dict):
            refused_by_role = access["refused"]
        else:  # a whole reference: every op, refused ones picked out here
            refused_by_role = {role: {op: e for op, e in ops.items() if not e.get("allowed")}
                               for role, ops in (access.get("instruments") or {}).items()}
        whole = "index" not in ref
        for role, inst in ref["instruments"].items():
            lines.append("")
            lines += _instrument_lines(role, inst, health=health.get(role), refused=refused_by_role.get(role) or {},
                                       whole=whole, tier=access.get("tier"))
        lines += ["", f"sha256 {ref.get('sha256')} · generated {ref.get('generated_at')}"]
        if not whole:
            lines.append("This is the machine's index: --full gives its whole reference, --instrument ID an "
                         "instrument's (each op's schema, its capabilities, its execution contract).")
        return "\n".join(lines)
    # an instrument
    access = ref.get("access") if isinstance(ref.get("access"), dict) else {}
    refused = {op: e for op, e in (access.get("ops") or {}).items() if not e.get("allowed")}
    m = ref.get("machine") if isinstance(ref.get("machine"), dict) else {}
    lines = _instrument_lines(str(ref.get("instrument") or "?"), ref, health=ref.get("health"), refused=refused,
                              whole=True, tier=access.get("tier"))
    where = f"on machine {m.get('id')}" + (f" as {m.get('role')}" if m.get("role") else "") if m else "on no machine"
    lines.insert(1, f"  {where} · session: {_session(ref.get('session'))}")
    lines += ["", f"sha256 {ref.get('sha256')} · generated {ref.get('generated_at')}"]
    return "\n".join(lines)
