"""Session workspace helpers, independent of Streamlit."""
import json
from utils.circuit_schema import validate_circuit

EXAMPLE = {'circuit_name': 'LED Circuit', 'components': ['battery', 'resistor', 'led'], 'connections': ['battery -> resistor -> led']}

def parse_circuit(raw):
    if len(raw) > 1_000_000:
        raise ValueError('Circuit JSON exceeds 1 MB.')
    data = json.loads(raw)
    if isinstance(data, dict) and 'circuit_json' in data:
        data = data['circuit_json']
    return validate_circuit(data)
