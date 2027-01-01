"""
Changes an existing logic circuit: "add a reset", "use only NAND gates", ...

Common changes are exact edits of the equations. Anything else goes to the AI,
together with the current equations.
"""

import copy
import json
import re

from generate.designer import design_change
from generate.synth import CLOCK, CircuitError, build_circuit

_START = r"^(?:please\s+)?(?:can you\s+|could you\s+)?"
_ONLY = re.compile(
    _START + r"(?:(?:re)?build|make|use|convert|change|redo|draw)?\s*(?:it|this|the circuit)?\s*"
    r"(?:to|using|with|from|into)?\s*(?:only|just)?\s*(nand|nor)(?:\s+gates?)?(?:\s+only)?\s*[.!]?$", re.I)
_ADD = _START + r"(?:add|give it|include|put in)\s+(?:an?\s+|the\s+)?(?:synchronous\s+)?"
_RESET = re.compile(_ADD + r"(?:reset|clear)(?:\s+(?:input|button|signal|switch|pin))?\s*[.!]?$", re.I)
_ENABLE = re.compile(_ADD + r"enable(?:\s+(?:input|button|signal|switch|pin))?\s*[.!]?$", re.I)


def _new_input(logic, name):
    used = {*logic["inputs"], *(item["name"] for key in ("signals", "registers", "outputs") for item in logic[key])}
    if name in used:
        raise CircuitError(f"This circuit already has {name}.")
    logic["inputs"] = [*logic["inputs"], name]


def _exact_change(change, logic):
    """Returns (logic, note), or None when the AI has to do it."""
    only = _ONLY.match(change)
    if only:
        gate = only[1].upper()
        return {**logic, "only": gate}, f"Rebuilt with {gate} gates only. It does the same as before."
    if _RESET.match(change):
        if not logic["registers"]:
            raise CircuitError("This circuit has no memory, so there is nothing to reset. Its outputs depend only on the inputs.")
        _new_input(logic, "RESET")
        for reg in logic["registers"]:
            reg["next"] = f"!RESET & ({reg['next']})"
        return logic, "RESET = 1 brings it back to the start the next time CLK turns on."
    if _ENABLE.match(change):
        _new_input(logic, "EN")
        if logic["registers"]:
            for reg in logic["registers"]:
                reg["next"] = f"(EN & ({reg['next']})) | (!EN & {reg['name']})"
            return logic, "It only moves on while EN = 1, and holds while EN = 0."
        for out in logic["outputs"]:
            # An output may show a signal of its own name; keep that signal apart.
            if out["expr"].strip() == out["name"]:
                raise CircuitError("An enable can't be added to this circuit automatically.")
            out["expr"] = f"EN & ({out['expr']})"
        return logic, "The outputs work while EN = 1, and are 0 while EN = 0."
    return None


def change_circuit(change, current):
    """Returns {title, note, logic, source, sequential}. Raises like design_circuit."""
    logic = current.get("logic") if isinstance(current, dict) else None
    if not isinstance(logic, dict):
        raise CircuitError("There is no circuit to change.")
    logic = copy.deepcopy({key: logic.get(key) or [] for key in ("inputs", "signals", "registers", "outputs")}
                          | {key: logic[key] for key in ("labels", "only") if logic.get(key)})
    build_circuit(logic)  # refuses anything malformed
    title = current.get("title")
    title = " ".join(title.split())[:100] if isinstance(title, str) and title.strip() else "Circuit"

    exact = _exact_change(change, logic)
    if exact:
        logic, note = exact
        return {"title": title, "note": note, "logic": logic, "source": "rule-based", "sequential": bool(logic["registers"])}

    shown = {key: logic[key] for key in ("inputs", "signals", "registers", "outputs") if logic[key]}
    design = design_change(
        f"Here is an existing circuit called {json.dumps(title)}:\n{json.dumps(shown)}\n\n"
        f"Change it like this: {change}\n\n"
        "Reply with the complete changed circuit. Keep the names and behaviour of everything the change doesn't touch, "
        "and give it a title that fits the changed circuit. "
        + ('It has registers, so you may use "registers" and "signals" here in the same form; '
           f"every register starts at 0 and {CLOCK} is added automatically." if logic["registers"] else ""))
    if logic.get("only") and not design["sequential"]:
        design["logic"] = {**design["logic"], "only": logic["only"]}
    return {**design, "title": design["title"] or title, "source": "llm"}
