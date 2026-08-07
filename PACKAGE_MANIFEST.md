# Package manifest

## Application

- `app.py` — two-panel Gradio interface and Render-compatible server launch.
- `dashboard/core.py` — filtering, geographic aggregation, maps, plots, KPIs,
  narrative display, and aggregate/figure downloads.
- `dashboard/data_store.py` — optimized runtime loading and compressed SQLite
  narrative retrieval.
- `dashboard/geography_matcher.py` — auditable state-constrained county,
  city/place, and urban-area matching.
- `dashboard/config.py` — field names, metrics, labels, and defaults.

## Runtime data

- `data/processed/finance_processed.csv.gz`
- `data/processed/runtime_narratives.sqlite`
- `data/processed/metadata.json`
- `data/processed/state.geojson`
- `data/processed/county.geojson`
- `data/processed/urban_area.geojson`

## Reproducibility and QA

- `scripts/prepare_data.py`
- `data/processed/activity_geography_crosswalk.csv.gz`
- `data/processed/geography_match_review.csv.gz`
- `data/processed/unmatched_activity_geographies.csv.gz`
- `data/processed/city_matches_requiring_review.csv`
- `data/processed/geography_coverage_summary.csv`
- `data/processed/geography_match_method_summary.csv`
- `data/processed/data_dictionary.csv`
- `data/processed/preparation_log.txt`
- `data/processed/build_stdout.json`

## Validation

- `scripts/check_package.py`
- `scripts/smoke_test.py`
- `tests/`

## Deployment

- `Dockerfile`
- `render.yaml`
- `render-paid-always-on.yaml`
- `requirements.txt`
- `requirements-preprocess.txt`
- `.python-version`
- `.env.example`
- `run_local.sh` and `run_local.bat`

## Documentation

- `README.md`
- `DEPLOYMENT_GUIDE.md`
- `DATA_METHODS.md`
- `USER_GUIDE.md`
- `docs/Disaster_Dashboard_Reproduction_and_Deployment_Guide.docx`
- `NOTICE.md`, `LICENSE`, and `CHANGELOG.md`

The complete reproduction ZIP additionally contains all supplied source inputs
under `data/raw/` and the original dashboard materials under `reference/`.
