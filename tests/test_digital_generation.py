"""Every generated digital circuit is simulated and compared with arithmetic."""
import json
from itertools import product

import pytest

from export.export_module import export_module
from generate import designer
from generate import generate as gen
from generate.designer import AIUnavailableError, NotDigitalError, design_circuit
from generate.library import from_expression, from_library
from generate.synth import MAX_INPUTS, CircuitError, build_circuit, simulate, spec_from_states
from utils.logic_simulator import truth_table


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("CIRCUITMIND_OFFLINE", "1")


def graph(prompt):
    circuit = gen.generate_circuit(prompt)
    assert "logic" in circuit, circuit
    result = export_module(json.dumps(circuit), "gate_json")
    assert result["status"] == "success", result
    return result["gate_json"]


def assert_wired(g):
    by_id = {x["id"]: x for x in g["gates"]}
    pins = [(w["toId"], w["toIndex"]) for w in g["wires"]]
    assert len(by_id) == len(g["gates"]) and len(set(pins)) == len(pins)
    assert all(by_id[w["fromId"]]["hasOutput"] for w in g["wires"])
    assert set(pins) == {(x["id"], i) for x in g["gates"] for i in range(x["inputs"])}


def labels(g, kind):
    return [x["label"] for x in g["gates"] if x["type"] == kind]


def bus(values, prefix):
    """Reads A2 A1 A0 as a number."""
    return sum(v << (int(n[len(prefix):] or 0)) for n, v in values.items()
               if n.startswith(prefix) and (n == prefix or n[len(prefix):].isdigit()))


def signs(a, b):
    return {"GT": a > b, "EQ": a == b, "LT": a < b}


def unary_gray(g):
    b = 0
    while g:
        b, g = b ^ g, g >> 1
    return b


total = lambda r: sum(r.values())
CASES = {
    "make a half adder circuit": lambda v, r: {"SUM": total(r) % 2, "CARRY": total(r) > 1},
    "full adder": lambda v, r: {"SUM": total(r) % 2, "COUT": total(r) > 1},
    "half subtractor": lambda v, r: {"DIFF": v("A") != v("B"), "BORROW": v("A") < v("B")},
    "full subtractor": lambda v, r: {"DIFF": (v("A") - v("B") - v("BIN")) & 1, "BOUT": v("A") - v("B") - v("BIN") < 0},
    "XOR gate": lambda v, r: {"Y": v("A") != v("B")},
    "3-input AND gate": lambda v, r: {"Y": total(r) == 3},
    "NAND gate with 3 inputs": lambda v, r: {"Y": total(r) != 3},
    "3 input xnor gate": lambda v, r: {"Y": total(r) % 2 == 0},
    "NOT gate": lambda v, r: {"Y": not v("A")},
    "A AND B OR C": lambda v, r: {"Y": v("A") and v("B") or v("C")},
    "make a Y = A'B + C circuit": lambda v, r: {"Y": (not v("A") and v("B")) or v("C")},
    "AB OR CD": lambda v, r: {"Y": (v("A") and v("B")) or (v("C") and v("D"))},
    "create a circuit for S = A ^ B, K = AB": lambda v, r: {"S": v("A") != v("B"), "K": v("A") and v("B")},
    "F(A,B,C) = Σm(1,3,5)": lambda v, r: {"F": v("A") * 4 + v("B") * 2 + v("C") in (1, 3, 5)},
    "2-to-1 mux": lambda v, r: {"Y": r[f"D{v('S')}"]},
    "4-to-1 multiplexer": lambda v, r: {"Y": r[f"D{v('S')}"]},
    "8x1 MUX": lambda v, r: {"Y": r[f"D{v('S')}"]},
    "1-to-4 demultiplexer": lambda v, r: {"Y": v("D") << v("S")},
    "2-to-4 decoder": lambda v, r: {"Y": 1 << v("A")},
    "3-to-8 decoder": lambda v, r: {"Y": 1 << v("A")},
    "3 to 8 decoder with enable": lambda v, r: {"Y": v("EN") << v("A")},
    "8-to-3 priority encoder": lambda v, r: {"V": v("D") > 0, "Y": max(v("D").bit_length() - 1, 0)},
    "4-to-2 encoder": lambda v, r: {"V": 1, "Y": v("D").bit_length() - 1} if total(r) == 1 else {},
    "4-bit ripple carry adder": lambda v, r: {"S": (v("A") + v("B")) % 16, "COUT": v("A") + v("B") > 15},
    "four bit adder with carry in": lambda v, r: {"S": (v("A") + v("B") + v("CIN")) % 16, "COUT": v("A") + v("B") + v("CIN") > 15},
    "4-bit subtractor": lambda v, r: {"D": (v("A") - v("B")) % 16, "BORROW": v("A") < v("B")},
    "3-bit adder subtractor": lambda v, r: {"S": (v("A") - v("B") if v("M") else v("A") + v("B")) % 8},
    "3-bit multiplier": lambda v, r: {"P": v("A") * v("B")},
    "4x4 multiplier": lambda v, r: {"P": v("A") * v("B")},
    "1-bit comparator": lambda v, r: signs(v("A"), v("B")),
    "2-bit comparator": lambda v, r: signs(v("A"), v("B")),
    "4-bit magnitude comparator": lambda v, r: signs(v("A"), v("B")),
    "majority of 3 inputs": lambda v, r: {"Y": total(r) > 1},
    "even parity generator 3 bit": lambda v, r: {"P": total(r) % 2},
    "4-bit odd parity checker": lambda v, r: {"ERROR": total(r) % 2 == 0},
    "binary to gray code converter 3 bit": lambda v, r: {"G": v("B") ^ (v("B") >> 1)},
    "4-bit gray to binary converter": lambda v, r: {"B": unary_gray(v("G"))},
}


def check(prompt, expected):
    g = graph(prompt)
    assert_wired(g)
    names = labels(g, "INPUT")
    for bits in product((0, 1), repeat=len(names)):
        row = dict(zip(names, bits))
        outputs, _, stable = simulate(g, row)
        assert stable
        for name, want in expected(lambda p: bus(row, p), row).items():
            assert bus(outputs, name) == int(want), (prompt, row, name)


@pytest.mark.parametrize("prompt", CASES)
def test_combinational(prompt):
    check(prompt, CASES[prompt])


@pytest.mark.parametrize("only", ["NAND", "NOR"])
@pytest.mark.parametrize("prompt", ["full adder", "XOR gate", "3-input xnor gate", "3-input nand gate", "3-input nor gate",
                                    "4-to-1 multiplexer", "3-bit multiplier", "A AND B OR C", "even parity generator 3 bit", "NOT gate"])
def test_one_kind_of_gate(prompt, only):
    full = f"{prompt} using only {only} gates"
    assert {x["type"] for x in graph(full)["gates"]} == {"INPUT", "OUTPUT", only}
    check(full, {"3-input nand gate": CASES["NAND gate with 3 inputs"], "3-input xnor gate": CASES["3 input xnor gate"],
                 "3-input nor gate": lambda v, r: {"Y": not total(r)}}.get(prompt) or CASES[prompt])


def test_one_kind_of_gate_with_memory_is_refused():
    assert "without memory" in gen.generate_circuit("mod 5 counter with NAND gates only")["error"]


def test_seven_segment():
    digits = ["abcdef", "bc", "abdeg", "abcdg", "bcfg", "acdfg", "acdefg", "abc", "abcdefg", "abcdfg"]

    def expected(v, r):
        n = v("A") * 8 + v("B") * 4 + v("C") * 2 + v("D")
        return {s: s in digits[n] for s in "abcdefg"} if n < 10 else {}
    check("BCD to 7 segment decoder", expected)


class Board:
    """Changes one input at a time and keeps state, as the canvas does."""
    def __init__(self, g):
        assert_wired(g)
        self.g, self.inputs = g, {}
        _, self.state, _ = simulate(g, {})

    def set(self, **changes):
        for name, value in changes.items():
            self.inputs[name] = value
            outputs, self.state, stable = simulate(self.g, self.inputs, self.state)
        assert stable, self.inputs
        return outputs

    def clock(self):
        high = self.set(CLK=1)
        assert self.set(CLK=0) == high
        return high


@pytest.mark.parametrize("prompt, on, off, hold", [
    ("SR latch", {"S": 1, "R": 0}, {"S": 0, "R": 1}, {"S": 0, "R": 0}),
    ("SR latch using NAND", {"Sn": 0, "Rn": 1}, {"Sn": 1, "Rn": 0}, {"Sn": 1, "Rn": 1}),
    ("gated SR latch", {"S": 1, "R": 0, "EN": 1}, {"S": 0, "R": 1, "EN": 1}, {"EN": 0, "S": 0, "R": 0}),
    ("D latch", {"D": 1, "EN": 1}, {"D": 0, "EN": 1}, {"EN": 0, "D": 1}),
])
def test_latches(prompt, on, off, hold):
    board = Board(graph(prompt))
    for _ in range(2):
        for change, q in ((on, 1), (hold, 1), (off, 0), (hold, 0)):
            assert board.set(**change) == {"Q": q, "Qn": 1 - q}


def test_flip_flops():
    d = Board(graph("D flip-flop"))
    assert d.set(D=1)["Q"] == 0
    assert [d.set(CLK=1)["Q"], d.set(D=0)["Q"], d.set(CLK=0)["Q"], d.set(CLK=1)["Q"]] == [1, 1, 1, 0]
    t = Board(graph("T flip flop"))
    t.set(T=1)
    assert [t.clock()["Q"] for _ in range(4)] == [1, 0, 1, 0]
    jk = Board(graph("JK flip-flop"))
    seen = []
    for j, k in ((1, 1), (1, 1), (1, 0), (0, 0), (0, 1)):
        jk.set(J=j, K=k)
        seen.append(jk.clock()["Q"])
    assert seen == [1, 0, 1, 1, 0]


@pytest.mark.parametrize("bits", [2, 3, 4])
def test_counters(bits):
    up, down = Board(graph(f"{bits}-bit up counter")), Board(graph(f"{bits}-bit down counter"))
    for i in range(1, 2 ** bits + 3):
        assert bus(up.clock(), "Q") == i % 2 ** bits
        assert bus(down.clock(), "Q") == -i % 2 ** bits


@pytest.mark.parametrize("prompt, pattern", [("sequence detector for 101", "101"), ("1011 sequence detector", "1011"),
                                             ("make a sequence detector circuit for 0110", "0110"), ("111 sequence detector", "111")])
def test_sequence_detector(prompt, pattern):
    board, bits = Board(graph(prompt)), "110101101110110011110101011011101101"
    for i, bit in enumerate(bits, 1):
        board.set(X=int(bit))
        assert board.clock()["Z"] == int(bits[:i].endswith(pattern))


def test_up_down_counter():
    board, value = Board(graph("3-bit up/down counter with a direction input")), 0
    for up in (1, 1, 1, 0, 0, 0, 0, 1, 1, 0, 0):
        board.set(UP=up)
        value = (value + (1 if up else -1)) % 8
        assert bus(board.clock(), "Q") == value


@pytest.mark.parametrize("prompt, modulus", [("mod 5 counter", 5), ("mod-6 counter", 6), ("decade counter", 10), ("BCD counter", 10), ("divide by 3", 3)])
def test_modulo_counters(prompt, modulus):
    board = Board(graph(prompt))
    assert [bus(board.clock(), "Q") for _ in range(2 * modulus)] == [i % modulus for i in range(1, 2 * modulus + 1)]


def test_shift_register():
    board, seen = Board(graph("4-bit shift register")), []
    for bit in (1, 0, 1, 1):
        board.set(SI=bit)
        seen.append(bus(board.clock(), "Q"))
    assert seen == [1, 2, 5, 11]


@pytest.mark.parametrize("prompt", [
    "traffic light controller", "vending machine", "LED", "make me a LED circuit",
    "LED AND LCD", "LED with resistor", "mod 5 counter with reset", "make a circuit", "decoder for prime numbers"])
def test_other_prompts_are_not_guessed(prompt):
    assert (from_expression(prompt) or from_library(prompt)) is None


def test_bad_logic_is_rejected():
    def spec(expr, **extra):
        return {"inputs": ["A", "B"], "outputs": [{"name": "Y", "expr": expr}], **extra}
    bad = [spec(e) for e in ("A & ", "A & Z", "A == B", "(A", "A B", "2", "", None, "(" * 3000 + "A")]
    bad += [
        spec("x", signals=[{"name": "x", "expr": "z"}, {"name": "z", "expr": "x"}]),
        spec("A", inputs=["A", "A"]), spec("A0", inputs=[f"A{i}" for i in range(MAX_INPUTS + 1)]),
        spec("A", labels={"A": 3}), spec("A", signals=[3]), spec("A", inputs=[["A"]]), [], None, {"outputs": [{"name": []}], "inputs": ["A"]},
        spec("s199", signals=[{"name": f"s{i}", "expr": f"!(s{i - 1} & B)" if i else "A"} for i in range(200)]),
    ]
    for item in bad:
        with pytest.raises(CircuitError):
            build_circuit(item)
    assert gen.generate_circuit("64-bit adder")["error_code"] == "UNSUPPORTED"
    for expr, want in (("A & !A", 0), ("1", 1), ("A ^ A ^ 1", 1)):
        circuit = build_circuit(spec(expr))
        assert_wired(circuit)
        assert all(simulate(circuit, {"A": a})[0]["Y"] == want for a in (0, 1))


def test_simulator_accepts_wide_gates():
    rows = truth_table(graph("4-input nand gate"))
    assert [r["Y"] for r in rows] == [1] * 15 + [0]


# ── AI path, with a scripted provider ──────────────────────────────────────────
class FakeAI:
    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []
        self.chat = self.completions = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        text = reply if isinstance(reply, str) else json.dumps(reply)
        message = type("M", (), {"content": text})
        return type("R", (), {"choices": [type("C", (), {"message": message})]})


class ProviderError(Exception):
    def __init__(self, status):
        self.status_code = status


AND = {"title": "And", "inputs": ["A", "B"], "outputs": [{"name": "Y", "expr": "A & B"}],
       "tests": [{"in": {"A": 1, "B": 1}, "out": {"Y": 1}}, {"in": {"A": 1, "B": 0}, "out": {"Y": 0}}]}


def test_ai_is_told_what_was_wrong():
    ai = FakeAI('{"inputs":[', {**AND, "outputs": [{"name": "Y", "expr": "A | B"}]}, AND)
    design = design_circuit("x", ai)
    assert design["logic"]["outputs"] == AND["outputs"]
    assert "valid JSON" in ai.calls[1]["messages"][-1]["content"]
    assert 'your test says {"Y": 0} but your logic gives {"Y": 1}' in ai.calls[2]["messages"][-1]["content"]


def test_ai_retired_model_falls_through():
    ai = FakeAI(ProviderError(404), AND)
    design_circuit("x", ai)
    assert ai.calls[0]["model"] != ai.calls[1]["model"]
    with pytest.raises(AIUnavailableError):
        design_circuit("x", FakeAI(ProviderError(401)))


def test_ai_waits_for_a_short_rate_limit(monkeypatch):
    def limited(seconds):
        error = ProviderError(429)
        error.response = type("R", (), {"headers": {"retry-after": str(seconds)}})
        return error
    slept = []
    monkeypatch.setattr(designer.time, "sleep", slept.append)
    monkeypatch.setattr(designer, "models", lambda: ["a", "b"])
    ai = FakeAI(limited(9), limited(3), AND)
    design_circuit("x", ai)
    assert ai.calls[-1]["model"] == "b" and 2 < slept[0] < 4
    with pytest.raises(AIUnavailableError):
        design_circuit("x", FakeAI(limited(600), limited(600)))


def test_repeated_prompt_is_not_asked_again(monkeypatch):
    ai = FakeAI(AND)
    use_ai(monkeypatch, ai)
    first = design_circuit("Some  Circuit")
    first["logic"]["inputs"].clear()
    assert design_circuit("some circuit")["logic"]["inputs"] == ["A", "B"] and len(ai.calls) == 1


def test_ai_bad_designs_are_never_returned():
    with pytest.raises(CircuitError):
        design_circuit("x", FakeAI(*["{}"] * 4))
    with pytest.raises(NotDigitalError):
        design_circuit("x", FakeAI({"error": "not_digital"}))


def light(name, following):
    return {"name": name, "next": following, "out": {name: 1}}


def ticks(*names):
    return [{"in": {}, "out": {c: int(c == n) for c in ("RED", "GREEN", "YELLOW")}} for n in names]


TRAFFIC = {"inputs": [], "outputs": ["RED", "GREEN", "YELLOW"],
           "states": [light("RED", "GREEN"), light("GREEN", "YELLOW"), light("YELLOW", "RED")],
           "tests": ticks("GREEN", "YELLOW", "RED", "GREEN")}


def test_state_machine_with_conditions():
    """101 detector, overlapping, against a plain Python model."""
    def move(one, zero):
        return [{"if": "D", "to": one}, {"to": zero}]
    states = [{"name": "none", "next": move("1", "none")}, {"name": "1", "next": move("1", "10")},
              {"name": "10", "next": move("101", "none")}, {"name": "101", "next": move("1", "10"), "out": {"Y": 1}}]
    board, bits = Board(build_circuit(spec_from_states(["D"], states, ["Y"]))), "1101011001010100101101"
    for i, bit in enumerate(bits, 1):
        board.set(D=int(bit))
        assert board.clock()["Y"] == int(bits[:i].endswith("101"))
    for bad in ([], states[:1], [*states, states[0]], [{"name": "a", "next": "z"}, {"name": "b", "next": "a"}],
                [{"name": "a", "next": 3}, {"name": "b", "next": "a"}], [{"name": "a", "next": "b", "out": {"Z": 1}}, {"name": "b", "next": "a"}]):
        with pytest.raises(CircuitError):
            spec_from_states(["D"], bad, ["Y"])


def test_ai_wrong_sequence_is_sent_back():
    wrong = {**TRAFFIC, "states": [light("RED", "YELLOW"), light("YELLOW", "GREEN"), light("GREEN", "RED")]}
    ai = FakeAI(wrong, {**TRAFFIC, "tests": []}, TRAFFIC)
    assert design_circuit("x", ai)["sequential"]
    from_start = {**TRAFFIC, "tests": ticks("RED", "GREEN", "YELLOW", "RED")}
    assert design_circuit("x", FakeAI(from_start))["sequential"]
    assert "In clock cycle" in ai.calls[1]["messages"][-1]["content"]
    assert "consecutive clock cycles" in ai.calls[2]["messages"][-1]["content"]


def use_ai(monkeypatch, ai):
    monkeypatch.setattr(designer, "_recent", designer.OrderedDict())
    monkeypatch.setenv("CIRCUITMIND_OFFLINE", "0")
    monkeypatch.setattr(designer, "make_client", lambda: ai)
    monkeypatch.setattr(gen, "make_client", lambda: ai)


def test_ai_state_machine(monkeypatch):
    use_ai(monkeypatch, FakeAI(TRAFFIC))
    circuit = gen.generate_circuit("traffic light controller")
    assert circuit["source"] == "llm" and circuit["warning"]
    board = Board(export_module(json.dumps(circuit), "gate_json")["gate_json"])
    seen = [next(k for k, on in board.clock().items() if on) for _ in range(4)]
    assert seen == ["GREEN", "YELLOW", "RED", "GREEN"]


def test_non_digital_prompts_still_use_components(monkeypatch):
    analog = {"circuit_name": "Lamp", "components": ["battery", "led"], "connections": ["battery -> led"]}
    use_ai(monkeypatch, FakeAI({"error": "not_digital"}, analog))
    assert gen.generate_circuit("battery lamp")["components"] == ["battery", "led"]
    use_ai(monkeypatch, FakeAI({"error": "not_digital"}))
    assert gen.generate_circuit("battery lamp", digital_only=True)["error_code"] == "NOT_DIGITAL"


# ── API, as the website calls it ───────────────────────────────────────────────
def test_api(monkeypatch):
    pytest.importorskip("slowapi")
    from fastapi.testclient import TestClient
    import api.app as api
    monkeypatch.setattr(api, "API_KEY", None)
    client = TestClient(api.app)
    post = lambda **body: client.post("/generate", json=body)
    ok = post(prompt="4-bit adder", digital_only=True)
    assert ok.status_code == 200
    assert_wired(ok.json()["gate_json"])
    assert "gate_json" not in post(prompt="4-bit adder").json()
    assert post(prompt="led").json()["components"] == ["battery", "resistor", "led"]
    assert post(prompt="vending machine", digital_only=True).status_code == 503
    assert post(prompt="64-bit adder", digital_only=True).status_code == 422

    rows = [{"A": a, "B": b, "Q'": int(a == b), "Z": 0} for a in (0, 1) for b in (0, 1)]
    table = dict(prompt="my table", digital_only=True, inputs=["A", "B"], outputs=["Q'", "Z"])
    g = post(**table, truth_table=rows).json()["gate_json"]
    assert_wired(g)
    for row in rows:
        assert simulate(g, row)[0] == {"Q'": row["Q'"], "Z": 0}
    assert post(**table, truth_table=[{"A": 0}]).status_code == 422
    assert post(**table, truth_table=[rows[0], {**rows[0], "Z": 1}]).status_code == 422
    assert client.post("/export", json={"circuit_json": {"components": [], "connections": [], "logic": {"inputs": 3}}, "export_format": "gate_json"}).status_code == 422
