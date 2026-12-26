"""Train global LightGBM candidates on four origins, then score one locked holdout."""
import argparse
import gc
import json
import platform
import tempfile
import time
import uuid
from datetime import datetime, timezone

import lightgbm as lgb
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sqlalchemy import text

from m5_retail.config import PROJECT_ROOT
from m5_retail.database.connection import get_engine
from m5_retail.evaluation.data import read_history, read_price_weights
from m5_retail.evaluation.hierarchy import make_hierarchy
from m5_retail.evaluation.metrics import evaluate_fold
from m5_retail.forecasting.baselines import BACKTEST_CUTOFFS, HOLDOUT_CUTOFF, HORIZON, make_baselines
from m5_retail.forecasting.features import MODEL_FEATURES
from m5_retail.forecasting.global_model import CONFIGS, SEED, CAT_INDEX, make_encoders, fill_training, forecast
from run_baselines import write_csv, extra_metrics, git_revision


def summary(rows):
    frame = pd.DataFrame(rows).query("level == 'overall'")
    result = frame.groupby('model', as_index=False).agg(
        mean_wrmsse=('wrmsse','mean'), std_wrmsse=('wrmsse','std'),
        mean_strict_wrmsse=('strict_wrmsse','mean'), strict_fold_count=('strict_wrmsse','count'),
        mean_mae=('mae','mean'), mean_rmse=('rmse','mean'), mean_rmsse=('rmsse','mean'),
        mean_bias=('bias','mean'), folds=('fold','count'),
        fallback_series_fold_count=('n_positive_weight_invalid_scale','sum')).sort_values('mean_wrmsse')
    result.loc[result.strict_fold_count != result.folds, 'mean_strict_wrmsse'] = np.nan
    return result


def find_baseline(audit_id):
    root = PROJECT_ROOT / 'artifacts' / 'baselines'
    for path in sorted(root.glob('backtest_*'), reverse=True):
        if path.name.endswith('.partial') or not (path/'manifest.json').exists():
            continue
        m = json.loads((path/'manifest.json').read_text(encoding='utf-8'))
        if m['input_ingestion_run_id'] == audit_id and m['cutoffs'] == list(BACKTEST_CUTOFFS) and not m['holdout_scored']:
            return path, m['run_id']
    raise RuntimeError('No matching completed baseline artifact found')


def fit_predict(conn, cutoff, history, metadata, names, args, folder):
    first_day = max(1, cutoff-args.train_days+1) if args.train_days else 1
    print(f'\nTraining labels d_{first_day}..d_{cutoff}: {(cutoff-first_day+1)*len(metadata):,} rows', flush=True)
    encoders = make_encoders(conn, metadata, cutoff)
    folder.mkdir()
    (folder/'encoders.json').write_text(json.dumps(encoders, indent=2), encoding='utf-8')
    predictions = {}
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        from pathlib import Path
        x,y = fill_training(conn, cutoff, first_day, metadata, encoders, args.batch_size, Path(temp))
        dataset = lgb.Dataset(x, label=y, feature_name=MODEL_FEATURES, categorical_feature=CAT_INDEX,
                              params={'max_bin':63,'data_random_seed':SEED,'feature_pre_filter':False,
                                      'num_threads':args.threads}, free_raw_data=True)
        dataset.construct()
        del x,y
        gc.collect()
        models = {}
        for name in names:
            config = CONFIGS[name].copy(); rounds = config.pop('rounds')
            params = dict(**config, seed=SEED, data_random_seed=SEED, feature_fraction_seed=SEED,
                          bagging_seed=SEED, deterministic=True, force_col_wise=True, max_bin=63,
                          feature_pre_filter=False, num_threads=args.threads, min_data_in_leaf=200,
                          feature_fraction=.85, verbosity=-1)
            print(f'  Fitting {name} ({rounds} trees)', flush=True)
            model = lgb.train(params, dataset, num_boost_round=rounds)
            model.save_model(str(folder/f'{name}.txt'))
            pd.DataFrame({'feature':MODEL_FEATURES,'gain':model.feature_importance(importance_type='gain'),
                          'split':model.feature_importance(importance_type='split')}).sort_values('gain',ascending=False).to_csv(folder/f'{name}_importance.csv',index=False)
            models[name] = model
        del dataset
        gc.collect()
        for name, model in models.items():
            print(f'  Recursive 28-day forecasts: {name}', flush=True)
            predictions[name] = forecast(conn, model, history, encoders, cutoff, max(args.batch_size,1000), args.threads)
    return predictions, first_day


def run_fold(conn, cutoff, label, all_history, metadata, ids, hierarchy, dollars, names, args, root):
    history = np.ascontiguousarray(all_history[:, :cutoff])
    preds, first_day = fit_predict(conn, cutoff, history, metadata, names, args, root/label)
    preds.update(make_baselines(history))
    actual = np.ascontiguousarray(all_history[:,cutoff:cutoff+HORIZON])
    rows,_ = evaluate_fold(history, actual, preds, hierarchy, dollars[cutoff])
    metrics = [dict(fold=label,cutoff=cutoff,**r) for r in rows]
    segments = [dict(fold=label,cutoff=cutoff,**r) for r in extra_metrics(actual,preds,metadata)]
    np.savez_compressed(root/f'{label}.npz', series_id=ids,forecast_day=np.arange(cutoff+1,cutoff+29,dtype=np.int16),actual=actual,dollar_sales_28=dollars[cutoff],**preds)
    write_csv(root/label/'metrics.csv', metrics)
    write_csv(root/label/'segment_metrics.csv', segments)
    print(pd.DataFrame(metrics).query("level == 'overall'")[['model','wrmsse','mae','rmse','bias']].to_string(index=False),flush=True)
    return metrics, segments, first_day


def plot_results(rows, table, root):
    fig,ax=plt.subplots(figsize=(10,5)); ax.barh(table.model,table.mean_wrmsse,xerr=table.std_wrmsse.fillna(0)); ax.invert_yaxis(); ax.set_xlabel('WRMSSE (lower is better)'); ax.set_title('Four-fold model comparison'); fig.tight_layout(); fig.savefig(root/'model_comparison.png',dpi=160); plt.close(fig)
    frame=pd.DataFrame(rows).query("level == 'overall'")
    fig,ax=plt.subplots(figsize=(10,5))
    for name,g in frame.groupby('model'):
        ax.plot(g.cutoff,g.wrmsse,marker='o',label=name)
    ax.set_xticks(list(BACKTEST_CUTOFFS)); ax.set_xlabel('Training cutoff'); ax.set_ylabel('WRMSSE'); ax.legend(); fig.tight_layout(); fig.savefig(root/'model_by_fold.png',dpi=160); plt.close(fig)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--train-days',type=int,default=180,help='Recent label days, 0 for expanding full training')
    p.add_argument('--batch-size',type=int,default=200)
    p.add_argument('--threads',type=int,default=4)
    args=p.parse_args()
    if args.train_days < 0 or args.batch_size < 1 or args.threads < 1:
        p.error('Invalid training settings')
    started=time.perf_counter(); run_id=str(uuid.uuid4())
    base=PROJECT_ROOT/'artifacts'/'lightgbm'; base.mkdir(parents=True,exist_ok=True)
    name=datetime.now(timezone.utc).strftime('run_%Y%m%dT%H%M%SZ_')+run_id[:8]
    root=base/(name+'.partial'); root.mkdir()
    engine=get_engine(); metrics=[]; segments=[]; windows={}
    try:
        with engine.connect().execution_options(isolation_level='REPEATABLE READ') as conn, conn.begin():
            conn.execute(text('SET TRANSACTION READ ONLY'))
            audit=conn.execute(text('select run_id::text, sales_rows, source_sales_units, loaded_sales_units from raw.load_audit order by completed_at desc limit 1')).mappings().one()
            if audit['sales_rows'] != 59181090 or audit['source_sales_units'] != audit['loaded_sales_units']:
                raise ValueError('Ingestion audit failed')
            baseline, baseline_id=find_baseline(audit['run_id'])
            ids,meta,h=read_history(conn,HOLDOUT_CUTOFF)
            write_csv(root/'series.csv',meta)
            hierarchy=make_hierarchy(meta)
            dollars=read_price_weights(conn,h,BACKTEST_CUTOFFS)
            for i,cutoff in enumerate(BACKTEST_CUTOFFS,1):
                label=f'fold_{i}'
                rows,seg,first=run_fold(conn,cutoff,label,h,meta,ids,hierarchy,dollars,list(CONFIGS),args,root)
                metrics.extend(rows); segments.extend(seg); windows[label]=[first,cutoff]
            table=summary(metrics)
            ref=pd.read_csv(baseline/'summary.csv').set_index('model')
            reproduced=table.set_index('model').loc[ref.index,'mean_wrmsse']
            if not np.allclose(reproduced,ref.mean_wrmsse,rtol=1e-8,atol=1e-8):
                raise RuntimeError('Baseline scores do not reproduce the matching reference run')
            table.to_csv(root/'summary.csv',index=False); write_csv(root/'metrics.csv',metrics); write_csv(root/'segment_metrics.csv',segments)
            plot_results(metrics,table,root)
            winner=str(table[table.model.isin(CONFIGS)].iloc[0].model)
            best=str(table.iloc[0].model)
            selection={'selected_lightgbm':winner,'selected_overall':best,'metric':'mean_wrmsse',
                       'baseline_run_id':baseline_id,'train_days':args.train_days,'configs':CONFIGS,
                       'backtest_cutoffs':list(BACKTEST_CUTOFFS),'holdout_cutoff':HOLDOUT_CUTOFF}
            (root/'selection.json').write_text(json.dumps(selection,indent=2),encoding='utf-8')
            print('\nLOCKED MODEL SELECTION (before holdout):',selection,flush=True)
            print(table.to_string(index=False),flush=True)
            del h,dollars; gc.collect()
            # Only now read final holdout observations; only pre-origin history goes to fit/predict.
            ids2,meta2,h=read_history(conn,HOLDOUT_CUTOFF+HORIZON)
            if not np.array_equal(ids,ids2) or meta!=meta2:
                raise RuntimeError('Series alignment changed')
            dollars=read_price_weights(conn,h,(HOLDOUT_CUTOFF,))
            rows,seg,first=run_fold(conn,HOLDOUT_CUTOFF,'holdout',h,meta,ids,hierarchy,dollars,[winner],args,root)
            windows['holdout']=[first,HOLDOUT_CUTOFF]
            write_csv(root/'holdout_metrics.csv',rows); write_csv(root/'holdout_segment_metrics.csv',seg)
            summary(rows).to_csv(root/'holdout_summary.csv',index=False)
    finally:
        engine.dispose()
    manifest={**selection,'run_id':run_id,'input_ingestion_run_id':audit['run_id'],'git_sha':git_revision(),
              'feature_version':'m5-sql-v1','metric_policy':'m5-style-v1 (strict and adjusted separately)',
              'training_windows':windows,'series_count':len(ids),'hierarchy_count':sum(len(l.keys) for l in hierarchy),
              'horizon':HORIZON,'seed':SEED,'threads':args.threads,'batch_size':args.batch_size,
              'python':platform.python_version(),'lightgbm':lgb.__version__,'numpy':np.__version__,
              'feature_names':MODEL_FEATURES,'forecast_batch_size':max(args.batch_size,1000),
              'common_training_params':{'max_bin':63,'min_data_in_leaf':200,'feature_fraction':.85,'deterministic':True,'force_col_wise':True,'feature_pre_filter':False},
              'holdout_scored':True,'duration_seconds':time.perf_counter()-started,
              'completed_at_utc':datetime.now(timezone.utc).isoformat()}
    (root/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    destination=base/name; root.rename(destination)
    print('\nPHASE 7 LIGHTGBM BACKTEST AND HOLDOUT COMPLETED SUCCESSFULLY')
    print('Results:',destination)


if __name__=='__main__':
    main()
