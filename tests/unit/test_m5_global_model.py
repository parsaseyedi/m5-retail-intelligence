import numpy as np
import pandas as pd
import lightgbm as lgb
from m5_retail.forecasting.features import MODEL_FEATURES, CATEGORICAL_FEATURES, NUMERIC_EXOGENOUS
from m5_retail.forecasting.global_model import CAT_INDEX, encode, demand_features, sale_state, recursive_batch, CONFIGS


def fixture(n=2, cutoff=60, horizon=3):
    frame = pd.DataFrame({'day_num':np.tile(np.arange(cutoff+1,cutoff+horizon+1),n),'as_of_day':cutoff})
    for c in CATEGORICAL_FEATURES:
        frame[c]='a'
    for c in NUMERIC_EXOGENOUS:
        frame[c]=1.0
    return frame, {c:{'a':0} for c in CATEGORICAL_FEATURES}


def test_recursive_state_uses_predictions():
    h=np.tile(np.arange(1,61,dtype=np.float64),(2,1))
    f,e=fixture()
    class LagPlus:
        def predict(self,x,num_threads):
            return x[:,MODEL_FEATURES.index('lag_1')]+1
    p=recursive_batch(LagPlus(),h,f,e,60,horizon=3)
    np.testing.assert_array_equal(p,np.tile([61,62,63],(2,1)))
    np.testing.assert_array_equal(h[:,-1],[60,60])


def test_rolling_and_sale_state():
    h=np.zeros((2,60)); h[0,0]=2; h[0,-2]=4
    first,last=sale_state(h)
    assert first[0]==1 and last[0]==59 and np.isnan(first[1])
    features=demand_features(h[:,-56:],first,last,61)
    assert features['lag_1'][0]==0 and features['lag_7'][0]==0
    assert np.isclose(features['rolling_mean_7'][0],4/7)
    assert np.isclose(features['rolling_std_7'][0],np.std(h[0,-7:],ddof=1))
    assert np.isclose(features['rolling_zero_rate_7'][0],6/7)
    assert features['days_since_last_sale'][0]==2


def test_unknown_categories_and_missing_numeric():
    f,e=fixture(); f[CATEGORICAL_FEATURES[0]]='unknown'
    for c in MODEL_FEATURES:
        if c not in f: f[c]=np.nan
    x=encode(f,e)
    assert (x[:,CAT_INDEX[0]]==-1).all()
    assert np.isnan(x[:,MODEL_FEATURES.index('lag_1')]).all()


def test_lightgbm_two_objectives_and_memmap(tmp_path):
    rng=np.random.default_rng(42)
    x=np.memmap(tmp_path/'x.dat',mode='w+',dtype='float32',shape=(400,len(MODEL_FEATURES)))
    x[:]=rng.random(x.shape)
    x[:,CAT_INDEX]=rng.integers(0,3,size=(400,len(CAT_INDEX)))
    y=np.memmap(tmp_path/'y.dat',mode='w+',dtype='float32',shape=(400,)); y[:]=rng.poisson(2,size=400)
    d=lgb.Dataset(x,label=y,feature_name=MODEL_FEATURES,categorical_feature=CAT_INDEX,params={'max_bin':63,'feature_pre_filter':False,'num_threads':2},free_raw_data=True)
    d.construct()
    for config in CONFIGS.values():
        params={k:v for k,v in config.items() if k!='rounds'}
        m=lgb.train(dict(**params,max_bin=63,feature_pre_filter=False,num_threads=2,verbosity=-1,min_data_in_leaf=5),d,num_boost_round=3)
        f,e=fixture(); p=recursive_batch(m,np.ones((2,60)),f,e,60,horizon=3)
        assert p.shape==(2,3) and np.isfinite(p).all() and (p>=0).all()
