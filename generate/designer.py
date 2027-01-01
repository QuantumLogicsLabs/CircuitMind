"""Asks the AI for the logic of a circuit: equations only, never gates or wires."""

import copy
import json
import logging
import os
import threading
import time
from collections import OrderedDict

from generate.synth import CLOCK, CircuitError, build_circuit, simulate, spec_from_states

logger = logging.getLogger(__name__)

CALL_TIMEOUT = 15.0
TOTAL_TIMEOUT = 40.0  # the website's backend waits 50 s
MAX_DESIGNS = 3
MAX_TOKENS = 2000  # counts against the per-minute limit of the Groq plan

SYSTEM_PROMPT = """You design digital logic circuits for students. Reply with one JSON object and nothing else.
You give only the logic; software draws the gates.

{"title":"2-bit equality detector",
 "inputs":["A1","A0","B1","B0"],
 "signals":[{"name":"e1","expr":"A1 XNOR B1"},{"name":"e0","expr":"A0 XNOR B0"}],
 "outputs":[{"name":"EQ","expr":"e1 & e0"}],
 "note":"",
 "tests":[{"in":{"A1":1,"A0":0,"B1":1,"B0":0},"out":{"EQ":1}}]}

Rules:
- Operators: & | ^ ! NAND NOR XNOR, and parentheses. Constants 0 and 1. No arithmetic, comparisons, ?: or ==.
- Names use letters, digits and _. Each input, signal, register and output name is unique. An output may show a signal or register with expr equal to its name.
- Every bit is its own name (A1, A0), most significant first. Use every input.
- "signals" are optional intermediate values. They must not depend on themselves.
- "tests": 4 to 6 input/output rows worked out from the request itself, not from your expressions, covering different cases.
- Anything that remembers (counters, state machines, sequence detectors, traffic lights) needs a clock. For these, leave out "signals", list "outputs" as plain names, and describe the "states" (2 to 16, the first is the start state):
{"title":"Divide-by-3 with enable","inputs":["EN"],"outputs":["PULSE"],
 "states":[
  {"name":"S0","next":[{"if":"EN","to":"S1"},{"to":"S0"}],"out":{"PULSE":0}},
  {"name":"S1","next":[{"if":"EN","to":"S2"},{"to":"S1"}],"out":{"PULSE":0}},
  {"name":"S2","next":[{"if":"EN","to":"S0"},{"to":"S2"}],"out":{"PULSE":1}}],
 "note":"PULSE is 1 in every third state.",
 "tests":[{"in":{"EN":1},"out":{"PULSE":0}},{"in":{"EN":1},"out":{"PULSE":0}},{"in":{"EN":0},"out":{"PULSE":1}},{"in":{"EN":1},"out":{"PULSE":1}},{"in":{"EN":1},"out":{"PULSE":0}}]}
  "next" is a state name, or conditions tried in order. "out" gives each output's value in that state; prefer 0 or 1. CLK is added automatically: never list or mention it. With no other inputs use "inputs":[] and do not invent any.
  Here "tests" are consecutive clock cycles: "out" is what shows in the current state while "in" is applied, then the clock ticks. The first row therefore shows the start state. Give 6 to 12 rows that go through the whole behaviour.
- Only for shift registers or wide data storage, use "registers" instead of "states": [{"name":"Q0","next":"expression for the next value"}], all starting at 0, with "outputs" as name/expr pairs and the same kind of "tests".
- At most 16 inputs and about 60 gates.
- "note": one short sentence if the user must know the meaning of inputs or a simplification you made, else "".
- If the request is not a digital logic circuit (for example batteries, resistors or motors), reply {"error":"not_digital"}."""


class NotDigitalError(CircuitError):
    pass


class AIUnavailableError(RuntimeError):
    pass


def models():
    """Tried in order, so a retired or busy model does not stop generation."""
    names = [os.getenv("GROQ_GENERATE_MODEL"), "openai/gpt-oss-120b", "openai/gpt-oss-20b", os.getenv("GROQ_MODEL")]
    return list(dict.fromkeys(n.strip() for n in names if n and n.strip()))


def make_client():
    try:
        from groq import Groq
    except ImportError:
        raise AIUnavailableError("Groq is not installed.") from None
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        raise AIUnavailableError("GROQ_API_KEY is not set.")
    return Groq(api_key=key, max_retries=0)


def ask(client, model, messages, timeout=CALL_TIMEOUT, max_tokens=MAX_TOKENS):
    """One JSON completion. Provider errors are raised unchanged."""
    # gpt-oss spends output tokens on reasoning; keep that short.
    extra = {"extra_body": {"reasoning_effort": "low"}} if model.startswith("openai/gpt-oss") else {}
    completion = client.chat.completions.create(
        model=model, messages=messages, temperature=0.1, max_tokens=max_tokens,
        response_format={"type": "json_object"}, timeout=timeout, **extra)
    return completion.choices[0].message.content or ""


def _text(value, limit):
    return " ".join(value.split())[:limit] if isinstance(value, str) else ""


def _bit(value):
    return int(value) if value in (0, 1) else None


def _usable_rows(inputs, tests, clocked):
    rows = []
    for row in tests[:16] if isinstance(tests, list) else []:
        given, wanted = (row.get("in"), row.get("out")) if isinstance(row, dict) else (None, None)
        values = {name: _bit(given.get(name)) for name in inputs if name != CLOCK} if isinstance(given, dict) else {"": None}
        if None not in values.values() and isinstance(wanted, dict):
            rows.append((values, {name: _bit(want) for name, want in wanted.items() if _bit(want) is not None}))
        elif clocked:
            break  # later ticks depend on this one
    return rows


def _run_tests(circuit, inputs, tests):
    """Runs the AI's own rows (clock cycles for memory circuits). Returns how many were usable."""
    clocked = circuit["sequential"]
    labels = {g["label"] for g in circuit["gates"] if g["type"] == "OUTPUT"}
    state = simulate(circuit, {})[1] if clocked else None
    used = 0
    for number, (values, wanted) in enumerate(_usable_rows(inputs, tests, clocked), 1):
        wanted = {name: want for name, want in wanted.items() if name in labels}
        outputs, state, _ = simulate(circuit, {**values, CLOCK: 0} if clocked else values, state)
        readings = [outputs]
        if clocked:
            # The AI is not consistent about showing a cycle before or after its
            # tick, so a row may match either. A wrong sequence matches neither.
            after, state, _ = simulate(circuit, {**values, CLOCK: 1}, state)
            readings.append(after)
        if not any(all(shown[n] == want for n, want in wanted.items()) for shown in readings):
            wrong = {n: outputs[n] for n in wanted if outputs[n] != wanted[n]}
            where = f"In clock cycle {number} (inputs {json.dumps(values)})" if clocked else f"For inputs {json.dumps(values)}"
            raise CircuitError(f"{where} your test says {json.dumps({n: wanted[n] for n in wrong})} but your logic gives "
                               f"{json.dumps(wrong)}. Work out which is right and correct it.")
        used += bool(wanted)
    return used


def check_design(design):
    """Builds the AI's answer and tests it. Raises CircuitError with the reason."""
    if not isinstance(design, dict):
        raise CircuitError("The reply was not a JSON object.")
    if design.get("error"):
        raise NotDigitalError("That doesn't look like a digital logic circuit.")
    inputs = design.get("inputs") or []
    if design.get("states"):
        outputs = design.get("outputs") or []
        if not isinstance(inputs, list) or not isinstance(outputs, list):
            raise CircuitError("Inputs and outputs must be lists of names.")
        names = [o.get("name") if isinstance(o, dict) else o for o in outputs]
        logic = spec_from_states(inputs, design["states"], names)
    else:
        logic = {key: design.get(key) or [] for key in ("inputs", "signals", "registers", "outputs")}
    circuit = build_circuit(logic)
    if circuit["feedback"] and not circuit["sequential"]:
        raise CircuitError('Signals depend on themselves. Use "states" for memory.')
    if circuit["unused_inputs"]:
        raise CircuitError(f"These inputs are never used: {', '.join(circuit['unused_inputs'])}.")
    tested = _run_tests(circuit, inputs, design.get("tests"))
    if tested < (4 if circuit["sequential"] else 1):
        raise CircuitError("Include 6 to 12 consecutive clock cycles in tests, each with every input and output."
                           if circuit["sequential"] else "Include 4 to 6 complete test rows.")
    return {"title": _text(design.get("title"), 100), "note": _text(design.get("note"), 240), "logic": logic, "sequential": circuit["sequential"]}


def _wait_seconds(exc):
    """Seconds the provider asks us to wait when rate limited, else None."""
    if getattr(exc, "status_code", None) != 429:
        return None
    try:
        return float(exc.response.headers["retry-after"])
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


_recent = OrderedDict()  # prompt -> design; repeated prompts cost nothing
_recent_lock = threading.Lock()


def design_circuit(prompt, client=None):
    """
    Returns {title, note, logic, sequential}. Raises NotDigitalError,
    CircuitError (no valid design) or AIUnavailableError.
    """
    if client is not None:
        return _design(prompt, client)
    key = " ".join(prompt.lower().split())
    with _recent_lock:
        if key in _recent:
            _recent.move_to_end(key)
            return copy.deepcopy(_recent[key])
    design = _design(prompt, make_client())
    with _recent_lock:
        _recent[key] = copy.deepcopy(design)
        while len(_recent) > 200:
            _recent.popitem(last=False)
    return design


def design_change(prompt):
    """Like design_circuit for a change to one person's circuit, so nothing is kept."""
    return _design(prompt, make_client())


def _design(prompt, client):
    deadline = time.monotonic() + TOTAL_TIMEOUT
    queue, busy = models(), {}
    request = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": prompt}]
    messages, problem, designs = request, None, 0
    while designs < MAX_DESIGNS:
        remaining = deadline - time.monotonic()
        if not queue and busy:
            # Every model is rate limited: wait for the first one, if it is soon.
            model = min(busy, key=busy.get)
            pause = busy.pop(model) - time.monotonic()
            if pause > remaining - 5:
                break
            time.sleep(max(pause, 0))
            queue.append(model)
            continue
        if not queue or remaining < 2:
            break
        try:
            content = ask(client, queue[0], messages, timeout=min(CALL_TIMEOUT, remaining))
        except Exception as exc:
            logger.warning("Model %s failed (%s)", queue[0], type(exc).__name__)
            if getattr(exc, "status_code", None) in (401, 403):
                break
            model, pause = queue.pop(0), _wait_seconds(exc)
            if pause is not None:
                busy[model] = time.monotonic() + pause + 0.5
            continue
        designs += 1
        try:
            try:
                design = json.loads(content)
            except ValueError:
                raise CircuitError("The reply was not complete, valid JSON.") from None
            return check_design(design)
        except NotDigitalError:
            raise
        except CircuitError as exc:
            logger.info("AI design rejected: %s", exc)
            problem = exc
            messages = [*request, {"role": "assistant", "content": content[:4000] or "{}"},
                        {"role": "user", "content": f"That design was rejected: {exc} Send the full corrected JSON."}]
    if problem:
        raise problem
    raise AIUnavailableError("No AI model answered.")
