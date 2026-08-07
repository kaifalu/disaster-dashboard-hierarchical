from __future__ import annotations

import pandas as pd

from dashboard.data_store import DATA


def _as_text(series: pd.Series) -> pd.Series:
    return series.astype("string")


def test_metadata_and_runtime_rows_are_consistent() -> None:
    assert len(DATA.finance) == DATA.metadata["dashboard_finance_rows"] == 128_382
    assert DATA.metadata["unique_activities"] == 16_150
    assert round(float(DATA.finance["has_narrative"].mean() * 100), 2) == 74.41


def test_known_high_precision_city_and_county_match() -> None:
    rows = DATA.finance[
        _as_text(DATA.finance["Activity Responsible Org"]).eq("City of Wewahitchka")
    ]
    assert not rows.empty
    assert set(_as_text(rows["city_name"]).dropna()) == {"Wewahitchka"}
    assert set(_as_text(rows["county_name"]).dropna()) == {"Gulf"}
    assert set(_as_text(rows["city_match_confidence"]).dropna()) == {"high"}


def test_explicit_county_conflict_blocks_false_city_match() -> None:
    rows = DATA.finance[
        _as_text(DATA.finance["Activity Responsible Org"]).eq(
            "Washington Township (Bergen County)"
        )
    ]
    assert not rows.empty
    assert set(_as_text(rows["county_name"]).dropna()) == {"Bergen"}
    assert rows["city_id"].isna().all()


def test_ambiguous_organization_words_do_not_become_places() -> None:
    for organization in [
        "Lincoln Hills Development Corp",
        "Brazos Valley Affordable Housing Corporation -BVAHC",
    ]:
        rows = DATA.finance[
            _as_text(DATA.finance["Activity Responsible Org"]).eq(organization)
        ]
        assert not rows.empty
        assert rows["city_id"].isna().all()
