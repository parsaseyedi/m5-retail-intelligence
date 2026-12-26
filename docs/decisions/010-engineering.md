# Engineering and reproducibility

- `compose.yaml` remains the original PostgreSQL stack. `compose.stack.yaml` adds an app on localhost:8502 and an on-demand pipeline container (`--profile tools`). No database volume is replaced.
- `compose.ci.yaml` starts an independent fixture PostgreSQL service without a published port or persistent data volume. Synthetic data: 2 series, 112 observed days, 140 calendar days; two synthetic 28-day runs. Scores that require the full M5 hierarchy are deliberately NULL.
- CI builds all dbt models and runs generic SQL tests and the synthetic window test. Five hard-coded full-M5 cardinality tests are excluded only in fixture CI; corresponding fixture integration checks and the complete local dbt suite cover the two environments separately.
- Ruff gates syntax and critical undefined-name errors (E9,F63,F7,F82); comprehensive style cleanup is deferred rather than silently rewriting working source.
- Local verification runs all existing dbt tests, all five Streamlit page smoke tests, and three measured EXPLAIN (ANALYZE, BUFFERS) plans. It does not retrain or reload M5. No speculative indexes are added; inspect the measured plans first.
- `requirements.linux.lock.txt` is generated from the built Linux image. Windows and Linux resolution are recorded independently. Docker base tags and apt packages are not digest pinned.
- Existing experiment git SHA values remain unchanged if the original training was not committed. Do not retroactively label old models as having been trained from a later commit.

## Commands

Run from the repository root with the local virtual environment active.

```powershell
python scripts/verify_production.py
docker compose -f compose.yaml -f compose.stack.yaml up -d --build --wait app
docker compose -f compose.yaml -f compose.stack.yaml --profile tools run --rm pipeline python scripts/check_connection.py
```

App: http://localhost:8502. Stop only the app with `docker compose -f compose.yaml -f compose.stack.yaml stop app`. Never use `down -v` on the real stack. The fixture CI container is not a demo dataset for the full dashboard.
