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
