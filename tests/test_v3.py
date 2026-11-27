import pytest
from utils.analog import solve_dc, DIVIDER
from utils.project_store import ProjectStore
from ui.workspace import EXAMPLE

def test_divider():
    r=solve_dc(DIVIDER)
    assert r['node_voltages_v']['out']==pytest.approx(5)
    assert r['elements'][1]['current_a']==pytest.approx(.005)
    assert sum(e['power_w'] for e in r['elements'])==pytest.approx(0)

def test_current_source():
    r=solve_dc({'elements':[{'id':'I1','type':'I','p':'0','n':'a','value':.002},{'id':'R1','type':'R','p':'a','n':'0','value':1000}]})
    assert r['node_voltages_v']['a']==pytest.approx(2)

@pytest.mark.parametrize('elements',[[],[{'id':'R','type':'R','p':'a','n':'b','value':10}],[{'id':'I','type':'I','p':'a','n':'0','value':1}],[{'id':'R','type':'R','p':'a','n':'0','value':0}],[{'id':'R','type':'R','p':'a','n':'0','value':float('nan')}], [None]])
def test_invalid_dc(elements):
    with pytest.raises(ValueError): solve_dc({'elements':elements})

def test_revisions(tmp_path):
    path=tmp_path/'data'/'projects.db'
    s=ProjectStore(path); first=s.save('Demo',EXAMPLE); second=s.save('Demo',{**EXAMPLE,'circuit_name':'Changed'})
    s=ProjectStore(path)
    assert s.projects()[0]['revisions']==2
    assert [r['id'] for r in s.revisions(s.projects()[0]['id'])]==[second,first]
    assert s.load(first)==EXAMPLE
    assert s.load(second)['circuit_name']=='Changed'

def test_project_invalid(tmp_path):
    s=ProjectStore(tmp_path/'projects.db')
    with pytest.raises(ValueError): s.save('',EXAMPLE)
    with pytest.raises(ValueError): s.load(99)
    assert s.projects()==[]
