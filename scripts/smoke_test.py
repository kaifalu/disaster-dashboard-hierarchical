#!/usr/bin/env python3
"""Run a fast, read-only production-data smoke test."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dashboard.config import ALL, DEFAULT_MAP_METRIC, DEFAULT_METRICS, GEOGRAPHY_LEVELS
from dashboard.core import build_aggregate_package, filter_finance, make_map_figure, make_timeline_figure
from dashboard.data_store import DATA


def main() -> None:
    selections = {
        "Year": ALL,
        "Disaster Type": ALL,
        "Grantee": ALL,
        "Project Title": ALL,
        "Activity Responsible Org": ALL,
        "Activity Type": ALL,
        "Activity Title": ALL,
    }
    assert len(DATA.finance) == int(DATA.metadata["dashboard_finance_rows"])
    results: dict[str, dict[str, object]] = {}
    for geography_level in GEOGRAPHY_LEVELS:
        filtered = filter_finance(selections, False, geography_level, ALL)
        map_figure = make_map_figure(filtered, geography_level, DEFAULT_MAP_METRIC, "Smoke")
        timeline = make_timeline_figure(filtered, DEFAULT_METRICS, "Quarterly", "Smoke")
        assert filtered.pre_geography_records > 0
        assert len(map_figure.data) > 0
        assert len(timeline.data) > 0
        results[geography_level] = {
            "pre_geography_records": filtered.pre_geography_records,
            "mapped_records": filtered.mapped_records,
            "mapping_coverage": round(filtered.mapping_coverage, 6),
            "map_traces": len(map_figure.data),
            "timeline_traces": len(timeline.data),
        }

    export_path = Path(
        build_aggregate_package(
            selections,
            DEFAULT_METRICS,
            False,
            next(iter(GEOGRAPHY_LEVELS)),
            ALL,
            DEFAULT_MAP_METRIC,
            "Quarterly",
            "Smoke Test",
        )
    )
    assert export_path.exists() and export_path.stat().st_size > 0
    print(json.dumps({"status": "ok", "geographies": results, "sample_export": str(export_path)}, indent=2))


if __name__ == "__main__":
    main()
