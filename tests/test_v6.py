from copy import deepcopy
import pytest
from utils.schematic import compile_schematic,DIVIDER
from utils.analog import solve_dc
from utils.ac_analysis import solve_ac
from utils.transient import solve_transient


def test_divider():
    net=compile_schematic(DIVIDER)
    assert solve_dc(net)['node_voltages_v']['n2']==pytest.approx(5)

def test_ground_and_order():
    d=deepcopy(DIVIDER); d['wires'].reverse()
    assert compile_schematic(d)==compile_schematic(DIVIDER)

@pytest.mark.parametrize('change', ['missing_ground','missing_wire','bad_pin','duplicate_wire','short','duplicate_id','bad_value','bad_position','bad_kind'])
def test_bad_design(change):
    d=deepcopy(DIVIDER)
    if change=='missing_ground': d['components'].pop()
    elif change=='missing_wire': d['wires'].pop()
    elif change=='bad_pin': d['wires'][0][0]='X.p'
    elif change=='duplicate_wire': d['wires'].append(d['wires'][0][::-1])
    elif change=='short': d['wires'].append(['R1.p','R1.n'])
    elif change=='duplicate_id': d['components'][1]['id']='V1'
    elif change=='bad_value': d['components'][1]['value']=float('nan')
    elif change=='bad_position': d['components'][1]['x']=-1
    elif change=='bad_kind': d['components'][1]['type']=[]
    with pytest.raises(ValueError): compile_schematic(d)

def test_ac_and_transient():
    d=deepcopy(DIVIDER); d['components'][2].update(type='C',value=1e-6)
    net=compile_schematic(d)
    assert solve_ac(net,159.154943)['node_voltages_v']['n2']['magnitude']==pytest.approx(10/2**.5,rel=1e-5)
    assert solve_transient(net,.005,200)['rows'][-1]['node_voltages_v']['n2']>9.9
