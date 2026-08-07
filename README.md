# Disaster Dashboard: Hierarchical Dropdowns & Narrative Filtering

Production-ready Gradio dashboard for comparing HUD disaster-recovery QPR
financial activity across two independent panels. Version 2 adds auditable
state, county/county-equivalent, city/place, and urban-area geography; exact-key
narrative filtering; aggregate downloads; interactive figure downloads; and
Docker/Render deployment support.

## What is included

- Two side-by-side comparison panels.
- Seven linked filters: Year, Disaster Type, Grantee, Project, Activity
  Responsible Organization, Activity Type, and Activity Title.
- An exact Grant + Activity Number + QPR quarter narrative filter.
- State choropleth, enhanced county/county-equivalent choropleth, matched
  city/place point map, and 2010 Census urban-area choropleth.
- Quarterly or cumulative financial plots for five QPR dollar measures.
- Aggregate ZIP download generated from the active panel selection.
- Interactive Plotly HTML downloads for the map and funding plot.
- Match provenance, confidence, ambiguity, QA tables, and reproducibility logs.
- Dockerfile, Render Blueprint, local launch scripts, and smoke tests.

## Final analytical coverage

| Geography | Finance rows mapped | Row coverage | Activities mapped | Activity coverage |
|---|---:|---:|---:|---:|
| State, direct | 128,382 | 100.00% | 16,150 | 100.00% |
| County/county-equivalent, enhanced | 84,324 | 65.68% | 10,485 | 64.92% |
| City/populated place, matched point | 48,006 | 37.39% | 6,375 | 39.47% |
| 2010 Census urban area, secondary | 38,121 | 29.69% | 5,062 | 31.34% |

The enhanced county result combines 31.12% direct county-text row coverage and
34.56% city-derived primary-county row coverage. The latter is clearly marked
as inferred. City/place symbols are coordinates from the supplied city file,
not municipal boundary polygons.

## Run locally

Python 3.11 is recommended.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

Open `http://127.0.0.1:7860` in a browser. Windows users may instead run
`run_local.bat`; macOS/Linux users may run `./run_local.sh`.

## Run with Docker

```bash
docker build -t disaster-dashboard:latest .
docker run --rm -p 7860:10000 -e PORT=10000 disaster-dashboard:latest
```

Then open `http://127.0.0.1:7860`.

## Deploy on Render

The repository root contains a Dockerfile and `render.yaml`. After this folder
is pushed to a GitHub, GitLab, or Bitbucket repository:

1. Sign in to Render and create a **Blueprint** or **Web Service** from the repo.
2. Approve the service described in `render.yaml`.
3. Wait for the Docker build and health check to complete.
4. Render assigns a public HTTPS address based on the service name, normally in
   the form `https://<service-name>.onrender.com`.

The default Blueprint selects a free instance. Free services can idle after a
period without traffic and take time to wake. To request an always-on paid
Starter service, replace `render.yaml` with `render-paid-always-on.yaml` before
creating the Blueprint.

A live public URL cannot be created by the files alone: the final service must
be authorized within the owner's Git provider and Render account. See
`DEPLOYMENT_GUIDE.md` for exact steps.

## Runtime data files

The deployed app requires only:

- `finance_processed.csv.gz`
- `runtime_narratives.sqlite`
- `metadata.json`
- `state.geojson`
- `county.geojson`
- `urban_area.geojson`

Other processed files document reproducibility and matching QA but are not
loaded by the production server.

## Rebuild the processed data

Install preprocessing dependencies:

```bash
python -m pip install -r requirements-preprocess.txt
```

Then run:

```bash
python scripts/prepare_data.py \
  --financial "data/raw/F31 - QPR - Fin Data by Project, Activity and Quarter_20250214.csv" \
  --narrative-part1 "data/raw/A32 - QPR - Activity Progress Narratives20250214part1.csv" \
  --narrative-part2 "data/raw/A32 -  QPR - Activity Progress Narratives20250214part2.csv" \
  --state-zip "data/raw/cb_2018_us_state_500k.zip" \
  --county-zip "data/raw/cb_2018_us_county_500k.zip" \
  --urban-area-zip "data/raw/cb_2018_us_ua10_500k.zip" \
  --cities-csv "data/raw/uscities.csv" \
  --output-dir "data/processed"
```

The complete reproduction package contains the raw inputs under `data/raw/`.

## Test the package

The runtime checks require only `requirements.txt`. The full test suite also
imports preprocessing utilities and therefore requires
`requirements-preprocess.txt`.

```bash
python scripts/check_package.py
python scripts/smoke_test.py
python -m pip install -r requirements-preprocess.txt
python -m pytest -q
```

## Geographic interpretation

State is directly assigned from `Grantee State`. County matching first detects
explicit county/county-equivalent names within the state. When no direct county
is present, the primary county from a conservatively matched city/place may be
used. Every inferred record carries the basis, source field, method, score, and
confidence. A city-derived primary county can be approximate for a place that
spans multiple counties.

The uploaded `cb_2018_us_ua10_500k` layer is a 2010 Census **urban area** layer,
not a city-limit layer. The dashboard retains it under its correct name and
uses the supplied U.S. cities data for actual city/place point locations.

## Downloads and privacy

The aggregate ZIP contains summaries, active filter context, match-method
counts, and methodology notes. It does not include raw financial rows or raw
narrative text. Interactive HTML downloads are self-contained Plotly figures.
Runtime export files are temporary and may disappear when a cloud service
restarts; users should download them immediately.

## Attribution and license

The code is released under the MIT License. City/place coordinates and primary
county attributes are derived from the user-supplied SimpleMaps U.S. Cities
file; visible SimpleMaps attribution is included in the application. See
`NOTICE.md` and the license accompanying the source data.
