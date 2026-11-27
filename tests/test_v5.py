import copy
import math
import pytest
from utils.transient import solve_transient, RC_STEP


def test_rc_charge():
    result=solve_transient(RC_STEP,.001,500)
    assert result['rows'][-1]['node_voltages_v']['out']==pytest.approx(5*(1-math.exp(-1)),rel=.002)
    assert result['rows'][0]['time_s']==pytest.approx(.000002)
    assert len(result['rows'])==500


def test_rc_discharge():
    net=copy.deepcopy(RC_STEP); net['elements'][0]['value']=0; net['elements'][2]['initial']=5
    assert solve_transient(net,.001,500)['rows'][-1]['node_voltages_v']['out']==pytest.approx(5/math.e,rel=.002)


def test_rl_charge():
    net=copy.deepcopy(RC_STEP); net['elements'][2].update(type='L',value=1)
    r=solve_transient(net,.001,500)['rows'][-1]
    assert r['branch_currents_a']['C1']==pytest.approx(.005*(1-math.exp(-1)),rel=.002)


def test_kcl():
    for row in solve_transient(RC_STEP,.005,20)['rows']:
        i=row['branch_currents_a']; assert i['R1']==pytest.approx(i['C1']); assert i['V1']==pytest.approx(-i['R1'])


@pytest.mark.parametrize('wave,expected',[('dc',5),('step',5),('sine',5),('pulse',5)])
def test_waveform(wave,expected):
    net=copy.deepcopy(RC_STEP); net['elements'][0].update(waveform=wave,frequency_hz=1)
    assert solve_transient(net,.5,2)['rows'][0]['node_voltages_v']['in']==pytest.approx(expected)


@pytest.mark.parametrize('steps',[0,1001,True,2.5])
def test_bad_steps(steps):
    with pytest.raises(ValueError): solve_transient(RC_STEP,.001,steps)


def test_floating():
    with pytest.raises(ValueError): solve_transient({'elements':RC_STEP['elements']+[{'id':'R2','type':'R','p':'a','n':'b','value':1}]},.001,2)


def test_invalid_value():
    net=copy.deepcopy(RC_STEP); net['elements'][2]['value']=float('nan')
    with pytest.raises(ValueError): solve_transient(net,.001,10)


def test_delayed_step():
    net=copy.deepcopy(RC_STEP); net['elements'][0]['delay_s']=.002
    rows=solve_transient(net,.003,3)['rows']; assert rows[0]['node_voltages_v']['in']==0; assert rows[1]['node_voltages_v']['in']==5
