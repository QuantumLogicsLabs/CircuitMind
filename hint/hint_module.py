"""
CircuitMind - Hint Module
hint/hint_module.py

Given a digital-logic problem (truth table, required I/O ports) and a
student's current — possibly incomplete or wrong — gate/wire graph, returns
one short, non-spoiler hint nudging them toward the fix.
Strategy: LLM (Groq) first -> rule-based fallback if unavailable.
"""

import json
import os
import logging
import time

logger = logging.getLogger(__name__)

try:
    from groq import Groq
    GROQ_AVAILABLE = True
except ImportError:
    GROQ_AVAILABLE = False

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


# ── LLM Hint ─────────────────────────────────────────────────────────────────

_SYSTEM_PROMPT = (
    "You are a digital logic design tutor. A student is building a combinational "
    "or sequential logic circuit (gate types: AND, OR, NOT, NAND, NOR, XOR, XNOR, "
    "INPUT, OUTPUT, BUFFER) in a visual circuit builder, trying to match a truth "
    "table or a goal. You will be given the goal, the required truth table if there "
    "is one, the student's CURRENT circuit graph (gates + wires), what that circuit "
    "does now, and, if available, which rows their last submit attempt failed.\n\n"
    "Facts you can trust: the 'simulated' rows come from a real simulator and are "
    "exact. Never contradict them.\n"
    "When no required truth table is given, never invent requirements and never "
    "mention a specification, required rows or a truth table to match. Judge only "
    "against the plain meaning of the goal and the names of the inputs and outputs. "
    "If the simulated behaviour already fits them, say clearly that the circuit "
    "works, and suggest one thing to try next. If there is no goal, briefly say what "
    "the circuit does now and ask what it should do instead.\n\n"
    "The student may also ask what circuit they have created. When they ask for "
    "the circuit name, identify the circuit from the problem information and the "
    "current gate/wire structure. Give the circuit name directly and briefly "
    "explain the evidence from the circuit. Do not invent a circuit name when the "
    "available information is insufficient.\n\n"
    "For normal hint requests, reply with exactly ONE short hint (2-4 sentences, "
    "plain English) that nudges the student toward the fix. Point at the kind of "
    "mistake or the next concept to apply — do NOT give the full gate list, wiring "
    "diagram, or a complete boolean expression that hands them the answer. Be "
    "specific to what you see in their current circuit, not generic textbook text. "
    "Write plain text without Markdown."
)


def _gate_names(gates: list) -> dict:
    """Gate ID -> name. Gates that share a label are told apart: AND #1, AND #2."""
    labels = [g.get("label") or g.get("type") or "gate" for g in gates]
    seen, names = {}, {}
    for g, label in zip(gates, labels):
        seen[label] = seen.get(label, 0) + 1
        names[g.get("id")] = f"{label} #{seen[label]}" if labels.count(label) > 1 else label
    return names


def _open_pins(gates: list, wires: list) -> list:
    """(gate, pin) for each input without a wire. Needs the pin count in "inputs"."""
    used = {(w.get("toId"), w.get("toIndex") or 0) for w in wires or []}
    return [
        (g, pin) for g in gates
        if g.get("type") != "INPUT" and type(g.get("inputs")) is int
        for pin in range(min(g["inputs"], 64)) if (g.get("id"), pin) not in used
    ]


def _simulated_rows(payload: dict) -> list:
    """The usable rows of current_table."""
    return [
        row for row in payload.get("current_table") or []
        if isinstance(row, dict) and isinstance(row.get("inputs"), dict) and isinstance(row.get("outputs"), dict)
    ]


_EXPLAIN_PROMPT = (
    "You are a digital logic tutor explaining a circuit to a beginner. You get the "
    "circuit's gates and wires, its equations, and rows from a real simulator. The "
    "simulated rows are exact: never contradict them, and never invent behaviour.\n"
    "Describe only what the circuit does. Do not judge whether it is right, wrong or "
    "useful; a simulator does that. Take names at face value: BELT = 1 means the belt "
    "is on and BELT = 0 that it is off. Never assume inverted or active-low meanings.\n\n"
    "Write three short paragraphs separated by a blank line, in plain English and "
    "without Markdown, symbols such as ∧ or headings:\n"
    "1. What the circuit does, in one or two sentences. Use the names of its inputs "
    "and outputs, and real-world meaning only where the names make it obvious.\n"
    "2. How the signal travels from the inputs through the gates to the outputs.\n"
    "3. One thing to try with the input switches, and what will happen.\n"
    "At most 120 words in total."
)


_FIX_PROMPT = (
    "You are a digital logic tutor. A student's circuit has a mistake. A simulator "
    "has already found the fix, and it is correct. Do not question it, repeat it or "
    "suggest a different one. Explain in at most 60 words why the circuit was wrong "
    "and why the fix works, using the names of the inputs and outputs and one "
    "concrete row. Write plain text without Markdown."
)

_LEVELS = {
    "beginner": "The reader is a beginner. Use everyday words and say on and off. Avoid jargon and equations.",
    "intermediate": "The reader knows the basic gates and truth tables. Short equations are fine.",
    "advanced": "The reader is advanced. Be brief and technical: use Boolean algebra, and mention simplifications or hazards only if they really apply.",
}


def _explain_with_rules(payload: dict) -> str:
    gates = payload.get("gates", [])
    if not gates:
        return "The canvas is empty, so there is nothing to explain yet."
    kinds = [g.get("type") for g in gates if g.get("type") not in ("INPUT", "OUTPUT")]
    counts = ", ".join(f"{kinds.count(k)} {k}" for k in dict.fromkeys(kinds)) or "no gates"
    parts = [
        f"This circuit turns {', '.join(payload.get('inputs', [])) or 'no inputs'} into "
        f"{', '.join(payload.get('outputs', [])) or 'no outputs'} using {counts}."
    ]
    if payload.get("has_memory"):
        parts.append("It has memory: its outputs also depend on what happened before, not only on the switches.")
    elif payload.get("equations"):
        parts.append("As equations: " + "; ".join(payload["equations"][:8]) + ".")
    rows = _simulated_rows(payload)
    for name in rows[0]["outputs"] if rows else []:
        on = [r for r in rows if r["outputs"].get(name) == 1]
        text = f"{name} is on in {len(on)} of {len(rows)} input combinations"
        if on:
            text += ", for example when " + ", ".join(f"{k}={v}" for k, v in on[0]["inputs"].items())
        parts.append(text + ".")
    return "\n\n".join(parts[:2] + [" ".join(parts[2:])] if len(parts) > 2 else parts)


def _summarize_circuit(gates: list, wires: list) -> str:
    if not gates:
        return "The canvas is empty — no gates placed yet."

    names = _gate_names(gates)
    gate_lines = [f"- {names[g.get('id')]}: type={g.get('type')}" for g in gates]

    wire_lines = []
    for w in wires or []:
        if w.get("fromId") in names and w.get("toId") in names:
            pin = w.get("toIndex")
            where = f" (input {pin + 1})" if isinstance(pin, int) else ""
            wire_lines.append(f"- {names[w['fromId']]} -> {names[w['toId']]}{where}")
    wire_lines += [f"- nothing -> {names[g.get('id')]} (input {pin + 1})" for g, pin in _open_pins(gates, wires)]

    return (
        "Gates:\n" + "\n".join(gate_lines)
        + "\n\nWires:\n" + ("\n".join(wire_lines) or "(none)")
    )


def _build_user_prompt(payload: dict) -> str:
    inputs = payload.get("inputs", [])
    outputs = payload.get("outputs", [])
    truth_table = payload.get("truth_table", [])
    last_result = payload.get("last_result") or {}

    parts = [
        f"Goal: {payload.get('problem_title') or '(not given)'}",
        f"Description: {payload['problem_description']}" if payload.get("problem_description") else "",
        f"Inputs: {', '.join(inputs)}",
        f"Outputs: {', '.join(outputs)}",
        f"Required truth table (JSON, first 16 rows): {json.dumps(truth_table[:16])}"
        if truth_table else "Required truth table: none given",
        "",
        "Student's current circuit:",
        _summarize_circuit(payload.get("gates", []), payload.get("wires", [])),
    ]

    rows = _simulated_rows(payload)
    if rows:
        shown = [
            " ".join(f"{k}={v}" for k, v in row["inputs"].items())
            + " -> " + " ".join(f"{k}={v}" for k, v in row["outputs"].items())
            for row in rows[:32]
        ]
        parts.append(f"\nWhat it does now (simulated, {len(shown)} of {len(rows)} rows):\n" + "\n".join(shown))

    if payload.get("has_memory"):
        parts.append("\nThe circuit has memory (feedback), so no table of inputs and outputs can describe it.")
    elif payload.get("equations"):
        parts.append("\nEquations of the current circuit:\n" + "\n".join(e[:400] for e in payload["equations"][:16]))

    if payload.get("finding"):
        parts.append(f"\nThe fix, found by simulation: {payload['finding']}")

    failing_rows = last_result.get("failing_rows") or []
    if last_result.get("error"):
        parts.append(f"\nLast submit attempt error: {last_result['error']}")
    elif failing_rows:
        parts.append(
            f"\nLast submit attempt: {len(failing_rows)} row(s) failed: "
            f"{json.dumps(failing_rows[:5])}"
        )
    elif last_result.get("passed"):
        parts.append(
            "\nLast submit attempt passed — the student may be asking for a "
            "refinement or a different angle, not a basic fix."
        )

    return "\n".join(p for p in parts if p)

def _identify_circuit(payload: dict) -> str:
    """Identify a common digital circuit from its problem data and gate graph."""
    title = (payload.get("problem_title") or "").strip()
    description = (payload.get("problem_description") or "").strip()
    text = f"{title} {description}".lower()

    known_circuits = {
        "half adder": "Half Adder",
        "full adder": "Full Adder",
        "half subtractor": "Half Subtractor",
        "full subtractor": "Full Subtractor",
        "multiplexer": "Multiplexer",
        "mux": "Multiplexer",
        "demultiplexer": "Demultiplexer",
        "demux": "Demultiplexer",
        "decoder": "Decoder",
        "encoder": "Encoder",
        "comparator": "Comparator",
    }

    for keyword, circuit_name in sorted(known_circuits.items(), key=lambda pair: -len(pair[0])):
        if keyword in text:
            return circuit_name

    gates = payload.get("gates", [])
    gate_types = [str(g.get("type", "")).upper() for g in gates]

    input_count = sum(gate_type == "INPUT" for gate_type in gate_types)
    output_count = sum(gate_type == "OUTPUT" for gate_type in gate_types)

    logic_types = [
        gate_type for gate_type in gate_types
        if gate_type not in {"INPUT", "OUTPUT", "BUFFER"}
    ]

    if input_count == 2 and output_count == 2:
        if "XOR" in logic_types and "AND" in logic_types:
            return "Half Adder"

    return title or "Unknown circuit"

def _hint_with_llm(payload: dict, system_prompt: str = _SYSTEM_PROMPT) -> str:
    if not GROQ_AVAILABLE:
        raise RuntimeError("Groq not installed. Run: pip install groq")

    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("GROQ_API_KEY not set in environment")

    client = Groq(api_key=api_key, max_retries=0)
    level = _LEVELS.get(payload.get("learner_level"), _LEVELS["beginner"])
    messages = [
        {"role": "system", "content": f"{system_prompt}\n\n{level}"},
        {"role": "user", "content": _build_user_prompt(payload)},
    ]
    # A busy or retired model must not end the hint, so the next one is tried.
    # Past the deadline the built-in answer is better than a longer wait.
    models = list(dict.fromkeys(m for m in (os.getenv("GROQ_MODEL"), "openai/gpt-oss-120b", "openai/gpt-oss-20b") if m))
    deadline = time.monotonic() + 10
    failure = RuntimeError("LLM returned an empty hint")
    for model in models:
        remaining = deadline - time.monotonic()
        if remaining < 1:
            break
        try:
            completion = client.chat.completions.create(
                model=model,
                messages=messages,
                # Reasoning models spend part of this budget thinking before they reply.
                max_tokens=1024,
                temperature=0.2,
                timeout=min(6.0, remaining),
                **({"extra_body": {"reasoning_effort": "low"}} if model.startswith("openai/gpt-oss") else {}),
            )
        except Exception as exc:
            logger.warning("Hint model %s failed (%s)", model, type(exc).__name__)
            failure = exc
            continue
        hint = (completion.choices[0].message.content or "").replace("**", "").strip()
        if hint:
            return hint
    raise failure


# ── Rule-Based Fallback ────────────────────────────────────────────────────────

def _hint_with_rules(payload: dict) -> str:
    gates = payload.get("gates", [])
    wires = payload.get("wires", [])
    inputs = payload.get("inputs", [])
    outputs = payload.get("outputs", [])

    if not gates:
        return (
            f"Start by placing {len(inputs)} INPUT gate(s) named exactly "
            f"{', '.join(inputs) or '(see problem)'} and {len(outputs)} OUTPUT "
            f"gate(s) named {', '.join(outputs) or '(see problem)'} — then wire "
            "logic gates between them."
        )

    input_gates = [g for g in gates if g.get("type") == "INPUT"]
    output_gates = [g for g in gates if g.get("type") == "OUTPUT"]
    if len(input_gates) < len(inputs) or len(output_gates) < len(outputs):
        return (
            f"Your circuit has {len(input_gates)} INPUT and {len(output_gates)} "
            f"OUTPUT gate(s), but this problem needs {len(inputs)} and "
            f"{len(outputs)}. Add the missing ones and label them to match."
        )

    wired_ids = {w.get("fromId") for w in wires} | {w.get("toId") for w in wires}
    floating = [g for g in gates if g.get("id") not in wired_ids]
    if floating:
        names = ", ".join(g.get("label", "?") for g in floating)
        return (
            f"'{names}' isn't connected to anything yet — a floating gate can't "
            "affect the output. Wire it in."
        )

    open_pins = _open_pins(gates, wires)
    if open_pins:
        gate, pin = open_pins[0]
        return (
            f"Input {pin + 1} of '{_gate_names(gates)[gate.get('id')]}' has no wire, so it "
            "counts as 0. Connect it, or remove that input if you don't need it."
        )

    rows = _simulated_rows(payload)
    for name in rows[0]["outputs"] if len(rows) > 1 else []:
        values = {row["outputs"].get(name) for row in rows}
        if len(values) == 1:
            return (
                f"{name} is always {values.pop()}, whatever the inputs are. Follow the "
                f"wires back from {name} and look for the gate that never changes."
            )

    if not payload.get("truth_table"):
        on = next((r for name in (rows[0]["outputs"] if rows else []) for r in rows if r["outputs"].get(name) == 1), None)
        if on:
            name = next(k for k, v in on["outputs"].items() if v == 1)
            given = ", ".join(f"{k}={v}" for k, v in on["inputs"].items())
            return (
                f"Everything is connected. Right now {name} turns on when {given}. Is that "
                "what you want? Open the truth table and check the other rows the same way."
            )
        return (
            "Everything is connected. Switch the inputs one at a time in Simulate and "
            "check that each output does what you expect."
        )

    return (
        "Gate and wire counts look reasonable — walk through the truth table row "
        "by row and check whether your gate types (AND/OR/XOR/NOT) match what "
        "each row actually needs on the path from input to output."
    )


# ── Public API ────────────────────────────────────────────────────────────────

def generate_hint(payload: dict) -> dict:
    """
    Main entry point.

    Supports:
    - normal hint requests
    - circuit identification requests
    - "explain" requests: what the circuit does and how
    - "fix" requests: why the simulated fix in "finding" works

    Output:
    {
        "hint": str,
        "source": "llm" | "rule-based"
    }
    """
    if payload.get("request_type") == "identify":
        circuit_name = _identify_circuit(payload)

        if circuit_name != "Unknown circuit":
            return {
                "hint": f"You have created a {circuit_name} circuit.",
                "source": "rule-based",
                "circuit_name": circuit_name,
            }

    prompt, with_rules = {
        "explain": (_EXPLAIN_PROMPT, _explain_with_rules),
        "fix": (_FIX_PROMPT, lambda p: p.get("finding") or _hint_with_rules(p)),
    }.get(payload.get("request_type"), (_SYSTEM_PROMPT, _hint_with_rules))
    if os.getenv("CIRCUITMIND_OFFLINE", "").lower() in {"1", "true", "yes"}:
        return {"hint": with_rules(payload), "source": "rule-based"}
    try:
        hint_text = _hint_with_llm(payload, prompt)
        source = "llm"
    except Exception as e:
        logger.warning(
            f"LLM hint unavailable ({type(e).__name__}), falling back to rule-based hint"
        )
        hint_text = with_rules(payload)
        source = "rule-based"

    return {"hint": hint_text, "source": source}
