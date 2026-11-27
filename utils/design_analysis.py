"""Reproducible bounded tolerance studies and discrete design searches (SI units)."""
from copy import deepcopy
from math import isfinite
from random import Random
from statistics import mean, pstdev
from utils.analog import solve_dc
from utils.nonlinear import solve_nonlinear
from utils.parameter_sweep import parameter_sweep


def _number(value, label):
    if type(value) not in (int, float) or not isfinite(value):
        raise ValueError(f'{label} must be a finite number.')
    return value


def tolerance_study(netlist, tolerances, node='out', samples=100, seed=42, lower=None, upper=None):
    """Independent uniform relative tolerances, expressed in percent.

    Yield is conditional on successful solves; failed solves are reported separately.
    """
    if not isinstance(netlist, dict) or not isinstance(netlist.get('elements'), list) or not 1 <= len(netlist['elements']) <= 20:
        raise ValueError('Use 1–20 circuit elements.')
    if type(samples) is not int or not 2 <= samples <= 200 or type(seed) is not int or not 0 <= seed <= 2**32-1:
        raise ValueError('Use 2–200 samples and an unsigned 32-bit integer seed.')
    if not isinstance(tolerances, dict) or not tolerances:
        raise ValueError('Specify at least one component tolerance.')
    data = deepcopy(netlist)
    if not all(isinstance(e, dict) and isinstance(e.get('id'), str) for e in data['elements']):
        raise ValueError('Invalid circuit elements.')
    parts = {e['id']: e for e in data['elements']}
    nonlinear = any(e.get('type') == 'D' for e in parts.values())
    if nonlinear and samples > 30:
        raise ValueError('Nonlinear studies support at most 30 samples.')
    solver = solve_nonlinear if nonlinear else solve_dc
    nominal = solver(data)['node_voltages_v']
    if not isinstance(node, str) or node not in nominal:
        raise ValueError('Unknown measurement node.')
    originals = {}
    for name, percent in tolerances.items():
        if name not in parts or not 0 <= _number(percent, 'Tolerance') < 100:
            raise ValueError('Select existing elements and tolerances from 0 to less than 100 percent.')
        originals[name] = parts[name]['value']
    for bound in (lower, upper):
        if bound is not None: _number(bound, 'Limit')
    if lower is not None and upper is not None and lower > upper:
        raise ValueError('Lower limit must not exceed upper limit.')
    rng = Random(seed); rows = []; failures = []
    for i in range(samples):
        values = {name: originals[name]*(1+rng.uniform(-tolerances[name], tolerances[name])/100) for name in sorted(originals)}
        for name, value in values.items(): parts[name]['value'] = value
        try:
            voltage = solver(data)['node_voltages_v'][node]
        except (ValueError, OverflowError) as exc:
            failures.append({'sample': i+1, 'error': str(exc)}); continue
        rows.append({'sample': i+1, 'voltage_v': voltage, 'values': values})
    voltages = [r['voltage_v'] for r in rows]
    inside = sum((lower is None or v >= lower) and (upper is None or v <= upper) for v in voltages)
    return {'node':node, 'seed':seed, 'nominal_v':nominal[node], 'requested':samples, 'successful':len(rows), 'failed':len(failures), 'failures':failures, 'rows':rows,
            'mean_v':mean(voltages) if voltages else None, 'std_v':pstdev(voltages) if voltages else None,
            'min_v':min(voltages) if voltages else None, 'max_v':max(voltages) if voltages else None,
            'yield_percent':100*inside/len(rows) if rows and (lower is not None or upper is not None) else None}


def optimize_value(netlist, element_id, start, stop, target, points=41, node='out', logarithmic=False):
    """Return the best sampled candidate, not a guaranteed continuous optimum."""
    _number(target, 'Target voltage')
    sweep = parameter_sweep(netlist, element_id, start, stop, points, node, logarithmic)
    best = min(sweep['rows'], key=lambda r: abs(r['voltage_v']-target))
    optimized = deepcopy(netlist)
    next(e for e in optimized['elements'] if e['id']==element_id)['value'] = best['value']
    return {**sweep, 'target_v':target, 'best':best, 'absolute_error_v':abs(best['voltage_v']-target), 'optimized_netlist':optimized}
