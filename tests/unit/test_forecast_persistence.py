import numpy as np
import pytest
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'scripts'))
from persist_forecasts import stable_run_id, validate_arrays, fingerprint


def test_run_id_stable_and_distinct():
    e='74ec2a6d-ff00-40f1-a8ad-407ca4a27076'
    assert stable_run_id(e,'fold_1','a')==stable_run_id(e,'fold_1','a')
    assert stable_run_id(e,'fold_1','a')!=stable_run_id(e,'fold_2','a')
    assert stable_run_id(e,'fold_1','a')!=stable_run_id(e,'fold_1','b')


def test_arrays_validate_and_reject_wrong_actual(tmp_path):
    ids=np.arange(1,3); a=np.ones((2,28),dtype=int)
    p=tmp_path/'fold.npz'
    np.savez(p,series_id=ids,forecast_day=np.arange(11,39),actual=a,dollar_sales_28=np.ones(2),model=a)
    with np.load(p) as z:
        validate_arrays(z,ids,a,10,['model'])
        with pytest.raises(ValueError,match='actuals'):
            validate_arrays(z,ids,a+1,10,['model'])
        with pytest.raises(ValueError,match='forecast days'):
            validate_arrays(z,ids,a,11,['model'])


def test_fingerprint_detects_changes(tmp_path):
    p=tmp_path/'x'; p.write_bytes(b'a'); h=fingerprint([p]); p.write_bytes(b'b')
    assert h!=fingerprint([p])
