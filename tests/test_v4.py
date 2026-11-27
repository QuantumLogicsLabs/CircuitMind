import math
import pytest
from utils.ac_analysis import solve_ac, frequency_sweep, RC_FILTER


def test_rc_cutoff():
    f=1/(2*math.pi*1000*1e-6)
    result=solve_ac(RC_FILTER,f)
    out=result['node_voltages_v']['out']
    assert out['magnitude']==pytest.approx(1/math.sqrt(2))
    assert out['phase_deg']==pytest.approx(-45)
    assert sum(e['real_power_w'] for e in result['elements'])==pytest.approx(0,abs=1e-12)
    assert sum(e['reactive_power_var'] for e in result['elements'])==pytest.approx(0,abs=1e-12)


def test_inductor():
    n={'elements':[{'id':'V1','type':'V','p':'a','n':'0','value':1},{'id':'L1','type':'L','p':'a','n':'0','value':1}]}
    r=solve_ac(n,1/(2*math.pi))['elements'][1]
    assert r['current_a']['phase_deg']==pytest.approx(-90)
    assert r['reactive_power_var']==pytest.approx(1)


def test_current_source():
    n={'elements':[{'id':'I1','type':'I','p':'0','n':'a','value':2,'phase_deg':90},{'id':'R1','type':'R','p':'a','n':'0','value':3}]}
    v=solve_ac(n,100)['node_voltages_v']['a']
    assert v['imag']==pytest.approx(6)


def test_sweep():
    rows=frequency_sweep(RC_FILTER,10,10000,4,'out')
    assert [r['frequency_hz'] for r in rows]==pytest.approx([10,100,1000,10000])
    assert rows[0]['gain_db']>rows[-1]['gain_db']


@pytest.mark.parametrize('frequency',[0,-1,float('nan'),True,float('inf')])
def test_invalid_frequency(frequency):
    with pytest.raises(ValueError): solve_ac(RC_FILTER,frequency)


def test_floating():
    n={'elements':[{'id':'R1','type':'R','p':'a','n':'0','value':1},{'id':'R2','type':'R','p':'b','n':'c','value':1}]}
    with pytest.raises(ValueError,match='Singular'): solve_ac(n,100)


def test_duplicate():
    with pytest.raises(ValueError): solve_ac({'elements':RC_FILTER['elements']*2},100)


def test_sweep_limits():
    with pytest.raises(ValueError): frequency_sweep(RC_FILTER,1,100,101,'out')
    with pytest.raises(ValueError): frequency_sweep(RC_FILTER,1,100,10,'missing')
