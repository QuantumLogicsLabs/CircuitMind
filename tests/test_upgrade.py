import json
import pytest
from generate.generate import generate_with_rules, generate_circuit
from export.export_module import export_module
from utils.logic_simulator import truth_table
from ui.workspace import parse_circuit, EXAMPLE
from ui.services import analyze, validate_hint_ui
from cv_module import cv_api

@pytest.mark.parametrize('bad',[[], None, {'components':[], 'connections':[3]}, {'components':['x']*201,'connections':[]}, {'components':[], 'connections':[], 'circuit_name':'bad\nname'}])
def test_invalid_circuit(bad):
    with pytest.raises(ValueError): parse_circuit(json.dumps(bad))

def test_workspace_roundtrip():
    assert parse_circuit(json.dumps({'circuit_json': EXAMPLE}))==EXAMPLE
    assert analyze(EXAMPLE)['diagnosis']['passed']

def test_template_isolation():
    a=generate_with_rules('led'); a['components'].clear()
    assert generate_with_rules('led')['components']

def test_offline(monkeypatch):
    monkeypatch.setenv('CIRCUITMIND_OFFLINE','1')
    assert generate_circuit('led')['source']=='rule-based'
    assert 'xnor' in generate_circuit('xnor')['components']

@pytest.mark.parametrize('prompt, expected', [('half adder', [(0,0),(1,0),(1,0),(0,1)]), ('xnor',[(1,),(0,),(0,),(1,)])])
def test_boolean_truth_table(prompt,expected):
    graph=export_module(json.dumps(generate_with_rules(prompt)), 'gate_json')['gate_json']
    rows=truth_table(graph)
    assert [tuple(list(row.values())[2:]) for row in rows]==expected

def test_full_adder():
    graph=export_module(json.dumps(generate_with_rules('full adder')), 'gate_json')['gate_json']
    for row in truth_table(graph):
        a,b,c,s,carry=row.values(); assert s==(a+b+c)%2 and carry==(a+b+c)//2

def test_bad_graph():
    graph=export_module(json.dumps(generate_with_rules('half adder')), 'gate_json')['gate_json']; graph['wires'].pop()
    with pytest.raises(ValueError): truth_table(graph)

def test_bad_hint():
    with pytest.raises(ValueError): validate_hint_ui({'gates':[{'id':[]} ]})

def test_cv_upload():
    from fastapi.testclient import TestClient
    client=TestClient(cv_api.app)
    assert client.get('/cv/status').status_code==200
    assert client.post('/cv/image-to-circuit',files={'image':('bad.png',b'bad','image/png')}).status_code==422
    assert client.post('/cv/image-to-circuit',files={'image':('bad.txt',b'bad','text/plain')}).status_code==415
