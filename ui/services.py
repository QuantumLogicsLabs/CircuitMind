"""Local application service layer; no second server is required."""
import json
from generate.generate import generate_circuit
from explain.explain_module import explain_circuit
from diagnose.diagnose_module import diagnose_circuit
from export.export_module import export_module
from hint.hint_module import generate_hint
from utils.circuit_schema import validate_circuit

def analyze(circuit):
    circuit = validate_circuit(circuit)
    return {'explanation': explain_circuit(circuit), 'diagnosis': diagnose_circuit(circuit)}

def export(circuit, fmt):
    return export_module(json.dumps(validate_circuit(circuit)), fmt)

from generate.generate import generate_with_rules, validate_input
from hint.hint_module import _hint_with_rules

def generate_with_rules_ui(prompt):
    try:
        return generate_with_rules(validate_input(prompt))
    except ValueError as exc:
        return {'error': str(exc)}

def validate_hint_ui(payload):
    if not isinstance(payload, dict):
        raise ValueError('Expected a JSON object.')
    for key in ('inputs', 'outputs'):
        values = payload.get(key, [])
        if not isinstance(values, list) or any(not isinstance(v, str) for v in values):
            raise ValueError(f'{key} must contain strings.')
    for key in ('gates', 'wires', 'truth_table'):
        values = payload.get(key, [])
        if not isinstance(values, list) or any(not isinstance(v, dict) for v in values):
            raise ValueError(f'{key} must contain objects.')
    for g in payload.get('gates', []):
        if not isinstance(g.get('id'), (int,str)) or not isinstance(g.get('label',''), str):
            raise ValueError('Invalid gate ID or label.')
    for w in payload.get('wires', []):
        if not all(isinstance(w.get(k), (int,str)) for k in ('fromId','toId')):
            raise ValueError('Invalid wire endpoints.')
    return payload

def offline_hint(payload):
    return {'hint': _hint_with_rules(payload), 'source':'rule-based'}
