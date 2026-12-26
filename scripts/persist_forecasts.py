"""Persist completed Phase 7 experiment and its verified Phase 6 baselines, without fitting models."""
import argparse
import csv
import hashlib
import io
import json
import uuid
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import text

from m5_retail.config import PROJECT_ROOT
from m5_retail.database.connection import get_engine
from m5_retail.evaluation.data import read_history

N = 30490
H = 28
CUTS = (1801, 1829, 1857, 1885, 1913)
BASE = ('naive_1', 'seasonal_naive_7', 'seasonal_naive_28', 'recent_mean_28')
ML = ('lightgbm_poisson', 'lightgbm_l2')
LEVELS = {'overall', 'total', 'state', 'store', 'category', 'department',
          'state_category', 'state_department', 'store_category', 'store_department',
          'item', 'item_state', 'item_store'}
SEGMENTS = {'state_id': 3, 'store_id': 10, 'cat_id': 3, 'dept_id': 7, 'horizon': 28}
SCHEMA = Path(__file__).with_name('forecast_schema.sql')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def find_run(kind, pattern, audit, wanted=None):
    paths = sorted((PROJECT_ROOT / 'artifacts' / kind).glob(pattern), reverse=True)
    for path in paths:
        if path.name.endswith('.partial') or not (path / 'manifest.json').is_file():
            continue
        m = read_json(path / 'manifest.json')
        if m['input_ingestion_run_id'] == audit and (wanted is None or m['run_id'] == wanted):
            if kind == 'baselines' and (m.get('scope') != 'backtest' or m.get('holdout_scored')):
                continue
            if kind == 'lightgbm' and not m.get('holdout_scored'):
                continue
            return path, m
    raise FileNotFoundError(f'No completed {kind} artifact matching ingestion {audit}, run {wanted}')


def fingerprint(paths):
    h = hashlib.sha256()
    for p in paths:
        h.update(p.name.encode())
        with p.open('rb') as f:
            for b in iter(lambda: f.read(1024 * 1024), b''):
                h.update(b)
    return h.hexdigest()


def stable_run_id(experiment_id, fold, model):
    return str(uuid.uuid5(uuid.UUID(experiment_id), f'{fold}:{model}'))


def validate_arrays(z, ids, actual, cutoff, models):
    require(set(z.files) == {'series_id', 'forecast_day', 'actual', 'dollar_sales_28', *models},
            'Unexpected NPZ columns or model set')
    require(np.array_equal(z['series_id'], ids), 'Series ordering differs')
    require(np.array_equal(z['forecast_day'], np.arange(cutoff+1, cutoff+H+1)), 'Wrong forecast days')
    require(np.array_equal(z['actual'], actual), 'Artifact actuals differ from database history')
    w = z['dollar_sales_28']
    require(w.shape == (len(ids),) and np.isfinite(w).all() and (w >= 0).all(), 'Bad weight vector')
    for model in models:
        p = z[model]
        require(p.shape == actual.shape and np.isfinite(p).all() and (p >= 0).all(), f'Bad predictions: {model}')


def metric_rows(frame, segments, fold, cutoff, model, pred, actual):
    a = frame[(frame.fold == fold) & (frame.model == model)]
    b = segments[(segments.fold == fold) & (segments.model == model)]
    require(len(a) == len(LEVELS) and set(a.level) == LEVELS, 'Missing or duplicate hierarchy metrics')
    require((a.cutoff == cutoff).all() and (b.cutoff == cutoff).all(), 'Metric cutoff mismatch')
    require(b.groupby('segment_type').size().to_dict() == SEGMENTS and not b.duplicated(['segment_type','segment']).any(), 'Segment coverage mismatch')
    overall = a[a.level == 'overall'].iloc[0]
    error = pred.astype(np.float64) - actual
    for name, value in [('mae', np.abs(error).mean()), ('rmse', np.sqrt(np.mean(error**2))), ('bias', error.mean())]:
        require(np.isclose(overall[name], value, rtol=2e-6, atol=2e-6), f'Metric {name} differs from predictions')
    require(np.isclose(overall.wrmsse, a[a.level != 'overall'].wrmsse.mean(), rtol=1e-8), 'Overall WRMSSE is not mean of levels')
    rows = []
    for group, df, key, fields in [
        ('hierarchy', a, 'level', ['mae','rmse','bias','rmsse','wrmsse','strict_wrmsse','n_series','n_valid_scale','n_positive_weight_invalid_scale','invalid_scale_weight']),
        (None, b, 'segment', ['n_observations','mae','rmse','bias'])]:
        for r in df.to_dict('records'):
            for field in fields:
                value = r[field]
                require(pd.isna(value) or np.isfinite(float(value)), 'Nonfinite metric')
                rows.append((group or r['segment_type'], str(r[key]), field, None if pd.isna(value) else float(value)))
    return rows


def copy_predictions(cur, run_id, ids, days, actual, pred):
    sql = '''COPY ml.forecast_prediction (run_id,series_id,forecast_day,actual_units,predicted_units) FROM STDIN WITH (FORMAT CSV)'''
    for start in range(0, len(ids), 500):
        stop = min(start+500, len(ids))
        with io.StringIO() as buf:
            writer = csv.writer(buf, lineterminator='\n')
            writer.writerows((run_id, int(ids[i]), int(day), int(actual[i,j]), float(pred[i,j]))
                             for i in range(start, stop) for j, day in enumerate(days))
            buf.seek(0)
            cur.copy_expert(sql, buf)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-id', help='Phase 7 manifest run ID; default latest completed matching ingestion')
    args = parser.parse_args()
    engine = get_engine()
    try:
        with engine.connect().execution_options(isolation_level='REPEATABLE READ') as conn, conn.begin():
            require(conn.execute(text('select pg_try_advisory_xact_lock(514001)')).scalar_one(), 'Another ingestion/persistence operation is active')
            audit = conn.execute(text('select run_id::text,sales_rows from raw.load_audit order by completed_at desc limit 1')).one()
            require(audit[1] == N*1941, 'Raw audit mismatch')
            path, m = find_run('lightgbm', 'run_*', audit[0], args.run_id)
            baseline, bm = find_run('baselines','backtest_*',audit[0],m['baseline_run_id'])
            require(m['backtest_cutoffs'] == list(CUTS[:4]) and bm['cutoffs'] == list(CUTS[:4]) and m['holdout_cutoff'] == CUTS[4], 'Unexpected temporal boundaries')
            require(all(x['series_count'] == N and x['hierarchy_count'] == 42840 and x['horizon'] == H for x in (m,bm)), 'Artifact scope mismatch')
            winner = m['selected_lightgbm']
            require(winner in ML, 'Unknown selected LightGBM model')
            eid = m['run_id']
            folds = [f'fold_{i}' for i in range(1,5)] + ['holdout']
            common = ['manifest.json','series.csv','metrics.csv','segment_metrics.csv','summary.csv']
            files = [path/x for x in common + ['selection.json','holdout_metrics.csv','holdout_segment_metrics.csv','holdout_summary.csv'] + [f'{f}.npz' for f in folds]]
            files += [baseline/x for x in common + [f'{f}.npz' for f in folds[:4]]]
            digest = fingerprint(files)
            print(f'Experiment: {eid}\nBaseline reference: {bm["run_id"]}\nSelected LightGBM: {winner}\nSelected overall: {m["selected_overall"]}', flush=True)
            print(pd.read_csv(path/'summary.csv').to_string(index=False), flush=True)
            print('\nFinal holdout:\n'+pd.read_csv(path/'holdout_summary.csv').to_string(index=False), flush=True)
            with conn.connection.cursor() as cur:
                cur.execute(SCHEMA.read_text(encoding='utf-8'))
                cur.execute('select artifact_sha256 from ml.forecast_experiment where experiment_id=%s', (eid,))
                old = cur.fetchone()
                if old:
                    require(old[0] == digest, 'Existing experiment ID has different artifact contents')
                    print('Experiment already persisted; checking row coverage, no duplicates inserted.', flush=True)
                else:
                    ids, meta, history = read_history(conn,1941)
                    dbmeta = pd.DataFrame(meta).set_index('series_id').sort_index()
                    for p in (path, baseline):
                        supplied = pd.read_csv(p/'series.csv').set_index('series_id').sort_index()
                        require(dbmeta.equals(supplied[dbmeta.columns]), f'Series metadata differs: {p.name}')
                    cur.execute('''insert into ml.forecast_experiment(experiment_id,baseline_artifact_id,ingestion_run_id,artifact_path,artifact_sha256,manifest,baseline_manifest) values (%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb)''', (eid,bm['run_id'],audit[0],str(path.relative_to(PROJECT_ROOT)),digest,json.dumps(m),json.dumps(bm)))
                    frames = (pd.read_csv(path/'metrics.csv'),pd.read_csv(path/'segment_metrics.csv'))
                    hold = (pd.read_csv(path/'holdout_metrics.csv'),pd.read_csv(path/'holdout_segment_metrics.csv'))
                    baseframes = (pd.read_csv(baseline/'metrics.csv'),pd.read_csv(baseline/'segment_metrics.csv'))
                    for fold, cutoff in zip(folds,CUTS):
                        models = BASE + ((winner,) if fold == 'holdout' else ML)
                        actual = history[:,cutoff:cutoff+H]
                        with np.load(path/f'{fold}.npz',allow_pickle=False) as z:
                            validate_arrays(z,ids,actual,cutoff,models)
                            if fold != 'holdout':
                                with np.load(baseline/f'{fold}.npz',allow_pickle=False) as bz:
                                    validate_arrays(bz,ids,actual,cutoff,BASE)
                                    for model in BASE:
                                        require(np.array_equal(z[model],bz[model]),f'Baseline prediction changed: {fold}/{model}')
                                    require(np.array_equal(z['dollar_sales_28'],bz['dollar_sales_28']), 'Baseline weights changed')
                            for model in models:
                                pred = z[model]
                                rid = stable_run_id(eid,fold,model)
                                original = model in BASE and fold != 'holdout'
                                source = bm if original else m
                                is_ml = model in ML
                                params = {'horizon':H,'metric_policy':source['metric_policy']}
                                if is_ml:
                                    params.update(m['common_training_params']); params.update(m['configs'][model]); params.update(seed=m['seed'],threads=m['threads'])
                                else:
                                    params.update(method=model)
                                start = m['training_windows'][fold][0] if is_ml else 1
                                mr = metric_rows(*(hold if fold == 'holdout' else frames),fold,cutoff,model,pred,actual)
                                if original:
                                    orig = metric_rows(*baseframes,fold,cutoff,model,pred,actual)
                                    x,y = dict((r[:3],r[3]) for r in mr),dict((r[:3],r[3]) for r in orig)
                                    require(x.keys()==y.keys() and all((x[k] is None and y[k] is None) or (x[k] is not None and y[k] is not None and np.isclose(x[k],y[k],rtol=1e-8,atol=1e-8)) for k in x), 'Baseline metrics changed')
                                cur.execute('''insert into ml.forecast_run(run_id,experiment_id,source_artifact_id,model_name,model_version,feature_version,git_sha,fold,scope,cutoff_day,training_cutoff,train_start_day,horizon,parameters,created_at) select %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,calendar_date,%s,%s,%s::jsonb,%s from raw.calendar where day_num=%s''', (rid,eid,source['run_id'],model,m['lightgbm'] if is_ml else 'baseline-v1',m['feature_version'] if is_ml else 'history-only-v1',source.get('git_sha'),fold,'holdout' if fold=='holdout' else 'backtest',cutoff,start,H,json.dumps(params),source['completed_at_utc'],cutoff))
                                require(cur.rowcount==1,'Cutoff date not found')
                                copy_predictions(cur,rid,ids,z['forecast_day'],actual,pred)
                                cur.executemany('insert into ml.forecast_metric values (%s,%s,%s,%s,%s)', [(rid,*r) for r in mr])
                                print(f'  {fold}/{model}: {N*H:,} predictions persisted in transaction',flush=True)
                    del history
                cur.execute('''select r.fold,r.model_name,r.cutoff_day,count(p.run_id),min(p.forecast_day),max(p.forecast_day) from ml.forecast_run r left join ml.forecast_prediction p using(run_id) where r.experiment_id=%s group by 1,2,3''',(eid,))
                coverage=cur.fetchall()
                expected={(f,model) for f in folds for model in BASE+((winner,) if f=='holdout' else ML)}
                require({(f,model) for f,model,*_ in coverage}==expected and all(n==N*H and lo==c+1 and hi==c+H for _,_,c,n,lo,hi in coverage),'Persisted prediction coverage mismatch')
                cur.execute('''select count(*) from ml.forecast_metric m join ml.forecast_run r using(run_id) where r.experiment_id=%s''',(eid,))
                count=cur.fetchone()[0]
                require(count==len(expected)*(len(LEVELS)*10+sum(SEGMENTS.values())*4),'Persisted metric count mismatch')
                cur.execute('analyze ml.forecast_run; analyze ml.forecast_prediction; analyze ml.forecast_metric;')
                print(f'Validated {len(expected)} model/fold runs, {len(expected)*N*H:,} predictions, {count:,} metric rows.',flush=True)
        print('Forecast persistence transaction committed.',flush=True)
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
