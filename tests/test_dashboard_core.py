from __future__ import annotations

import zipfile
from pathlib import Path

from dashboard.config import ALL, DEFAULT_MAP_METRIC, DEFAULT_METRICS, GEOGRAPHY_LEVELS
from dashboard.core import (
    build_aggregate_package,
    filter_finance,
    make_map_figure,
    make_timeline_figure,
)
from dashboard.data_store import DATA

SELECTIONS = {
    "Year": ALL,
    "Disaster Type": ALL,
    "Grantee": ALL,
    "Project Title": ALL,
    "Activity Responsible Org": ALL,
    "Activity Type": ALL,
    "Activity Title": ALL,
}

EXPECTED_MAPPED = {
    "State (direct assignment)": 128_382,
    "County / county-equivalent (enhanced match)": 84_324,
    "City / populated place (matched point)": 48_006,
    "2010 Census urban area (secondary match)": 38_121,
}


def test_all_geography_views_render() -> None:
    for geography_level in GEOGRAPHY_LEVELS:
        result = filter_finance(SELECTIONS, False, geography_level, ALL)
        assert result.pre_geography_records == 128_382
        assert result.mapped_records == EXPECTED_MAPPED[geography_level]
        assert len(make_map_figure(result, geography_level, DEFAULT_MAP_METRIC, "Test").data) >= 1
        assert len(make_timeline_figure(result, DEFAULT_METRICS, "Quarterly", "Test").data) == 3


def test_narrative_only_filter_uses_exact_linked_rows() -> None:
    level = next(iter(GEOGRAPHY_LEVELS))
    result = filter_finance(SELECTIONS, True, level, ALL)
    assert result.pre_geography_records == DATA.metadata["finance_rows_with_narrative"]
    assert result.data["has_narrative"].all()


def test_aggregate_export_contains_only_summary_products() -> None:
    level = next(iter(GEOGRAPHY_LEVELS))
    path = Path(
        build_aggregate_package(
            SELECTIONS,
            DEFAULT_METRICS,
            False,
            level,
            ALL,
            DEFAULT_MAP_METRIC,
            "Quarterly",
            "Pytest",
        )
    )
    assert path.exists() and path.stat().st_size > 0
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
    assert names == {
        "README.txt",
        "aggregate_by_geography.csv",
        "aggregate_by_quarter_and_geography.csv",
        "filter_context.json",
        "geography_match_summary.csv",
    }
    assert not any("narrative" in name.lower() for name in names)
    assert not any("raw" in name.lower() for name in names)
