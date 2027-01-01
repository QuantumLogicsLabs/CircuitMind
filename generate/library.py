"""
Exact equations for standard digital circuits, at any sensible size.

These need no AI, so they are instant and always correct. A prompt matches only
when it says nothing else: "full adder" is answered here, "full adder using
only NAND gates" goes to the AI.
"""

import re

from generate.synth import MAX_INPUTS, CircuitError, format_expression, names_in, parse_expression, spec_from_states


def _out(name, expr=None):
    return {"name": name, "expr": expr or name}


def _down(prefix, n):
    return [f"{prefix}{i}" for i in reversed(range(n))]


def _letters(n):
    return [chr(65 + i) for i in range(n)]


def _minterm(names, value):
    """Product term that is 1 when names (most significant first) equal value."""
    return " & ".join(("" if value >> (len(names) - 1 - i) & 1 else "!") + n for i, n in enumerate(names))


def _size(value, default, low, high, what):
    n = default if value is None else int(value)
    if not low <= n <= high:
        raise CircuitError(f"Supported sizes for a {what} are {low} to {high}. Please pick a size in that range.")
    return n


def _log2(n, what):
    if n & (n - 1):
        raise CircuitError(f"The number of lines on a {what} must be 2, 4, 8 or 16.")
    return n.bit_length() - 1


def _circuit(title, inputs, outputs, signals=(), registers=(), note=""):
    return {"title": title, "note": note, "logic": {
        "inputs": list(inputs), "signals": list(signals), "registers": list(registers), "outputs": list(outputs)}}


# ── Gates and arithmetic ───────────────────────────────────────────────────────

def _gate(kind, count):
    op = kind.upper()
    if op in ("NOT", "INVERTER"):
        return _circuit("NOT Gate Circuit", ["A"], [_out("Y", "!A")])
    n = _size(count, 2, 2, 8, "gate (in inputs)")
    names = _letters(n)
    base = {"NAND": "AND", "NOR": "OR", "XNOR": "XOR"}.get(op)
    expr = f"!({f' {base} '.join(names)})" if base and n > 2 else f" {op} ".join(names)
    return _circuit(f"{n}-Input {op} Gate Circuit", names, [_out("Y", expr)])


def _half_adder():
    return _circuit("Half Adder Circuit", "AB", [_out("SUM", "A ^ B"), _out("CARRY", "A & B")])


def _half_subtractor():
    return _circuit("Half Subtractor Circuit", "AB", [_out("DIFF", "A ^ B"), _out("BORROW", "!A & B")])


def _full_adder():
    return _circuit("Full Adder Circuit", ["A", "B", "CIN"],
                    [_out("SUM", "P ^ CIN"), _out("COUT", "(A & B) | (P & CIN)")], [_out("P", "A ^ B")])


def _full_subtractor():
    return _circuit("Full Subtractor Circuit", ["A", "B", "BIN"],
                    [_out("DIFF", "P ^ BIN"), _out("BOUT", "(!A & B) | (!P & BIN)")], [_out("P", "A ^ B")])


def _ripple(count, mode, carry_in=False):
    """mode: add, sub or addsub (M = 0 adds, M = 1 subtracts)."""
    n = _size(count, 4, 1, 8, "multi-bit adder or subtractor (in bits)")
    signals = [_out("c0", {"add": "CIN" if carry_in else "0", "sub": "1", "addsub": "M"}[mode])]
    for i in range(n):
        b = {"add": f"B{i}", "sub": f"!B{i}", "addsub": f"B{i} ^ M"}[mode]
        signals += [_out(f"b{i}", b), _out(f"p{i}", f"A{i} ^ b{i}"), _out(f"c{i + 1}", f"(A{i} & b{i}) | (p{i} & c{i})")]
    extra = ["CIN"] if carry_in else ["M"] if mode == "addsub" else []
    letter = "D" if mode == "sub" else "S"
    last = _out("BORROW", f"!c{n}") if mode == "sub" else _out("COUT", f"c{n}")
    title = {"add": "Ripple Carry Adder", "sub": "Subtractor", "addsub": "Adder/Subtractor"}[mode]
    return _circuit(f"{n}-Bit {title}", _down("A", n) + _down("B", n) + extra,
                    [last] + [_out(f"{letter}{i}", f"p{i} ^ c{i}") for i in reversed(range(n))], signals,
                    note="M = 0 adds, M = 1 subtracts." if mode == "addsub" else "")


def _multiplier(count):
    n = _size(count, 2, 2, 4, "multiplier (in bits)")
    signals = [_out(f"r0_{i}", f"A{i} & B0") for i in range(n)]
    total, product = [f"r0_{i}" for i in range(n)] + ["0"], []
    for j in range(1, n):
        product.append(total[0])
        high, carry, row = total[1:], "0", []
        for i in range(n):
            k = f"{j}_{i}"
            signals += [
                _out(f"t{k}", f"A{i} & B{j}"), _out(f"x{k}", f"{high[i]} ^ t{k}"),
                _out(f"r{k}", f"x{k} ^ {carry}"), _out(f"k{k}", f"({high[i]} & t{k}) | (x{k} & {carry})"),
            ]
            carry = f"k{k}"
            row.append(f"r{k}")
        total = [*row, carry]
    product += total
    return _circuit(f"{n}-Bit Multiplier", _down("A", n) + _down("B", n),
                    [_out(f"P{i}", product[i]) for i in reversed(range(2 * n))], signals)


# ── Selection and coding ───────────────────────────────────────────────────────

def _mux(lines):
    n = _size(lines, 2, 2, 16, "multiplexer (in data lines)")
    select = _down("S", _log2(n, "multiplexer"))
    return _circuit(f"{n}-to-1 Multiplexer", [f"D{i}" for i in range(n)] + select,
                    [_out("Y", " | ".join(f"(D{i} & {_minterm(select, i)})" for i in range(n)))])


def _demux(lines):
    n = _size(lines, 2, 2, 16, "demultiplexer (in output lines)")
    select = _down("S", _log2(n, "demultiplexer"))
    return _circuit(f"1-to-{n} Demultiplexer", ["D", *select], [_out(f"Y{i}", f"D & {_minterm(select, i)}") for i in range(n)])


def _decoder(bits, lines, enable):
    k = _size(bits, 2, 1, 4, "decoder (in input bits)")
    if lines is not None and int(lines) != 2 ** k:
        return None
    names = _down("A", k)
    return _circuit(f"{k}-to-{2 ** k} Decoder", names + (["EN"] if enable else []),
                    [_out(f"Y{i}", _minterm(names, i) + (" & EN" if enable else "")) for i in range(2 ** k)])


def _encoder(lines, bits, priority):
    n = _size(lines, 4, 2, 16, "encoder (in input lines)")
    k = _log2(n, "encoder")
    if bits is not None and int(bits) != k:
        return None
    # Priority: line i wins only when every higher line is 0.
    signals = [_out(f"w{i}", " & ".join([f"D{i}"] + [f"!D{j}" for j in range(i + 1, n)])) for i in range(n)] if priority else []
    prefix = "w" if priority else "D"
    outputs = [_out(f"Y{b}", " | ".join(f"{prefix}{i}" for i in range(n) if i >> b & 1)) for b in reversed(range(k))]
    return _circuit(f"{n}-to-{k} {'Priority ' if priority else ''}Encoder", _down("D", n),
                    outputs + [_out("V", " | ".join(f"D{i}" for i in range(n)))], signals,
                    note="V is 1 when any input is active." + ("" if priority else " Turn on one input at a time; use a priority encoder otherwise."))


def _comparator(count):
    n = _size(count, 1, 1, 8, "comparator (in bits)")
    a, b = (["A"], ["B"]) if n == 1 else (_down("A", n), _down("B", n))
    signals = [_out(f"e{i}", f"{a[i]} XNOR {b[i]}") for i in range(n)]

    def wins(x, y):
        return " | ".join("(" + " & ".join([f"e{j}" for j in range(i)] + [x[i], f"!{y[i]}"]) + ")" for i in range(n))

    equal = " & ".join(f"e{i}" for i in range(n))
    return _circuit(f"{n}-Bit Magnitude Comparator", a + b, [_out("GT", wins(a, b)), _out("EQ", equal), _out("LT", wins(b, a))], signals)


def _parity(kind, count, checker):
    n = _size(count, 3, 2, 8, "parity circuit (in bits)")
    odd = kind == "odd"
    names = _down("D", n) + (["P"] if checker else [])
    chain = " ^ ".join(names)
    return _circuit(f"{n}-Bit {'Odd' if odd else 'Even'} Parity {'Checker' if checker else 'Generator'}", names,
                    [_out("ERROR" if checker else "P", f"!({chain})" if odd else chain)],
                    note="ERROR is 1 when the parity is wrong." if checker else "")


def _majority(count):
    n = _size(count, 3, 3, 5, "majority circuit (in inputs)")
    if n % 2 == 0:
        return None
    names = _letters(n)
    terms = ["(" + " & ".join(x for i, x in enumerate(names) if m >> i & 1) + ")"
             for m in range(2 ** n) if bin(m).count("1") == (n + 1) // 2]
    return _circuit(f"{n}-Input Majority Circuit", names, [_out("Y", " | ".join(terms))])


def _gray(count, to_binary):
    n = _size(count, 4, 2, 8, "code converter (in bits)")
    if to_binary:
        return _circuit(f"{n}-Bit Gray to Binary Converter", _down("G", n),
                        [_out(f"B{i}", " ^ ".join(f"G{j}" for j in range(i, n))) for i in reversed(range(n))])
    return _circuit(f"{n}-Bit Binary to Gray Converter", _down("B", n),
                    [_out(f"G{i}", f"B{i}" + (f" ^ B{i + 1}" if i < n - 1 else "")) for i in reversed(range(n))])


def _seven_segment():
    return _circuit("BCD to 7-Segment Decoder", "ABCD", [
        _out("a", "A | C | (B & D) | (!B & !D)"),
        _out("b", "!B | (!C & !D) | (C & D)"),
        _out("c", "B | !C | D"),
        _out("d", "A | (!B & !D) | (C & !D) | (B & !C & D) | (!B & C)"),
        _out("e", "(!B & !D) | (C & !D)"),
        _out("f", "A | (!C & !D) | (B & !C) | (B & !D)"),
        _out("g", "A | (B & !C) | (!B & C) | (C & !D)"),
    ], note="A is the most significant bit. Inputs above 9 are don't-cares.")


# ── Memory ─────────────────────────────────────────────────────────────────────
_CLICK = "Turn CLK on and off to step the circuit; it changes on the rising edge."


def _sr_latch(kind, gated=False):
    if kind == "nand":
        return _circuit("SR Latch (NAND)", ["Sn", "Rn"], [_out("Q", "Sn NAND Qn"), _out("Qn", "Rn NAND Q")],
                        note="Inputs are active-low: Sn = 0 sets, Rn = 0 resets, both 1 hold.")
    note = "Turn on S or R once to give the latch a known state. S = R = 1 is not allowed."
    if gated:
        return _circuit("Gated SR Latch", ["S", "R", "EN"], [_out("Q", "r NOR Qn"), _out("Qn", "s NOR Q")],
                        [_out("s", "S & EN"), _out("r", "R & EN")], note=note)
    return _circuit("SR Latch (NOR)", "SR", [_out("Q", "R NOR Qn"), _out("Qn", "S NOR Q")], note=note)


def _d_latch():
    return _circuit("D Latch", ["D", "EN"], [_out("Q", "r NOR Qn"), _out("Qn", "s NOR Q")],
                    [_out("s", "D & EN"), _out("r", "!D & EN")], note="Q follows D while EN = 1 and holds while EN = 0.")


def _flip_flop(kind):
    inputs, following = {
        "d": ("D", "D"), "t": ("T", "T ^ Q"), "jk": ("JK", "(J & !Q) | (!K & Q)"), "sr": ("SR", "S | (!R & Q)"),
    }[kind.replace(" ", "")]
    return _circuit(f"{kind.replace(' ', '').upper()} Flip-Flop", inputs, [_out("Q"), _out("Qn", "!Q")],
                    registers=[{"name": "Q", "next": following}], note=_CLICK)


def _counter(count, direction):
    n = _size(count, 2, 2, 4, "counter (in bits)")
    bar = "!" if direction == "down" else ""
    registers = [{"name": "Q0", "next": "!Q0"}] + [
        {"name": f"Q{i}", "next": f"Q{i} ^ (" + " & ".join(f"{bar}Q{j}" for j in range(i)) + ")"} for i in range(1, n)]
    return _circuit(f"{n}-Bit {'Down' if bar else 'Up'} Counter", [], [_out(q) for q in _down("Q", n)], registers=registers, note=_CLICK)


def _up_down_counter(count):
    n = _size(count, 2, 2, 4, "counter (in bits)")
    registers = [{"name": "Q0", "next": "!Q0"}] + [
        {"name": f"Q{i}", "next": f"Q{i} ^ (" + " & ".join(f"(Q{j} XNOR UP)" for j in range(i)) + ")"} for i in range(1, n)]
    return _circuit(f"{n}-Bit Up/Down Counter", ["UP"], [_out(q) for q in _down("Q", n)], registers=registers,
                    note=f"UP = 1 counts up, UP = 0 counts down. {_CLICK}")


def _mod_counter(modulus):
    n = _size(modulus, 10, 2, 16, "modulo counter (number of states)")
    names = [f"S{i}" for i in range(n)]
    bits = (n - 1).bit_length()
    outputs = [f"Q{i}" for i in reversed(range(bits))]
    states = [{"name": name, "next": names[(i + 1) % n], "out": {f"Q{b}": i >> b & 1 for b in range(bits)}}
              for i, name in enumerate(names)]
    logic = spec_from_states([], states, outputs)
    return {"title": f"Mod-{n} Counter", "note": f"Counts 0 to {n - 1}. {_CLICK}", "logic": logic}


def _sequence_detector(pattern):
    n = _size(len(pattern), 3, 2, 8, "sequence to detect (in bits)")
    # State i means "the last i bits match the start of the pattern".
    def after(matched, bit):
        seen = pattern[:matched] + bit
        return f"S{next(k for k in range(min(len(seen), n), -1, -1) if seen.endswith(pattern[:k]))}"
    states = [{"name": f"S{i}", "next": [{"if": "X", "to": after(i, "1")}, {"to": after(i, "0")}], "out": {"Z": int(i == n)}}
              for i in range(n + 1)]
    return {"title": f"Sequence Detector for {pattern}", "logic": spec_from_states(["X"], states, ["Z"]),
            "note": f"Z is 1 after the last {n} values of X were {pattern}; overlapping matches count. {_CLICK}"}


def _register(count, shift):
    n = _size(count, 4, 2, 8, "register (in bits)")
    if shift:
        inputs, following = ["SI"], ["SI"] + [f"Q{i}" for i in range(n - 1)]
    else:
        inputs, following = [*_down("D", n), "LOAD"], [f"(LOAD & D{i}) | (!LOAD & Q{i})" for i in range(n)]
    return _circuit(f"{n}-Bit {'Shift ' if shift else ''}Register", inputs, [_out(q) for q in _down("Q", n)],
                    registers=[{"name": f"Q{i}", "next": x} for i, x in enumerate(following)], note=_CLICK)


# ── Prompt matching ────────────────────────────────────────────────────────────
_NUMBERS = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8", "sixteen": "16"}
_FILLER = re.compile(
    r"\b(?:please|can|could|you|make|create|build|design|generate|draw|give|show|construct|implement|i|want|need|me|us|"
    r"an?|the|simple|basic|digital|logic|logical|circuits?|diagram|schematic|combinational|for|of|with)\b")


def _normalize(prompt):
    text = prompt.lower()
    text = re.sub(r"\b(?:" + "|".join(_NUMBERS) + r")\b", lambda m: _NUMBERS[m[0]], text)
    text = re.sub(r"[-_\s]+", " ", _FILLER.sub(" ", text))
    text = re.sub(r"[.!?,]+(?=\s|$)", " ", text)
    text = re.sub(r"(\d)(bits?|inputs?)\b", r"\1 \2", text)
    text = re.sub(r"\b(bit|input|line|gate|adder|subtractor|multiplexer|demultiplexer|decoder|encoder|comparator|counter|register)s\b", r"\1", text)
    text = re.sub(r"\blatches\b", "latch", text)
    text = re.sub(r"\b(half|full) ?(adder|subtractor)\b", r"\1 \2", text)
    text = re.sub(r"\bflip ?flops?\b|\bff\b", "flipflop", text)
    text = re.sub(r"\b(?:demux(?:es)?|de multiplexer)\b", "demultiplexer", text)
    text = re.sub(r"\bmux(?:es)?\b", "multiplexer", text)
    return re.sub(r"\s+", " ", text).strip()


_N = r"(?:(\d{1,3}) (?:bit|input) )?"    # size before the name
_AFTER = r"(?: (\d{1,3}) (?:bit|input))?"  # size after the name
_TO = r" ?(?:to|:|x|×|by) ?"
_D = r"(\d{1,3})"

_RULES = [(re.compile(pattern), make) for pattern, make in [
    (rf"{_N}(and|or|nand|nor|xor|xnor|not|inverter)(?: gate)?{_AFTER}", lambda m: _gate(m[2], m[1] or m[3])),
    (r"half adder", lambda m: _half_adder()),
    (r"(?:1 bit )?full adder", lambda m: _full_adder()),
    (r"half subtractor", lambda m: _half_subtractor()),
    (r"(?:1 bit )?full subtractor", lambda m: _full_subtractor()),
    (rf"{_N}(?:ripple carry |ripple |binary |parallel |full )*adder{_AFTER}( (?:and )?carry in)?", lambda m: _ripple(m[1] or m[2], "add", bool(m[3]))),
    (rf"{_N}(?:ripple borrow |ripple |binary |parallel |full )*subtractor{_AFTER}", lambda m: _ripple(m[1] or m[2], "sub")),
    (rf"{_N}(?:binary )?adder ?(?:/|and|cum)? ?subtractor{_AFTER}", lambda m: _ripple(m[1] or m[2], "addsub")),
    (rf"(?:{_D} bit |{_D}{_TO}{_D}(?: bit)? )?(?:binary |array )*multiplier{_AFTER}", lambda m: _multiplier(m[1] or m[2] or m[4]) if m[2] == m[3] else None),
    (rf"(?:{_D}(?:{_TO}1| input)? )?multiplexer(?: {_D}{_TO}1)?", lambda m: _mux(m[1] or m[2])),
    (rf"(?:1{_TO}{_D} )?demultiplexer(?: 1{_TO}{_D})?", lambda m: _demux(m[1] or m[2])),
    (rf"(?:{_D}{_TO}{_D} )?(?:line |binary )*decoder(?: {_D}{_TO}{_D})?( enable)?", lambda m: _decoder(m[1] or m[3], m[2] or m[4], bool(m[5]))),
    (rf"(?:{_D}{_TO}{_D} )?(priority )?(?:line |binary )*encoder(?: {_D}{_TO}{_D})?", lambda m: _encoder(m[1] or m[4], m[2] or m[5], bool(m[3]))),
    (rf"{_N}(?:magnitude |binary )*comparator{_AFTER}", lambda m: _comparator(m[1] or m[2])),
    (rf"{_N}(?:(even|odd) )?parity(?: bit)?(?: (generator|checker))?{_AFTER}", lambda m: _parity(m[2], m[1] or m[4], m[3] == "checker")),
    (rf"{_N}majority(?: (?:gate|function|voter|detector))?(?: {_D}(?: (?:bit|input))?)?", lambda m: _majority(m[1] or m[2])),
    (rf"{_N}binary to gray(?: code)?(?: converter)?{_AFTER}", lambda m: _gray(m[1] or m[2], False)),
    (rf"{_N}gray(?: code)? to binary(?: code)?(?: converter)?{_AFTER}", lambda m: _gray(m[1] or m[2], True)),
    (r"bcd to 7 segment(?: display)?(?: decoder| driver)?", lambda m: _seven_segment()),
    (r"(?:(nand|nor) )?(?:sr|rs|set reset) latch(?: (?:using )?(nand|nor)(?: gate)?)?", lambda m: _sr_latch(m[1] or m[2])),
    (r"(?:gated|clocked) (?:sr|rs) latch", lambda m: _sr_latch("nor", gated=True)),
    (r"(?:gated )?d latch", lambda m: _d_latch()),
    (r"(d|t|jk|j k|sr) flipflop", lambda m: _flip_flop(m[1])),
    (rf"{_N}(?:synchronous |binary )*(?:(up|down) )?(?:synchronous |binary )*counter{_AFTER}", lambda m: _counter(m[1] or m[3], m[2])),
    (rf"{_N}(?:synchronous |binary )*up ?/? ?down (?:synchronous |binary )*counter(?: direction(?: input| control)?)?", lambda m: _up_down_counter(m[1])),
    (r"(?:overlapping )?(?:([01]{2,20}) )?sequence detector(?: (?:detects? )?([01]{2,20}))?", lambda m: _sequence_detector(m[1] or m[2]) if m[1] or m[2] else None),
    (r"(?:mod|modulo|divide by) (\d{1,3})(?: (?:up|binary|synchronous))*(?: counter)?", lambda m: _mod_counter(m[1])),
    (r"(?:decade|bcd|mod 10)(?: up)? counter", lambda m: _mod_counter(10)),
    (rf"{_N}(shift )?register{_AFTER}", lambda m: _register(m[1] or m[3], bool(m[2]))),
]]


def from_library(prompt):
    """Returns {title, note, logic}, or None when this isn't a standard circuit."""
    text = _normalize(prompt)
    for pattern, make in _RULES:
        match = pattern.fullmatch(text)
        if match:
            return make(match)
    return None


# ── Equations typed by the user ────────────────────────────────────────────────
_LEAD = re.compile(
    r"^(?:(?:please|can you|could you)\s+)*(?:make|create|build|design|generate|draw|implement|give|show)\s+(?:me\s+)?"
    r"(?:an?\s+|the\s+)?(?:logic\s+|digital\s+)*(?:circuit\s+)?(?:for\s+|of\s+|that implements\s+)?(?:the\s+)?(?:boolean\s+)?"
    r"(?:expression\s+|equation\s+|function\s+)?", re.I)
_OPERATORS = {"AND", "OR", "XOR", "XNOR", "NAND", "NOR", "NOT"}
_SUM = re.compile(
    r"([A-Za-z]\w*)\s*\(\s*([A-Za-z]\w*(?:\s*,\s*[A-Za-z]\w*)*)\s*\)\s*=\s*(?:Σ|∑|sum|sigma)\s*m?\s*\(\s*([0-9]{1,3}(?:\s*,\s*[0-9]{1,3})*)\s*\)", re.I)


def _uses_word_names(text):
    """True for "FAN = POWER AND HOT", False for products such as "ABC OR DEF"."""
    if not re.search(r"[&|!]|\b(?:and|or|xor|xnor|nand|nor|not)\b", text, re.I):
        return False
    for part in re.split(r"[,;\n]+", text):
        for word in re.findall(r"[A-Za-z_]\w*", part.split("=")[-1]):
            if len(word) < 3 or word != word.upper() or word in _OPERATORS:
                continue
            in_order = all(a < b for a, b in zip(word, word[1:]))
            product = word.isalpha() and in_order and (word[-1] <= "H" or ord(word[-1]) - ord(word[0]) == len(word) - 1)
            if not product:
                return True
    return False


def from_expression(prompt):
    """Reads "A AND B OR C", "Y = A'B + C", "S = A ^ B, K = AB" or "F(A,B,C) = Σm(1,3,5)"."""
    text = re.sub(r"\s+(?:logic\s+)?circuit[.!]?$", "", _LEAD.sub("", prompt.strip()), flags=re.I).strip()
    total = _SUM.fullmatch(text)
    if total:
        inputs = [s.strip() for s in total[2].split(",")]
        terms = sorted({int(t) for t in total[3].split(",")})
        if len(inputs) > 6:
            raise CircuitError("Sum-of-minterms prompts can have at most 6 variables.")
        if terms[-1] >= 2 ** len(inputs):
            raise CircuitError(f"Minterms for {len(inputs)} variables go from 0 to {2 ** len(inputs) - 1}.")
        return _circuit(text, inputs, [_out(total[1], " | ".join(f"({_minterm(inputs, t)})" for t in terms))])

    # AB means A AND B only inside an equation; "LED" on its own is a word.
    if not re.search(r"[&*·•∧|+∨^⊕⊙!~¬'’=]|\b(?:and|or|xor|xnor|nand|nor|not)\b", text, re.I):
        return None
    if re.search(r"\b(?:LED|LCD|LDR|USB|PCB|RGB|CPU|ALU|RAM|ROM|BCD)\b", text):
        return None
    words = _uses_word_names(text)
    # Word names must be in capitals, so that English is not read as an equation.
    variable = r"[A-Z][A-Z0-9_]{0,39}" if words else r"[A-Za-z][0-9]{0,2}"
    inputs, found = set(), []
    for part in filter(str.strip, re.split(r"[,;\n]+", text)):
        match = re.fullmatch(r"\s*(?:([A-Za-z]\w*)(?:\s*\([^)=]*\))?\s*=)?([^=]+)", part)
        if not match:
            return None
        try:
            ast = parse_expression(match[2], textbook=not words)
        except CircuitError:
            return None
        names = names_in(ast)
        # Only short variable names: "half adder" is English, not A AND B.
        if ast[0] in ("name", "const") or not names or "CLK" in names or not all(re.fullmatch(variable, n) for n in names):
            return None
        inputs |= names
        found.append((match[1], ast))
    if not found or len(inputs) > MAX_INPUTS:
        return None
    if len(found) == 1 and not found[0][0]:
        found = [(next(n for n in ("Y", "F", "Z", "OUT") if n not in inputs), found[0][1])]
    if any(not name or name in inputs for name, _ in found):
        return None
    return _circuit(text, sorted(inputs), [_out(name, format_expression(ast)) for name, ast in found])
