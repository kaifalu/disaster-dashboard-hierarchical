# Changelog

## Version 2.0 — 2026-08-07

- Added state, enhanced county/county-equivalent, matched city/place point, and
  2010 Census urban-area geography.
- Integrated the supplied U.S. cities file with state-constrained, auditable
  locality matching and primary-county inference.
- Increased county row coverage to 65.68% and city/place row coverage to 37.39%.
- Added match source, method, score, confidence, ambiguity, and QA review files.
- Preserved two independent comparison panels and seven hierarchical filters.
- Added exact-key narrative filtering and a linked narrative table.
- Added aggregate ZIP export and interactive HTML map/plot export.
- Added Docker, Render Blueprint, local launch scripts, tests, and deployment docs.
- Reduced runtime memory with categorical dimensions and SQLite narrative lookup.
