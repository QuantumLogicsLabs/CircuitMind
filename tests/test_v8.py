import pytest
from copy import deepcopy
from utils.spice import import_spice, export_spice, parse_value, EXAMPLE
from utils.parameter_sweep import parameter_sweep
from utils.analog import solve_dc
from utils.nonlinear import DIODE_EXAMPLE

@pytest.mark.parametrize('text,value',[('1M',.001),('2MEG',2e6),('4.7k',4700),('2e-3',.002),('1u',1e-6)])
def test_units(text,value): assert parse_value(text)==pytest.approx(value)

def test_roundtrip():
    data=import_spice(EXAMPLE)
    assert import_spice(export_spice(data))==data
    assert solve_dc(data)['node_voltages_v']['out']==pytest.approx(5)

@pytest.mark.parametrize('text',['title\n.include secret\n.end','title\nR1 a 0 1k','title\nR1 a 0 1k\nR1 a 0 2k\n.end','title\nV1 a 0 PULSE(1 2)\n.end','title\nR1 a b 1k\n.end','title\nR1 a 0 1k\n.end\nR2 a 0 1k'])
def test_reject(text):
    with pytest.raises(ValueError): import_spice(text)

def test_export_no_loss():
    data=import_spice(EXAMPLE); data['elements'][0]['phase_deg']=30
    with pytest.raises(ValueError): export_spice(data)

def test_sweep():
    data=import_spice(EXAMPLE); before=deepcopy(data)
    rows=parameter_sweep(data,'R1',1000,3000,3)['rows']
    assert [r['voltage_v'] for r in rows]==pytest.approx([5,10/3,2.5]); assert data==before

def test_log():
    rows=parameter_sweep(import_spice(EXAMPLE),'R1',100,10000,3,logarithmic=True)['rows']
    assert [r['value'] for r in rows]==pytest.approx([100,1000,10000])

def test_nonlinear():
    rows=parameter_sweep(DIODE_EXAMPLE,'V1',1,5,3)['rows']
    assert rows[0]['voltage_v']<rows[-1]['voltage_v']

@pytest.mark.parametrize('kwargs',[{'points':1},{'node':'missing'},{'logarithmic':True,'start':-1},{'element_id':'missing'}])
def test_invalid_sweep(kwargs):
    args=dict(element_id='R1',start=100,stop=200,points=3); args.update(kwargs)
    with pytest.raises(ValueError): parameter_sweep(import_spice(EXAMPLE),**args)
