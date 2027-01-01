"""
Turns Boolean equations into a wired gate graph for the BoolForge canvas.

A "logic" spec is a plain dict:
    inputs:    ["A", "B"]
    signals:   [{"name", "expr"}]   named intermediate values (optional)
    registers: [{"name", "next"}]   rising-edge flip-flops (optional)
    outputs:   [{"name", "expr"}]
    labels:    {"name": "label"}    display labels (optional)
    only:      "NAND" or "NOR"      build with that gate alone (optional)

Callers supply only logic. Wiring is always produced here, so a circuit can
never contain unknown parts or unconnected pins.
"""

import re

MAX_GATE_INPUTS = 8  # same limit as the BoolForge canvas
MAX_INPUTS = 20
MAX_OUTPUTS = 32
MAX_GATES = 200      # same limits as utils.circuit_schema
MAX_WIRES = 500
MAX_EXPR_LENGTH = 4000
MAX_DEPTH = 50
SETTLE_STEPS = 100   # same limit as the BoolForge simulator
CLOCK = "CLK"

_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,39}")
_TOKEN = re.compile(r"\s*(?:([A-Za-z_][A-Za-z0-9_]*)|([0-9]+)|(&&|\|\||\S))")
_WORDS = {"AND": "and", "OR": "or", "XOR": "xor", "XNOR": "xnor", "NAND": "nand", "NOR": "nor", "NOT": "not"}
_SYMBOLS = {
    "&": "and", "&&": "and", "*": "and", "·": "and", "•": "and", ".": "and", "∧": "and",
    "|": "or", "||": "or", "+": "or", "∨": "or",
    "^": "xor", "⊕": "xor", "⊙": "xnor",
    "!": "not", "~": "not", "¬": "not",
    "'": "post", "’": "post", "(": "(", ")": ")",
}
_LEVELS = (("or", "nor"), ("xor", "xnor"), ("and", "nand"))


class CircuitError(ValueError):
    """The requested logic cannot be built. The message is safe to show."""


# ── Expression parser ──────────────────────────────────────────────────────────
# AST nodes: ("name", n), ("const", 0|1), ("not", x), (op, [args])

def parse_expression(text, textbook=False):
    """textbook=True also reads AB as A AND B."""
    if not isinstance(text, str) or not text.strip():
        raise CircuitError("Empty expression.")
    if len(text) > MAX_EXPR_LENGTH:
        raise CircuitError("Expression is too long.")
    tokens = []
    for word, digits, symbol in _TOKEN.findall(text.strip()):
        if word:
            op = _WORDS.get(word.upper())
            if op:
                tokens.append((op, None))
            elif textbook and len(word) > 1 and word.isalpha() and word.isupper():
                tokens.extend(("name", letter) for letter in word)
            else:
                tokens.append(("name", word))
        elif digits:
            if digits not in ("0", "1"):
                raise CircuitError(f'Unexpected number "{digits[:20]}".')
            tokens.append(("const", int(digits)))
        elif symbol in _SYMBOLS:
            tokens.append((_SYMBOLS[symbol], None))
        else:
            raise CircuitError(f'Unexpected symbol "{symbol}".')

    pos = 0

    def peek():
        return tokens[pos][0] if pos < len(tokens) else None

    def unary(depth):
        nonlocal pos
        if depth > MAX_DEPTH:
            raise CircuitError("Expression is nested too deeply.")
        kind = peek()
        if kind == "not":
            pos += 1
            node = ("not", unary(depth + 1))
        elif kind == "(":
            pos += 1
            node = binary(0, depth + 1)
            if peek() != ")":
                raise CircuitError("Missing closing parenthesis.")
            pos += 1
        elif kind in ("name", "const"):
            node = tokens[pos]
            pos += 1
        else:
            raise CircuitError("Expression is incomplete.")
        while peek() == "post":
            pos += 1
            node = ("not", node)
        return node

    def binary(level, depth):
        nonlocal pos
        if level == len(_LEVELS):
            return unary(depth)
        left = binary(level + 1, depth)
        while True:
            op = peek()
            if op in _LEVELS[level]:
                pos += 1
            elif textbook and level == 2 and op in ("name", "const", "not", "("):
                op = "and"
            else:
                return left
            right = binary(level + 1, depth)
            # A & B & C becomes one 3-input gate.
            if left[0] == op and op in ("and", "or", "xor"):
                left = (op, [*left[1], right])
            else:
                left = (op, [left, right])

    ast = binary(0, 0)
    if pos != len(tokens):
        raise CircuitError("Expression has unexpected extra text.")
    return ast


def names_in(ast):
    if ast[0] == "name":
        return {ast[1]}
    if ast[0] == "const":
        return set()
    return names_in(ast[1]) if ast[0] == "not" else set().union(*map(names_in, ast[1]))


def format_expression(ast):
    if ast[0] in ("name", "const"):
        return str(ast[1])
    if ast[0] == "not":
        return f"!({format_expression(ast[1])})"
    return "(" + f" {ast[0].upper()} ".join(map(format_expression, ast[1])) + ")"


# ── Validation ─────────────────────────────────────────────────────────────────

def _check_spec(spec):
    if not isinstance(spec, dict):
        raise CircuitError("Circuit description is not an object.")
    parts = {}
    for key in ("inputs", "signals", "registers", "outputs"):
        value = spec.get(key) or []
        if not isinstance(value, list):
            raise CircuitError(f'"{key}" must be a list.')
        if key != "inputs" and not all(isinstance(item, dict) for item in value):
            raise CircuitError(f'"{key}" must contain objects.')
        parts[key] = value
    inputs, signals, registers, outputs = parts.values()
    if not inputs and not registers:
        raise CircuitError("The circuit has no inputs.")
    if len(inputs) > MAX_INPUTS:
        raise CircuitError(f"The circuit needs {len(inputs)} inputs; the limit is {MAX_INPUTS}.")
    if not outputs:
        raise CircuitError("The circuit has no outputs.")
    if len(outputs) > MAX_OUTPUTS:
        raise CircuitError(f"The circuit has too many outputs (limit {MAX_OUTPUTS}).")
    if len(signals) + len(registers) > MAX_GATES:
        raise CircuitError("The circuit is too large.")

    seen = set()

    def claim(name):
        if not isinstance(name, str) or not _NAME.fullmatch(name):
            raise CircuitError(f'Invalid name "{str(name)[:40]}".')
        if name.upper() in _WORDS:
            raise CircuitError(f'"{name}" is an operator and cannot be used as a name.')
        if name in seen:
            raise CircuitError(f'The name "{name}" is used twice.')
        seen.add(name)

    for name in inputs:
        claim(name)
    for item in signals + registers:
        claim(item.get("name"))
    listed = set()
    for item in outputs:
        name, expr = item.get("name"), item.get("expr")
        # An output may simply show a signal or register of the same name.
        shows = isinstance(name, str) and name in seen and isinstance(expr, str) and expr.strip() == name
        if isinstance(name, str) and name in listed:
            raise CircuitError(f'The output "{name}" is listed twice.')
        if not shows:
            claim(name)
        listed.add(name)
    return inputs, signals, registers, outputs


def _expand_registers(inputs, signals, registers):
    """
    Each flip-flop is a master/slave pair of latches. The third (redundant)
    term of each latch covers the moment the clock changes, so no state is lost.
    """
    if not registers:
        return inputs, signals
    signals = list(signals)
    for reg in registers:
        q = reg["name"]
        d, m = f"{q}__d", f"{q}__m"
        signals += [
            {"name": d, "expr": reg.get("next")},
            {"name": m, "expr": f"(!{CLOCK} & {d}) | ({CLOCK} & {m}) | ({d} & {m})"},
            {"name": q, "expr": f"({CLOCK} & {m}) | (!{CLOCK} & {q}) | ({m} & {q})"},
        ]
    return (inputs if CLOCK in inputs else [CLOCK, *inputs]), signals


# ── Builder ────────────────────────────────────────────────────────────────────
# A ref is an int (node index), _Const, or _Loop (a name still being built).

class _Const(int):
    pass


class _Loop(str):
    pass


class _Builder:
    def __init__(self, inputs, definitions, only=None):
        self.only = only
        self.nodes = []      # [type, [refs]]
        self.shared = {}
        self.built = {}
        self.building = set()
        self.feedback = False
        for name in inputs:
            self.built[name] = len(self.nodes)
            self.nodes.append(["INPUT", []])
        self.defs = {}
        for item in definitions:
            if item["name"] not in self.built and item["name"] not in self.defs:
                self.defs[item["name"]] = parse_expression(item.get("expr"))

    def gate(self, kind, refs):
        if self.only and kind != self.only:
            return self.universal(kind, list(refs))
        key = (kind, *refs)
        if key not in self.shared:
            if len(self.nodes) >= MAX_GATES:
                raise CircuitError("The circuit is too large.")
            self.shared[key] = len(self.nodes)
            self.nodes.append([kind, list(refs)])
        return self.shared[key]

    def universal(self, kind, refs):
        """The same function from NAND gates alone, or from NOR gates alone."""
        u = self.only
        if kind == "NOT":
            return self.gate(u, [refs[0], refs[0]])
        direct, inverted = ("AND", "OR") if u == "NAND" else ("OR", "AND")
        if kind == direct:
            return self.invert(self.gate(u, refs))
        if kind == inverted:
            return self.gate(u, [self.invert(r) for r in refs])
        if kind in ("NAND", "NOR"):
            return self.invert(self.gate({"NAND": "AND", "NOR": "OR"}[kind], refs))
        # Four gates make XOR from NAND, or XNOR from NOR.
        natural = "XOR" if u == "NAND" else "XNOR"
        result = refs[0]
        for ref in refs[1:]:
            middle = self.gate(u, [result, ref])
            result = self.gate(u, [self.gate(u, [result, middle]), self.gate(u, [ref, middle])])
            if natural == "XNOR" and ref is not refs[-1]:
                result = self.invert(result)
        return result if kind == natural else self.invert(result)

    def invert(self, ref):
        if isinstance(ref, _Const):
            return _Const(1 - ref)
        if not isinstance(ref, _Loop):
            kind, refs = self.nodes[ref]
            if kind == "NOT" or (kind == self.only and len(refs) == 2 and refs[0] == refs[1]):
                return refs[0]
        return self.gate("NOT", [ref])

    def wide(self, kind, refs):
        while len(refs) > MAX_GATE_INPUTS:
            refs = [self.gate(kind, refs[:MAX_GATE_INPUTS]), *refs[MAX_GATE_INPUTS:]]
        return self.gate(kind, refs)

    def combine(self, op, refs):
        consts = [r for r in refs if isinstance(r, _Const)]
        if op in ("xnor", "nand", "nor"):
            if consts or refs[0] == refs[1]:
                return self.invert(self.combine({"xnor": "xor", "nand": "and", "nor": "or"}[op], refs))
            return self.gate(op.upper(), refs)
        values = [r for r in refs if not isinstance(r, _Const)]
        if op == "xor":
            odd = [r for r in dict.fromkeys(values) if values.count(r) % 2]
            ref = _Const(0) if not odd else odd[0] if len(odd) == 1 else self.wide("XOR", odd)
            return self.invert(ref) if sum(consts) % 2 else ref
        absorbing = 0 if op == "and" else 1
        if absorbing in consts:
            return _Const(absorbing)
        unique = list(dict.fromkeys(values))
        if not unique:
            return _Const(1 - absorbing)
        return unique[0] if len(unique) == 1 else self.wide(op.upper(), unique)

    def evaluate(self, ast):
        if ast[0] == "const":
            return _Const(ast[1])
        if ast[0] == "name":
            return self.resolve(ast[1])
        if ast[0] == "not":
            return self.invert(self.evaluate(ast[1]))
        return self.combine(ast[0], [self.evaluate(arg) for arg in ast[1]])

    def resolve(self, name):
        if name in self.built:
            return self.built[name]
        if name not in self.defs:
            raise CircuitError(f'"{name}" is used but never defined.')
        if name in self.building:
            self.feedback = True
            return _Loop(name)
        self.building.add(name)
        ref = self.evaluate(self.defs[name])
        self.building.discard(name)
        self.built[name] = ref
        return ref

    def node_for(self, ref):
        """Follows feedback names to a real gate."""
        trail = set()
        while isinstance(ref, _Loop):
            if ref in trail:
                raise CircuitError(f'"{ref}" is defined only in terms of itself.')
            trail.add(ref)
            ref = self.built[ref]
        if isinstance(ref, _Const):
            # The canvas has no constant source: A AND NOT A is 0, A OR NOT A is 1.
            return self.gate("OR" if ref else "AND", [0, self.gate("NOT", [0])])
        return ref


def build_circuit(spec):
    """Returns {gates, wires, unused_inputs, feedback, sequential} or raises CircuitError."""
    try:
        return _build(spec)
    except RecursionError:
        raise CircuitError("The circuit is nested too deeply.") from None


def _build(spec):
    inputs, signals, registers, outputs = _check_spec(spec)
    inputs, signals = _expand_registers(inputs, signals, registers)
    only = spec.get("only")
    if only not in (None, "NAND", "NOR"):
        raise CircuitError('"only" must be NAND or NOR.')
    if only and registers:
        # All wires start at 0, which makes flip-flops built this way oscillate.
        raise CircuitError(f"{only}-only versions are supported for circuits without memory. Ask for this one without that limit.")
    builder = _Builder(inputs, [*signals, *outputs], only)
    for name in list(builder.defs):
        builder.resolve(name)
    nodes = builder.nodes
    output_nodes = [builder.node_for(builder.built[o["name"]]) for o in outputs]
    i = 0
    while i < len(nodes):  # node_for may add gates
        nodes[i][1] = [builder.node_for(ref) for ref in nodes[i][1]]
        i += 1

    # Keep only logic that reaches an output.
    used, stack = set(), list(output_nodes)
    while stack:
        node = stack.pop()
        if node not in used:
            used.add(node)
            stack.extend(nodes[node][1])

    labels = spec.get("labels") or {}
    if not isinstance(labels, dict) or any(
        not isinstance(v, str) or not v.strip() or len(v) > 40 or not v.isprintable() for v in labels.values()
    ):
        raise CircuitError("Invalid labels.")
    gates, wires, ids = [], [], {}

    def place(kind, label, count):
        gates.append({
            "id": len(gates), "type": kind, "x": 0, "y": 0, "inputs": count,
            "hasOutput": kind != "OUTPUT", "output": None,
            "inputValues": [False] if kind == "INPUT" else [], "label": label,
        })
        return gates[-1]["id"]

    def connect(source, target, pin):
        wires.append({"id": len(wires), "fromId": source, "toId": target, "toIndex": pin})

    for i, (kind, refs) in enumerate(nodes):
        if i < len(inputs):
            ids[i] = place(kind, labels.get(inputs[i], inputs[i]), 0)
        elif i in used:
            ids[i] = place(kind, kind, len(refs))
    for i in sorted(used):
        for pin, ref in enumerate(nodes[i][1]):
            connect(ids[ref], ids[i], pin)
    for item, node in zip(outputs, output_nodes):
        connect(ids[node], place("OUTPUT", labels.get(item["name"], item["name"]), 1), 0)
    if len(gates) > MAX_GATES or len(wires) > MAX_WIRES:
        raise CircuitError("The circuit is too large.")
    return {
        "gates": gates, "wires": wires,
        "unused_inputs": [name for i, name in enumerate(inputs) if i not in used],
        "feedback": builder.feedback, "sequential": bool(registers),
    }


# ── Simulation (same algorithm as the BoolForge canvas) ────────────────────────
_LOGIC = {
    "AND": all, "OR": any, "NOT": lambda v: not v[0], "OUTPUT": lambda v: v[0],
    "NAND": lambda v: not all(v), "NOR": lambda v: not any(v),
    "XOR": lambda v: sum(v) % 2 == 1, "XNOR": lambda v: sum(v) % 2 == 0,
}


def simulate(circuit, values, state=None):
    """Returns (outputs, state, stable). Pass state back in to keep memory."""
    pins = {g["id"]: {} for g in circuit["gates"]}
    for w in circuit["wires"]:
        pins[w["toId"]][w["toIndex"]] = w["fromId"]
    sources = {gid: [p[i] for i in sorted(p)] for gid, p in pins.items()}
    logic = [g for g in circuit["gates"] if g["type"] != "INPUT"]
    now = {
        g["id"]: bool(values.get(g["label"])) if g["type"] == "INPUT" else (state or {}).get(g["id"], False)
        for g in circuit["gates"]
    }
    stable = False
    for _ in range(SETTLE_STEPS):
        changed = {}
        for g in logic:
            value = bool(_LOGIC[g["type"]]([now[s] for s in sources[g["id"]]]))
            if value != now[g["id"]]:
                changed[g["id"]] = value
        if not changed:
            stable = True
            break
        now = {**now, **changed}
    return {g["label"]: int(now[g["id"]]) for g in logic if g["type"] == "OUTPUT"}, now, stable


def spec_from_states(inputs, states, output_names):
    """
    Equations for a state machine. The first state is the start state.
    states: [{"name", "next": "S1" or [{"if": expr, "to": "S1"}, ..., {"to": "S0"}],
              "out": {"Y": 1 or expr}}]   conditions are tried in order;
    a state with no matching condition stays where it is.
    """
    if not isinstance(states, list) or not 2 <= len(states) <= 16 or not all(isinstance(s, dict) for s in states):
        raise CircuitError("A state machine needs 2 to 16 states.")
    names = [s.get("name") for s in states]
    if not all(isinstance(n, str) and n for n in names) or len(set(names)) != len(names):
        raise CircuitError("Every state needs its own name.")
    if not output_names or not all(isinstance(n, str) for n in output_names) or not all(isinstance(n, str) for n in inputs):
        raise CircuitError("Inputs and outputs must be lists of names.")
    bits = max(1, (len(states) - 1).bit_length())
    # Names the AI did not use, so they cannot clash.
    taken = {*inputs, *output_names}
    prefix = next(x for x in ("Q", "ST", "STATE", "FF_STATE") if not any(f"{x}{i}" in taken for i in range(bits)))
    qs = [f"{prefix}{i}" for i in range(bits)]
    signals, into = [], [[] for _ in qs]
    outs = {name: [] for name in output_names}
    for i, state in enumerate(states):
        here = f"at_{i}__s"
        signals.append({"name": here, "expr": " & ".join(q if i >> b & 1 else f"!{q}" for b, q in enumerate(qs))})
        moves = state.get("next")
        moves = [{"to": moves}] if isinstance(moves, str) else moves
        if not isinstance(moves, list) or not all(isinstance(m, dict) for m in moves):
            raise CircuitError(f'State "{names[i]}" has no valid "next".')
        earlier = []
        for move in [*moves, {"to": names[i]}]:
            if move.get("to") not in names:
                raise CircuitError(f'State "{names[i]}" goes to an unknown state "{str(move.get("to"))[:40]}".')
            always = move.get("if") in (None, "", 1, "1", True)
            condition = "1" if always else format_expression(parse_expression(move["if"]))
            term = " & ".join([here, f"({condition})", *(f"!({e})" for e in earlier)])
            for b in range(bits):
                if names.index(move["to"]) >> b & 1:
                    into[b].append(f"({term})")
            if always:
                break
            earlier.append(condition)
        shown = state.get("out") or {}
        if not isinstance(shown, dict) or not set(shown) <= set(outs):
            raise CircuitError(f'State "{names[i]}" sets an output that is not listed in "outputs".')
        for name, value in shown.items():
            value = str(int(value)) if isinstance(value, (bool, int)) else value
            outs[name].append(f"({here} & ({format_expression(parse_expression(value))}))")
    return {
        "inputs": list(inputs), "signals": signals,
        "registers": [{"name": q, "next": " | ".join(terms) or "0"} for q, terms in zip(qs, into)],
        "outputs": [{"name": name, "expr": " | ".join(terms) or "0"} for name, terms in outs.items()],
    }


def spec_from_truth_table(inputs, outputs, rows):
    """Sum-of-products equations for a truth table. Every row is verified."""
    if not 1 <= len(inputs) <= 6:
        raise CircuitError("Truth tables can have 1 to 6 inputs.")
    if len(set(inputs)) != len(inputs) or len(set(outputs)) != len(outputs) or set(inputs) & set(outputs):
        raise CircuitError("Truth table column names must be unique.")
    for row in rows:
        for name in [*inputs, *outputs]:
            if row.get(name) not in (0, 1):
                raise CircuitError(f'The truth table has no 0/1 value for "{name}".')
    # Port names such as "Q'" are fine as labels but not in equations.
    alias = [f"i{i}" for i in range(len(inputs))]
    equations = []
    for o, name in enumerate(outputs):
        terms = [
            "(" + " & ".join(("" if row[col] else "!") + a for a, col in zip(alias, inputs)) + ")"
            for row in rows if row[name]
        ]
        equations.append({"name": f"o{o}", "expr": " | ".join(dict.fromkeys(terms)) or "0"})
    spec = {
        "inputs": alias, "outputs": equations,
        "labels": {**dict(zip(alias, inputs)), **{f"o{o}": name for o, name in enumerate(outputs)}},
    }
    circuit = build_circuit(spec)
    for row in rows:
        result, _, _ = simulate(circuit, row)
        if any(result[name] != row[name] for name in outputs):
            raise CircuitError("The truth table contradicts itself.")
    return spec
