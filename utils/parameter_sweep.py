"""Bounded DC parameter studies without mutating the original circuit."""
from copy import deepcopy
import math
from utils.analog import solve_dc
from utils.nonlinear import solve_nonlinear


def parameter_sweep(netlist, element_id, start, stop, points=21, node='out', logarithmic=False):
    if not isinstance(netlist,dict) or not isinstance(netlist.get('elements'),list) or not 1<=len(netlist['elements'])<=30:
        raise ValueError('Sweep requires 1–30 elements.')
    if type(points) is not int or not 2<=points<=60: raise ValueError('Use 2–60 points.')
    if any(type(v) not in (int,float) or not math.isfinite(v) or abs(v)>1e9 for v in (start,stop)) or start>=stop or (logarithmic and start<=0): raise ValueError('Invalid sweep range.')
    if not all(isinstance(e,dict) for e in netlist['elements']): raise ValueError('Invalid elements.')
    data=deepcopy(netlist); matches=[e for e in data['elements'] if e.get('id')==element_id]
    if len(matches)!=1: raise ValueError('Select an existing unique element ID.')
    nonlinear=any(e.get('type')=='D' for e in data['elements'])
    if nonlinear and points>20: raise ValueError('Nonlinear sweep limited to 20 points.')
    solver=solve_nonlinear if nonlinear else solve_dc
    rows=[]
    for i in range(points):
        fraction=i/(points-1)
        value= start if i==0 else stop if i==points-1 else math.exp(math.log(start)*(1-fraction)+math.log(stop)*fraction) if logarithmic else start+(stop-start)*fraction
        matches[0]['value']=value
        try: result=solver(data)
        except (ValueError,OverflowError) as exc: raise ValueError(f'Sweep failed at {value:g}: {exc}') from exc
        if node not in result['node_voltages_v']: raise ValueError('Unknown measurement node.')
        branch=next(e for e in result['elements'] if e['id']==element_id)
        rows.append({'value':value,'voltage_v':result['node_voltages_v'][node],'current_a':branch['current_a'],'power_w':branch['power_w']})
    return {'element_id':element_id,'node':node,'rows':rows}
