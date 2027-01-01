import json
from diagnose.diagnose_module import diagnose_circuit
from cv_module.topology_extraction import adapt_netlist_to_schema
from export.export_module import export_module


def test_structured_diagnosis():
    result = diagnose_circuit({'components': ['battery', 'led'], 'connections': ['battery -> led']})
    assert not result['passed']
    assert any(i['code'] == 'MISSING_CURRENT_LIMIT' for i in result['issues'])
    assert result['summary']['errors'] >= 1


def test_no_fabricated_cv_detection():
    result = adapt_netlist_to_schema({'components': [], 'connections': []})
    assert result['components'] == result['connections'] == []


def test_cv_ids_preserved():
    raw = {'components': [{'id': 'resistor_1', 'type': 'resistor'}, {'id': 'resistor_2', 'type': 'resistor'}], 'connections': []}
    result = adapt_netlist_to_schema(raw)
    assert result['components'] == ['resistor_1', 'resistor_2']
    assert not result['connections']


def test_bad_export_input():
    for data in (None, [], {'components': 'led', 'connections': []}):
        assert export_module(json.dumps(data))['status'] == 'error'


# ── BoolForge assistant: hints, word names, optional image module ─────────────

def _seatbelt(**changes):
    gates = [
        {"id": 0, "type": "INPUT", "label": "IGN", "inputs": 0},
        {"id": 1, "type": "INPUT", "label": "BELT", "inputs": 0},
        {"id": 2, "type": "NOT", "label": "NOT", "inputs": 1},
        {"id": 3, "type": "AND", "label": "AND", "inputs": 2},
        {"id": 4, "type": "OUTPUT", "label": "ALARM", "inputs": 1},
    ]
    wires = [
        {"fromId": 1, "toId": 2, "toIndex": 0}, {"fromId": 0, "toId": 3, "toIndex": 0},
        {"fromId": 2, "toId": 3, "toIndex": 1}, {"fromId": 3, "toId": 4, "toIndex": 0},
    ]
    table = [
        {"inputs": {"IGN": i, "BELT": b}, "outputs": {"ALARM": int(i and not b)}}
        for i in (0, 1) for b in (0, 1)
    ]
    return {"problem_title": "", "inputs": ["IGN", "BELT"], "outputs": ["ALARM"], "truth_table": [],
            "gates": gates, "wires": wires, "current_table": table, **changes}


def test_offline_hint_uses_the_simulated_circuit():
    from hint.hint_module import _hint_with_rules
    assert "ALARM turns on when IGN=1, BELT=0" in _hint_with_rules(_seatbelt())

    wires = [w for w in _seatbelt()["wires"] if w["fromId"] != 0] + [{"fromId": 0, "toId": 2, "toIndex": 0}]
    assert "Input 1 of 'AND' has no wire" in _hint_with_rules(_seatbelt(wires=wires))

    stuck = [{**row, "outputs": {"ALARM": 0}} for row in _seatbelt()["current_table"]]
    assert "ALARM is always 0" in _hint_with_rules(_seatbelt(current_table=stuck))


def test_hint_prompt_says_when_there_is_no_required_table():
    from hint.hint_module import _build_user_prompt
    text = _build_user_prompt(_seatbelt())
    assert "Required truth table: none given" in text
    assert "IGN=1 BELT=0 -> ALARM=1" in text
    assert "NOT -> AND (input 2)" in text


def test_hint_tries_the_next_model(monkeypatch):
    from types import SimpleNamespace as NS
    from hint import hint_module
    tried = []

    def create(model, **_):
        tried.append(model)
        if len(tried) == 1:
            raise RuntimeError("busy")
        return NS(choices=[NS(message=NS(content="**Check** the NOT gate."))])

    monkeypatch.setenv("GROQ_API_KEY", "test")
    monkeypatch.setattr(hint_module, "GROQ_AVAILABLE", True)
    monkeypatch.setattr(hint_module, "Groq", lambda **_: NS(chat=NS(completions=NS(create=create))), raising=False)
    assert hint_module._hint_with_llm(_seatbelt()) == "Check the NOT gate."
    assert len(tried) == 2


def test_word_names_are_not_split_into_letters():
    from generate.library import from_expression
    logic = from_expression("MOTOR = START AND NOT STOP")["logic"]
    assert logic["inputs"] == ["START", "STOP"]
    assert from_expression("FAN = POWER & HOT")["logic"]["inputs"] == ["HOT", "POWER"]
    assert from_expression("ABC OR DEF")["logic"]["inputs"] == list("ABCDEF")
    assert from_expression("Y = ABC' + CAB")["logic"]["inputs"] == list("ABC")


def test_api_starts_without_the_image_module():
    import subprocess
    import sys
    code = "import sys; sys.modules['cv_module'] = None; import api.app as a; assert a.app"
    run = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
