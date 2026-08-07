#!/usr/bin/env python3
"""Verify that all files required by the deployed application are present."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
REQUIRED = [
    "app.py",
    "dashboard/config.py",
    "dashboard/core.py",
    "dashboard/data_store.py",
    "data/processed/finance_processed.csv.gz",
    "data/processed/runtime_narratives.sqlite",
    "data/processed/metadata.json",
    "data/processed/state.geojson",
    "data/processed/county.geojson",
    "data/processed/urban_area.geojson",
    "requirements.txt",
    "Dockerfile",
    "render.yaml",
]


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def main() -> None:
    missing = [item for item in REQUIRED if not (ROOT / item).exists()]
    if missing:
        raise SystemExit("Missing required files:\n" + "\n".join(missing))
    metadata = json.loads((ROOT / "data/processed/metadata.json").read_text(encoding="utf-8"))
    report = {
        "status": "ok",
        "dashboard_finance_rows": metadata["dashboard_finance_rows"],
        "required_files": {item: digest(ROOT / item) for item in REQUIRED},
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
