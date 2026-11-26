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
