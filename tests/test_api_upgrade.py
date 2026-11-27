import pytest
pytest.importorskip('slowapi')
from fastapi.testclient import TestClient
from api import app as api
from ui.workspace import EXAMPLE


def test_api_endpoints(monkeypatch):
    monkeypatch.setattr(api, 'API_KEY', 'test-key')
    monkeypatch.setenv('CIRCUITMIND_OFFLINE', '1')
    client=TestClient(api.app)
    headers={'x-api-key':'test-key'}
    assert client.get('/health').status_code==200
    assert client.post('/generate',json={'prompt':'led'}).status_code==401
    assert client.post('/generate',json={'prompt':'led'},headers=headers).status_code==200
    assert client.post('/diagnose',json={'circuit_json':EXAMPLE},headers=headers).status_code==200
    assert client.post('/diagnose',json={'circuit_json':{}},headers=headers).status_code==422
    assert client.get('/cv/status',headers=headers).status_code==200
    from generate.generate import generate_with_rules
    result=client.post('/truth-table',json={'circuit_json':generate_with_rules('half adder')},headers=headers)
    assert result.status_code==200 and len(result.json()['truth_table'])==4


def test_ac_endpoints(monkeypatch):
    from utils.ac_analysis import RC_FILTER
    monkeypatch.setattr(api,'API_KEY','test-key')
    client=TestClient(api.app)
    headers={'x-api-key':'test-key'}
    payload={'netlist':RC_FILTER,'frequency_hz':100}
    assert client.post('/simulate/ac',json=payload).status_code==401
    assert client.post('/simulate/ac',json=payload,headers=headers).status_code==200
    assert client.post('/simulate/ac',json={**payload,'frequency_hz':0},headers=headers).status_code==422
    result=client.post('/simulate/sweep',json={'netlist':RC_FILTER,'start_hz':10,'stop_hz':1000,'points':3},headers=headers)
    assert result.status_code==200 and len(result.json()['rows'])==3


def test_transient_endpoint(monkeypatch):
    from utils.transient import RC_STEP
    monkeypatch.setattr(api,'API_KEY','test-key')
    client=TestClient(api.app); headers={'x-api-key':'test-key'}
    payload={'netlist':RC_STEP,'stop_s':.005,'steps':10}
    assert client.post('/simulate/transient',json=payload).status_code==401
    result=client.post('/simulate/transient',json=payload,headers=headers)
    assert result.status_code==200 and len(result.json()['rows'])==10
    assert client.post('/simulate/transient',json={**payload,'steps':1001},headers=headers).status_code==422


def test_design_endpoints(monkeypatch):
    from utils.analog import DIVIDER
    monkeypatch.setattr(api,'API_KEY','test-key')
    client=TestClient(api.app); headers={'x-api-key':'test-key'}
    payload={'netlist':DIVIDER,'tolerances':{'R1':5},'samples':10}
    assert client.post('/simulate/tolerance',json=payload).status_code==401
    response=client.post('/simulate/tolerance',json=payload,headers=headers)
    assert response.status_code==200 and response.json()['successful']==10
    assert client.post('/simulate/tolerance',json={**payload,'samples':201},headers=headers).status_code==422
    response=client.post('/simulate/optimize',json={'netlist':DIVIDER,'element_id':'R1','start':1000,'stop':3000,'points':3,'target':5},headers=headers)
    assert response.status_code==200 and response.json()['best']['value']==1000
