"""
CircuitMind - Generate Module
generate/generate.py

Converts a natural language prompt into a structured circuit JSON.

Digital logic: exact equations (library.py) → AI-written equations (designer.py).
Both are wired and checked by synth.py, and the result carries a "logic" field
from which /export rebuilds the gates.
Everything else (LEDs, motors, ...): LLM → rule-based fallback.
"""

import json
import os
import re
import logging

logger = logging.getLogger(__name__)

from generate.designer import AIUnavailableError, NotDigitalError, ask, design_circuit, make_client, models
from generate.library import from_expression, from_library
from generate.modify import change_circuit
from generate.synth import CircuitError, build_circuit, spec_from_truth_table

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


# ── Input Validation ───────────────────────────────────────────────────────────

def validate_input(prompt: str) -> str:
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("Input cannot be empty. Try: 'make me a LED circuit'")
    if len(prompt.strip()) < 3:
        raise ValueError("Input too short. Try: 'make me a LED circuit'")
    if len(prompt) > 1000:
        raise ValueError("Input too long. Keep it under 1000 characters.")
    return prompt.strip()


# ── Digital Logic ──────────────────────────────────────────────────────────────

def _digital_result(title, note, logic, source, warning=""):
    """
    Describes built logic in the shared circuit format. "components" and
    "connections" are for people and the other modules; "logic" is exact.
    """
    circuit = build_circuit(logic)
    totals, seen, names = {}, {}, {}
    for g in circuit["gates"]:
        totals[g["type"]] = totals.get(g["type"], 0) + 1
    for g in circuit["gates"]:
        kind = g["type"].lower()
        if kind == "input":
            name = f"input_{g['label'].lower()}"
        elif kind == "output":
            name = f"{g['label'].lower()}_output"
        else:
            seen[kind] = seen.get(kind, 0) + 1
            name = f"{kind}{seen[kind]}" if totals[g["type"]] > 1 else kind
        names[g["id"]] = name
    result = {
        "circuit_name": title[:200],
        "components":   list(names.values()),
        "connections":  [f"{names[w['fromId']]} -> {names[w['toId']]}" for w in circuit["wires"]],
        "confidence":   "medium" if warning else "high",
        "description":  note or title,
        "source":       source,
        "logic":        logic,
    }
    if warning:
        result["warning"] = warning
    return result


_ONLY_GATE = re.compile(
    r"[\s,]+(?:using|with|from|by using)\s+(?:only\s+|just\s+)?(?:\d+\s+)?(nand|nor)(?:\s+gates?)?(?:\s+only)?\s*[.!]?$", re.I)


def split_gate_restriction(prompt: str) -> tuple:
    """'full adder using only NAND gates' -> ('full adder', 'NAND')"""
    match = _ONLY_GATE.search(prompt)
    return (prompt[:match.start()], match[1].upper()) if match and match.start() >= 3 else (prompt, None)


def _restrict(design: dict, only) -> dict:
    if not only:
        return design
    return {**design, "title": f"{design['title']} ({only} Only)", "logic": {**design["logic"], "only": only}}


def generate_exact(prompt: str) -> dict | None:
    """Equations and standard circuits, without AI. Raises CircuitError if unsupported."""
    found = from_expression(prompt) or from_library(prompt)
    if not found:
        rest, only = split_gate_restriction(prompt)
        found = only and (from_expression(rest) or from_library(rest))
        found = found and _restrict(found, only)
    return _digital_result(found["title"], found["note"], found["logic"], "rule-based") if found else None


def generate_from_truth_table(title: str, inputs: list, outputs: list, rows: list) -> dict:
    logic = spec_from_truth_table(inputs, outputs, rows)
    return _digital_result(title, "Built from the truth table.", logic, "truth-table")


def _ai_warning(sequential: bool) -> str:
    return (
        "Designed by AI and checked on a sample sequence. Step through it with CLK to confirm it does what you want."
        if sequential else
        "Designed by AI and checked on sample inputs. Confirm it with the truth table."
    )


def generate_with_ai_logic(prompt: str) -> dict:
    rest, only = split_gate_restriction(prompt)
    design = design_circuit(rest)
    design = _restrict({**design, "title": design["title"] or rest}, only)
    return _digital_result(design["title"], design["note"], design["logic"], "llm", _ai_warning(design["sequential"]))


# ── Rule-Based Fallback ────────────────────────────────────────────────────────

_RULES = [
    # ── Analog / IC Circuits ─────────────────────────────────────────────────────
    (["led", "(?<!traffic )light"],                         "LED Circuit",              ["battery", "resistor", "led"],                          ["battery -> resistor -> led"],                        "Basic LED circuit with current-limiting resistor"),
    (["motor"],                                "Motor Circuit",            ["battery", "switch", "dc_motor"],                       ["battery -> switch -> dc_motor"],                     "Basic DC motor circuit with on/off switch"),
    (["buzzer"],                               "Buzzer Circuit",           ["battery", "resistor", "buzzer"],                       ["battery -> resistor -> buzzer"],                     "Buzzer circuit with resistor for sound output"),
    (["fan"],                                  "Fan Circuit",              ["battery", "switch", "capacitor", "dc_motor"],          ["battery -> switch -> capacitor -> dc_motor"],        "Fan circuit with capacitor for smooth startup"),
    (["temperature", "sensor"],                "Temperature Sensor",       ["battery", "thermistor", "resistor", "microcontroller"],["battery -> thermistor -> resistor -> microcontroller"],"Temperature sensing circuit using thermistor"),
    (["solar"],                                "Solar Charging Circuit",   ["solar_cell", "diode", "charge_controller", "battery"],["solar_cell -> diode -> charge_controller -> battery"],"Solar panel battery charging circuit"),
    (["555", "ne555", "lm555", "timer"],       "555 Timer Circuit",        ["battery", "555_timer", "resistor", "capacitor", "led"],["battery -> 555_timer -> resistor -> capacitor -> led"],"555 timer astable multivibrator"),
    (["rc", "filter"],                         "RC Filter Circuit",        ["power_supply", "resistor", "capacitor"],              ["power_supply -> resistor -> capacitor -> ground"],    "RC low-pass filter circuit"),
]

def _build_rule_patterns(rules):
    """
    Precompiles a regex per rule that enforces alphanumeric token boundaries
    and accepts standard English plural inflections ('s', 'es').
    """
    compiled = []
    for keywords, name, components, connections, description in rules:
        patterns = []
        for kw in keywords:
            escaped = kw if kw.startswith("(?") else re.escape(kw)
            if kw.endswith(('x', 'ch', 'sh')):
                pat = rf'(?<![a-z0-9]){escaped}(?:es|s)?(?![a-z0-9])'
            else:
                pat = rf'(?<![a-z0-9]){escaped}s?(?![a-z0-9])'
            patterns.append(pat)
        combined_re = re.compile("|".join(patterns), re.IGNORECASE)
        compiled.append((combined_re, name, components, connections, description))
    return compiled

_COMPILED_RULES = _build_rule_patterns(_RULES)

def generate_with_rules(prompt: str) -> dict:
    try:
        exact = generate_exact(prompt)
    except CircuitError as exc:
        return _error(str(exc), "UNSUPPORTED")
    if exact:
        return exact
    p = prompt.lower()
    for pattern, name, components, connections, description in _COMPILED_RULES:
        if pattern.search(p):
            return {
                "circuit_name": name,
                "components":   list(components),
                "connections":  list(connections),
                "confidence":   "high",
                "description":  description,
                "source":       "rule-based",
            }
    return {
        "circuit_name": "Unknown",
        "components":   [],
        "connections":  [],
        "confidence":   "low",
        "description":  "Circuit not recognised. Try: 4-bit adder, 4-to-1 multiplexer, A AND B OR C, led, motor, 555 timer, rc filter.",
        "source":       "rule-based",
    }


# ── LLM Generation ────────────────────────────────────────────────────────────

_SYSTEM_PROMPT = (
    "You are a generator of electronic (non-logic) circuits. "
    "Convert user requests into circuit JSON. "
    "Reply ONLY with valid JSON — no explanation, no markdown, no code blocks.\n"
    "IMPORTANT: Use ONLY these exact component names — no prefixes, values, or modifiers:\n"
    "battery, power_supply, solar_cell, resistor, capacitor, inductor, potentiometer, "
    "diode, led, zener_diode, transistor, npn_transistor, pnp_transistor, mosfet, "
    "op_amp, 555_timer, arduino, microcontroller, "
    "buzzer, motor, dc_motor, speaker, relay, display, lcd, "
    "ldr, thermistor, photodiode, button, switch, sensor, "
    "ground, fuse, transformer"
)

_USER_TEMPLATE = (
    'Convert this into a circuit JSON:\n\n"{prompt}"\n\n'
    "Use exactly this format:\n"
    '{{\n'
    '  "circuit_name": "name of circuit",\n'
    '  "components": ["component1", "component2"],\n'
    '  "connections": ["comp1 -> comp2 -> comp3"],\n'
    '  "confidence": "high",\n'
    '  "description": "one line explanation"\n'
    '}}'
)

def generate_with_llm(prompt: str) -> dict:
    client = make_client()
    messages = [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "user",   "content": _USER_TEMPLATE.format(prompt=prompt)},
    ]
    raw, failure = None, None
    for model in models():
        try:
            raw = ask(client, model, messages, max_tokens=1500)
            break
        except Exception as exc:
            failure = exc
    if raw is None:
        raise failure

    result = json.loads(raw)   # raises JSONDecodeError if invalid
    if not isinstance(result, dict) or not all(isinstance(result.get(k), list) and all(isinstance(x, str) and x.strip() for x in result[k]) for k in ("components", "connections")) or not isinstance(result.get("circuit_name"), str):
        raise ValueError("Invalid LLM circuit schema")
    from utils.circuit_schema import validate_circuit
    result = validate_circuit(result)
    result["source"] = "llm"
    return result


# ── Public API ────────────────────────────────────────────────────────────────

def _error(message: str, code: str) -> dict:
    return {"error": message, "error_code": code, "components": [], "connections": []}


def modify_circuit(change: str, current: dict) -> dict:
    """
    Applies a change such as "add a reset" to {"title", "logic"}.
    Never raises; errors come back like those of generate_circuit.
    """
    try:
        result = change_circuit(validate_input(change), current)
        warning = _ai_warning(result["sequential"]) if result["source"] == "llm" else ""
        return _digital_result(result["title"], result["note"], result["logic"], result["source"], warning)
    except NotDigitalError:
        return _error("That change needs parts that aren't digital logic, so it can't be drawn here.", "NOT_DIGITAL")
    except CircuitError as e:
        logger.warning("Change not possible: %s", e)
        return _error(str(e), "UNSUPPORTED")
    except ValueError as e:
        return _error(str(e), "INVALID_INPUT")
    except AIUnavailableError as e:
        logger.warning("AI change unavailable: %s", e)
        return _error('The AI is unavailable right now. "Use only NAND gates", "add a reset" and "add an enable" still work.', "AI_UNAVAILABLE")


def generate_circuit(user_prompt: str, digital_only: bool = False) -> dict:
    """
    Main entry point.
    Input:  user text e.g. 'make me a LED circuit' or '4-bit adder'
    Output: circuit JSON dict — never raises, always returns.
    digital_only: for the BoolForge canvas, which can only show logic gates.
    """
    try:
        clean_prompt = validate_input(user_prompt)
        exact = generate_exact(clean_prompt)
    except CircuitError as e:
        return _error(str(e), "UNSUPPORTED")
    except ValueError as e:
        return _error(str(e), "INVALID_INPUT")
    if exact:
        return exact

    offline = os.getenv("CIRCUITMIND_OFFLINE", "").lower() in {"1", "true", "yes"}
    try:
        if offline:
            raise AIUnavailableError("Offline mode is on.")
        return generate_with_ai_logic(clean_prompt)
    except NotDigitalError:
        if digital_only:
            return _error('Only digital logic circuits can be drawn here. Try "full adder", "4-to-1 multiplexer" or "A AND B OR C".', "NOT_DIGITAL")
    except CircuitError as e:
        logger.warning("No valid AI design: %s", e)
        if digital_only:
            if "-only versions" in str(e):
                return _error(str(e), "UNSUPPORTED")
            return _error("The AI could not produce a correct circuit for that. Try describing the inputs and outputs in more detail.", "NO_VALID_DESIGN")
    except AIUnavailableError as e:
        logger.warning("AI design unavailable: %s", e)
        if digital_only:
            return _error('AI generation is unavailable right now. Standard circuits ("4-bit adder") and equations ("A AND B OR C") still work.', "AI_UNAVAILABLE")
        return generate_with_rules(clean_prompt)

    try:
        return generate_with_llm(clean_prompt)
    except Exception as e:
        logger.warning("LLM unavailable (%s), falling back to rule-based generation", type(e).__name__)
        return generate_with_rules(clean_prompt)
