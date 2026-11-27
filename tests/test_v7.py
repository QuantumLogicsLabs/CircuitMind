import copy
import pytest
from utils.nonlinear import solve_nonlinear, DIODE_EXAMPLE
from utils.schematic import compile_schematic, DIVIDER

def test_forward_diode():
    r=solve_nonlinear(DIODE_EXAMPLE)
    assert .55<r['node_voltages_v']['out']<.6
    assert r['elements'][1]['current_a']==pytest.approx(r['elements'][2]['current_a'],abs=1e-10)
    assert sum(e['power_w'] for e in r['elements'])==pytest.approx(0,abs=1e-9)

def test_reverse_diode():
    n=copy.deepcopy(DIODE_EXAMPLE); n['elements'][0]['value']=-5
    r=solve_nonlinear(n)
    assert r['elements'][2]['current_a']==pytest.approx(-1e-12,abs=1e-14)

def test_ideality():
    n=copy.deepcopy(DIODE_EXAMPLE); n['elements'][2]['ideality']=2
    assert solve_nonlinear(n)['node_voltages_v']['out']>1

@pytest.mark.parametrize('value',[0,-1,True,float('nan'),1])
def test_invalid_diode(value):
    n=copy.deepcopy(DIODE_EXAMPLE); n['elements'][2]['value']=value
    with pytest.raises(ValueError): solve_nonlinear(n)

def test_schematic_diode():
    d=copy.deepcopy(DIVIDER); d['components'][2].update(type='D',value=1e-12)
    r=solve_nonlinear(compile_schematic(d)); assert .5<r['elements'][2]['voltage_v']<.7

def test_linear_compatibility():
    from utils.analog import DIVIDER as net
    assert solve_nonlinear(net)['node_voltages_v']['out']==pytest.approx(5)

def test_floating():
    n=copy.deepcopy(DIODE_EXAMPLE); n['elements'].append({'id':'R2','type':'R','p':'a','n':'b','value':1000})
    with pytest.raises(ValueError): solve_nonlinear(n)
