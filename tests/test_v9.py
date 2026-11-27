from copy import deepcopy
import pytest
from utils.analog import DIVIDER
from utils.design_analysis import tolerance_study, optimize_value


def test_reproducible():
    assert tolerance_study(DIVIDER,{'R1':5}) == tolerance_study(DIVIDER,{'R1':5})


def test_zero_tolerance():
    r=tolerance_study(DIVIDER,{'R1':0},lower=5,upper=5)
    assert r['mean_v']==5 and r['std_v']==0 and r['yield_percent']==100


def test_bounds():
    r=tolerance_study(DIVIDER,{'R1':10,'R2':10})
    assert 4.5 <= r['min_v'] <= r['max_v'] <= 5.5
    assert r['successful']==100


def test_no_mutation():
    original=deepcopy(DIVIDER)
    tolerance_study(DIVIDER,{'R1':5})
    optimize_value(DIVIDER,'R1',100,2000,5,20)
    assert DIVIDER==original


def test_optimum():
    r=optimize_value(DIVIDER,'R1',1000,3000,10/3,3)
    assert r['best']['value']==2000
    assert r['absolute_error_v']==pytest.approx(0)
    assert r['optimized_netlist']['elements'][1]['value']==2000


@pytest.mark.parametrize('kwargs',[{'samples':0},{'samples':True},{'seed':-1},{'node':'missing'},{'lower':6,'upper':5}])
def test_invalid_options(kwargs):
    with pytest.raises(ValueError): tolerance_study(DIVIDER,{'R1':5},**kwargs)


@pytest.mark.parametrize('tol',[{}, {'R1':100}, {'R1':-1}, {'R1':float('nan')}, {'unknown':5}])
def test_invalid_tolerances(tol):
    with pytest.raises(ValueError): tolerance_study(DIVIDER,tol)
