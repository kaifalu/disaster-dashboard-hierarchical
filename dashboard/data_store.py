from __future__ import annotations

import json
import sqlite3
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

import pandas as pd

from .config import (
    COUNTY_GEOJSON_FILE,
    FINANCE_FILE,
    METADATA_FILE,
    NARRATIVE_SQLITE_FILE,
    STATE_GEOJSON_FILE,
    URBAN_AREA_GEOJSON_FILE,
)

ID_DTYPES = {
    "state_fips": "string",
    "county_geoid": "string",
    "city_county_geoid": "string",
    "city_id": "string",
    "ua_geoid": "string",
    "narrative_id": "Int64",
    "quarter_order": "Int64",
}


@dataclass(frozen=True)
class DashboardData:
    finance: pd.DataFrame
    metadata: dict[str, Any]
    geojson: dict[str, dict[str, Any]]
    feature_lookup: dict[str, dict[str, dict[str, Any]]]
    narrative_db: Path

    def fetch_narratives(self, narrative_ids: Iterable[int]) -> pd.DataFrame:
        ids = [int(value) for value in narrative_ids]
        columns = [
            "narrative_id",
            "quarter_order",
            "QPR Report Quarter",
            "Grantee",
            "Activity Title",
            "Activity Type",
            "narrative_text",
        ]
        if not ids:
            return pd.DataFrame(columns=columns)
        placeholders = ",".join("?" for _ in ids)
        query = (
            "SELECT narrative_id, quarter_order, `QPR Report Quarter`, Grantee, "
            "`Activity Title`, `Activity Type`, narrative_text_zlib "
            f"FROM narratives WHERE narrative_id IN ({placeholders}) "
            "ORDER BY quarter_order DESC, narrative_id DESC"
        )
        with sqlite3.connect(self.narrative_db) as connection:
            frame = pd.read_sql_query(query, connection, params=ids)
        frame["narrative_text"] = frame.pop("narrative_text_zlib").map(
            lambda value: zlib.decompress(bytes(value)).decode("utf-8")
        )
        return frame[columns]


def _load_geojson(path: Path) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    lookup = {str(feature["properties"]["id"]): feature for feature in data["features"]}
    return data, lookup


def _as_nullable_boolean(series: pd.Series) -> pd.Series:
    normalized = series.astype("string").str.strip().str.lower()
    return normalized.map({"true": True, "false": False, "1": True, "0": False}).astype("boolean")


def load_dashboard_data() -> DashboardData:
    required = [
        FINANCE_FILE,
        NARRATIVE_SQLITE_FILE,
        METADATA_FILE,
        STATE_GEOJSON_FILE,
        COUNTY_GEOJSON_FILE,
        URBAN_AREA_GEOJSON_FILE,
    ]
    missing = [path for path in required if not path.exists()]
    if missing:
        formatted = "\n".join(f"- {path}" for path in missing)
        raise FileNotFoundError(
            "Processed dashboard files are missing. Run scripts/prepare_data.py first:\n" + formatted
        )

    finance = pd.read_csv(FINANCE_FILE, dtype=ID_DTYPES, low_memory=False)
    finance["has_narrative"] = _as_nullable_boolean(finance["has_narrative"]).fillna(False).astype(bool)
    finance["narrative_count"] = (
        pd.to_numeric(finance["narrative_count"], errors="coerce").fillna(0).astype("int64")
    )
    finance["quarter_order"] = pd.to_numeric(finance["quarter_order"], errors="coerce").astype("Int64")
    for column in ["city_incorporated", "city_match_ambiguous"]:
        if column in finance:
            finance[column] = _as_nullable_boolean(finance[column])

    for column, width in [
        ("state_fips", 2),
        ("county_geoid", 5),
        ("city_county_geoid", 5),
        ("ua_geoid", 5),
    ]:
        if column in finance:
            finance[column] = finance[column].astype("string").str.zfill(width)

    # All text dimensions are repetitive at this analytical scale. Categories
    # reduce runtime memory from roughly 200 MB to around 25 MB and make the
    # application practical on entry-level Render instances.
    for column in finance.select_dtypes(include=["object", "string"]).columns:
        finance[column] = finance[column].astype("category")

    metadata = json.loads(METADATA_FILE.read_text(encoding="utf-8"))
    geojson: dict[str, dict[str, Any]] = {}
    feature_lookup: dict[str, dict[str, dict[str, Any]]] = {}
    for key, path in {
        "state": STATE_GEOJSON_FILE,
        "county": COUNTY_GEOJSON_FILE,
        "urban_area": URBAN_AREA_GEOJSON_FILE,
    }.items():
        collection, lookup = _load_geojson(path)
        geojson[key] = collection
        feature_lookup[key] = lookup

    return DashboardData(
        finance=finance,
        metadata=metadata,
        geojson=geojson,
        feature_lookup=feature_lookup,
        narrative_db=NARRATIVE_SQLITE_FILE,
    )


DATA = load_dashboard_data()
