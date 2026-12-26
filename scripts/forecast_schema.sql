CREATE SCHEMA IF NOT EXISTS ml;
CREATE TABLE IF NOT EXISTS ml.forecast_experiment (
    experiment_id uuid PRIMARY KEY,
    baseline_artifact_id uuid NOT NULL,
    ingestion_run_id uuid NOT NULL REFERENCES raw.load_audit(run_id),
    artifact_path text NOT NULL,
    artifact_sha256 text NOT NULL,
    manifest jsonb NOT NULL,
    baseline_manifest jsonb NOT NULL,
    persisted_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE IF NOT EXISTS ml.forecast_run (
    run_id uuid PRIMARY KEY,
    experiment_id uuid NOT NULL REFERENCES ml.forecast_experiment(experiment_id),
    source_artifact_id uuid NOT NULL,
    model_name text NOT NULL,
    model_version text NOT NULL,
    feature_version text NOT NULL,
    git_sha text,
    fold text NOT NULL,
    scope text NOT NULL CHECK (scope IN ('backtest','holdout')),
    cutoff_day smallint NOT NULL,
    training_cutoff date NOT NULL,
    train_start_day smallint NOT NULL,
    horizon smallint NOT NULL CHECK (horizon = 28),
    parameters jsonb NOT NULL,
    created_at timestamptz NOT NULL,
    UNIQUE (experiment_id, model_name, fold),
    CHECK (train_start_day BETWEEN 1 AND cutoff_day),
    CHECK (cutoff_day BETWEEN 1 AND 1913)
);
CREATE TABLE IF NOT EXISTS ml.forecast_prediction (
    run_id uuid NOT NULL REFERENCES ml.forecast_run(run_id),
    series_id integer NOT NULL CHECK (series_id BETWEEN 1 AND 30490),
    forecast_day smallint NOT NULL CHECK (forecast_day BETWEEN 1 AND 1941),
    actual_units integer NOT NULL CHECK (actual_units >= 0),
    predicted_units double precision NOT NULL CHECK (predicted_units >= 0 AND predicted_units < 'Infinity'::double precision),
    PRIMARY KEY (run_id, series_id, forecast_day)
);
CREATE TABLE IF NOT EXISTS ml.forecast_metric (
    run_id uuid NOT NULL REFERENCES ml.forecast_run(run_id),
    segment_type text NOT NULL,
    segment text NOT NULL,
    metric_name text NOT NULL,
    metric_value double precision,
    PRIMARY KEY (run_id, segment_type, segment, metric_name),
    CHECK (metric_value IS NULL OR (metric_value > '-Infinity'::double precision AND metric_value < 'Infinity'::double precision))
);
