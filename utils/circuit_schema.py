"""Shared validation for the legacy CircuitMind interchange format."""

def validate_circuit(value):
    if not isinstance(value, dict):
        raise ValueError('Circuit must be a JSON object.')
    name = value.get('circuit_name', 'Unnamed circuit')
    if not isinstance(name, str) or len(name) > 200 or any(ord(c) < 32 for c in name):
        raise ValueError('Circuit name must be text (maximum 200 characters, no control characters).')
    for key, limit in [('components', 200), ('connections', 500)]:
        items = value.get(key)
        if not isinstance(items, list) or len(items) > limit:
            raise ValueError(f'{key} must be a list with at most {limit} entries.')
        if any(not isinstance(s, str) or not s.strip() or len(s) > 2000 or any(ord(c) < 32 for c in s) for s in items):
            raise ValueError(f'{key} entries must be nonempty single-line strings (maximum 2000 characters).')
    return {**value, 'circuit_name': name, 'components': [s.strip() for s in value['components']], 'connections': [s.strip() for s in value['connections']]}
