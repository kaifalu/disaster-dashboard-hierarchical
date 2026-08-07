# Final validation report

Validation date: 7 August 2026

## Automated checks

- `python scripts/check_package.py` — passed; all production runtime files were
  present and hashed.
- `python scripts/smoke_test.py` — passed for state, enhanced county,
  city/place point, and 2010 Census urban-area views; each generated a map,
  timeline, and aggregate ZIP.
- `python -m pytest -q` — 9 tests passed.
- Python byte-code compilation completed for the application, dashboard
  modules, scripts, and tests.

## Runtime observations

- State view: 128,382 mapped finance rows (100.00%).
- Enhanced county/county-equivalent view: 84,324 rows (65.68%).
- City/place point view: 48,006 rows (37.39%).
- 2010 Census urban-area view: 38,121 rows (29.69%).
- Local Gradio HTTP/API testing returned the application root successfully and
  produced KPIs, interactive map and timeline objects, and linked narratives.

## Deployment qualification

The repository contains a Dockerfile and Render Blueprint, binds to `0.0.0.0`,
reads the host-provided `PORT`, and defines a root health check. The Docker CLI
was not available in the build environment, so the final Docker image itself
was not built here. Render deployment also requires an authenticated repository
and Render account; no public endpoint is fabricated in this package.
