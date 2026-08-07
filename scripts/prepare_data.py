#!/usr/bin/env python3
"""Prepare the complete disaster-dashboard analytical dataset.

Inputs are the three HUD QPR CSV files, Census cartographic-boundary archives,
and the user-supplied U.S. cities/place file. The script creates compressed
analytical tables, an indexed runtime narrative database, simplified GeoJSON,
an auditable activity-geography crosswalk, a data dictionary, and metadata.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
import tempfile
import zipfile
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import geopandas as gpd
import numpy as np
import pandas as pd

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from dashboard.geography_matcher import (  # noqa: E402
    STATE_DISPLAY_OVERRIDES,
    GeographyMatcher,
)

METRIC_COLUMNS = [
    "QPR Funds Obligated $",
    "QPR Fund Expended $",
    "QPR Grant Disbursed $",
    "QPR Activity Program Income Disbursed $",
    "QPR Activity Program Income Received $",
]

FINANCE_STRING_COLUMNS = [
    "Grant",
    "Appropriation",
    "Disaster Type",
    "Grantee",
    "Grantee State",
    "Project Number",
    "Project Title",
    "Activity Number",
    "Activity Title",
    "Activity Type",
    "Activity Responsible Org",
    "QPR Actual Begin Date",
    "QPR Actual Quarter",
]

NARRATIVE_STRING_COLUMNS = [
    "Grant",
    "Appropriation",
    "Grantee",
    "Grantee State",
    "Activity Number",
    "Activity Title",
    "Activity Type",
    "Activity Responsible Org",
    "QPR Report Period Begin Date",
    "QPR Report Quarter",
    "QPR Activity Narrative (Abr)",
]


def clean_string_series(series: pd.Series) -> pd.Series:
    return series.astype("string").str.strip().replace({"": pd.NA, "nan": pd.NA})


def parse_year(appropriation: Any) -> str | None:
    if appropriation is None or pd.isna(appropriation):
        return None
    value = str(appropriation).strip()
    return "2015-2018" if value == "MIT" else value.split(" ", 1)[0]


def parse_quarter_order(value: Any) -> int | None:
    if value is None or pd.isna(value):
        return None
    import re

    match = re.fullmatch(r"\s*(\d{4})\s+Q([1-4])\s*", str(value))
    if not match:
        return None
    return int(match.group(1)) * 4 + int(match.group(2))


def find_shapefile(directory: Path) -> Path:
    matches = list(directory.rglob("*.shp"))
    if len(matches) != 1:
        raise ValueError(f"Expected exactly one shapefile in {directory}; found {len(matches)}")
    return matches[0]


def extract_zip(source: Path, destination: Path) -> Path:
    destination.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(source) as archive:
        archive.extractall(destination)
    return find_shapefile(destination)


def round_coordinates(value: Any, digits: int = 5) -> Any:
    if isinstance(value, float):
        return round(value, digits)
    if isinstance(value, list):
        return [round_coordinates(item, digits) for item in value]
    return value


def write_geojson(
    gdf: gpd.GeoDataFrame,
    output: Path,
    property_map: dict[str, str],
    id_property: str,
    name_property: str,
    tolerance: float,
) -> None:
    """Write a compact, valid, WGS84 GeoJSON with normalized id/name fields."""
    selected = gdf[[*property_map.keys(), "geometry"]].copy().to_crs(4326)
    selected["geometry"] = selected.geometry.make_valid().simplify(
        tolerance=tolerance, preserve_topology=True
    )
    raw = json.loads(selected.to_json(drop_id=True))
    for feature in raw["features"]:
        source_properties = feature["properties"]
        properties = {target: source_properties[source] for source, target in property_map.items()}
        properties["id"] = str(properties[id_property])
        properties["name"] = str(properties[name_property])
        feature["properties"] = properties
        feature["geometry"]["coordinates"] = round_coordinates(feature["geometry"]["coordinates"])
    output.write_text(json.dumps(raw, separators=(",", ":")), encoding="utf-8")


def join_unique_text(values: Iterable[Any]) -> str:
    cleaned: list[str] = []
    seen: set[str] = set()
    for value in values:
        if value is None or pd.isna(value):
            continue
        text = str(value).strip()
        if text and text not in seen:
            cleaned.append(text)
            seen.add(text)
    return "\n\n".join(cleaned)


def write_runtime_narratives(narratives: pd.DataFrame, output: Path) -> None:
    """Create a compressed SQLite lookup used by the production web service.

    Narrative text is zlib-compressed per record so the database stays below
    common Git-host single-file warning thresholds while retaining indexed,
    random-access lookups for the dashboard.
    """
    if output.exists():
        output.unlink()
    runtime_columns = [
        "narrative_id",
        "quarter_order",
        "QPR Report Quarter",
        "Grantee",
        "Activity Title",
        "Activity Type",
        "narrative_text",
    ]
    connection = sqlite3.connect(output)
    try:
        connection.execute("PRAGMA journal_mode=OFF")
        connection.execute("PRAGMA synchronous=OFF")
        connection.execute("PRAGMA temp_store=MEMORY")
        connection.execute(
            "CREATE TABLE narratives ("
            "narrative_id INTEGER PRIMARY KEY, "
            "quarter_order INTEGER, "
            "`QPR Report Quarter` TEXT, "
            "Grantee TEXT, "
            "`Activity Title` TEXT, "
            "`Activity Type` TEXT, "
            "narrative_text_zlib BLOB NOT NULL)"
        )
        batch: list[tuple[Any, ...]] = []
        for row in narratives[runtime_columns].itertuples(index=False, name=None):
            narrative_text = "" if row[-1] is None or pd.isna(row[-1]) else str(row[-1])
            batch.append(
                (
                    *row[:-1],
                    sqlite3.Binary(zlib.compress(narrative_text.encode("utf-8"), level=9)),
                )
            )
            if len(batch) >= 5_000:
                connection.executemany(
                    "INSERT INTO narratives VALUES (?, ?, ?, ?, ?, ?, ?)", batch
                )
                batch.clear()
        if batch:
            connection.executemany(
                "INSERT INTO narratives VALUES (?, ?, ?, ?, ?, ?, ?)", batch
            )
        connection.execute("CREATE INDEX idx_narrative_quarter ON narratives(quarter_order DESC)")
        connection.commit()
    finally:
        connection.close()
    with sqlite3.connect(output, isolation_level=None) as connection:
        connection.execute("VACUUM")
        connection.execute("PRAGMA optimize")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--financial", type=Path, required=True)
    parser.add_argument("--narrative-part1", type=Path, required=True)
    parser.add_argument("--narrative-part2", type=Path, required=True)
    parser.add_argument("--state-zip", type=Path, required=True)
    parser.add_argument("--county-zip", type=Path, required=True)
    parser.add_argument("--urban-area-zip", type=Path, required=True)
    parser.add_argument("--cities-csv", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    return parser


def main() -> None:
    args = build_parser().parse_args()
    output_dir: Path = args.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    inputs = {
        "financial": args.financial,
        "narrative_part1": args.narrative_part1,
        "narrative_part2": args.narrative_part2,
        "state_zip": args.state_zip,
        "county_zip": args.county_zip,
        "urban_area_zip": args.urban_area_zip,
        "cities_csv": args.cities_csv,
    }
    missing_inputs = [str(path) for path in inputs.values() if not path.exists()]
    if missing_inputs:
        raise FileNotFoundError("Missing input files:\n" + "\n".join(missing_inputs))

    with tempfile.TemporaryDirectory(prefix="disaster_dashboard_shapes_") as temporary:
        temporary_dir = Path(temporary)
        state_shp = extract_zip(args.state_zip, temporary_dir / "state")
        county_shp = extract_zip(args.county_zip, temporary_dir / "county")
        ua_shp = extract_zip(args.urban_area_zip, temporary_dir / "urban_area")
        states = gpd.read_file(state_shp)
        counties = gpd.read_file(county_shp)
        urban_areas = gpd.read_file(ua_shp)

    cities = pd.read_csv(
        args.cities_csv,
        dtype={"id": "string", "county_fips": "string", "state_id": "string"},
        low_memory=False,
    )
    matcher = GeographyMatcher(states, counties, cities, urban_areas)

    # ------------------------------ Finance ------------------------------
    finance_raw = pd.read_csv(args.financial, low_memory=False)
    source_finance_rows = len(finance_raw)
    for column in FINANCE_STRING_COLUMNS:
        if column in finance_raw:
            finance_raw[column] = clean_string_series(finance_raw[column])

    fips_to_state_name = {
        str(row.STATEFP): STATE_DISPLAY_OVERRIDES.get(str(row.NAME), str(row.NAME))
        for row in states.itertuples()
    }
    missing_state = finance_raw["Grantee State"].isna()
    grant_state_fips = finance_raw["Grant"].str.extract(r"-(\d{2})-\d{4}$", expand=False)
    finance_raw.loc[missing_state, "Grantee State"] = grant_state_fips[missing_state].map(
        fips_to_state_name
    )

    for column in METRIC_COLUMNS:
        finance_raw[column] = pd.to_numeric(finance_raw[column], errors="coerce").fillna(0.0)
    finance_raw["Year"] = finance_raw["Appropriation"].map(parse_year).astype("string")
    finance_raw["Disaster Abbr"] = finance_raw["Appropriation"].where(
        finance_raw["Appropriation"].eq("MIT"),
        finance_raw["Appropriation"].str.split(" ", n=1).str[1],
    ).astype("string")
    finance = finance_raw[finance_raw["QPR Actual Quarter"].notna()].copy()
    excluded_summary_rows = source_finance_rows - len(finance)
    finance["quarter_order"] = finance["QPR Actual Quarter"].map(parse_quarter_order).astype("Int64")
    if finance["quarter_order"].isna().any():
        invalid = finance.loc[finance["quarter_order"].isna(), "QPR Actual Quarter"].drop_duplicates().tolist()
        raise ValueError(f"Unrecognized QPR quarter values: {invalid}")

    # ----------------------------- Narratives ----------------------------
    narrative_frames: list[pd.DataFrame] = []
    for source in [args.narrative_part1, args.narrative_part2]:
        frame = pd.read_csv(source, low_memory=False)
        if "Unnamed: 9" in frame.columns and "QPR Report Quarter" not in frame.columns:
            frame = frame.rename(columns={"Unnamed: 9": "QPR Report Quarter"})
        narrative_frames.append(frame)
    narratives_raw = pd.concat(narrative_frames, ignore_index=True)
    source_narrative_rows = len(narratives_raw)
    for column in NARRATIVE_STRING_COLUMNS:
        narratives_raw[column] = clean_string_series(narratives_raw[column])
    narratives_raw = narratives_raw[narratives_raw["QPR Activity Narrative (Abr)"].notna()].copy()
    nonempty_narrative_rows = len(narratives_raw)

    narrative_keys = ["Grant", "Activity Number", "QPR Report Quarter"]
    narrative_context_columns = [
        "Appropriation",
        "Grantee",
        "Grantee State",
        "Activity Title",
        "Activity Type",
        "Activity Responsible Org",
    ]
    narrative_grouped = (
        narratives_raw.groupby(narrative_keys, dropna=False, sort=False)
        .agg(
            **{column: (column, "first") for column in narrative_context_columns},
            narrative_text=("QPR Activity Narrative (Abr)", join_unique_text),
            narrative_count=("QPR Activity Narrative (Abr)", "size"),
        )
        .reset_index()
    )
    narrative_grouped["quarter_order"] = narrative_grouped["QPR Report Quarter"].map(
        parse_quarter_order
    ).astype("Int64")
    narrative_grouped.insert(
        0, "narrative_id", np.arange(1, len(narrative_grouped) + 1, dtype=np.int64)
    )

    finance = finance.merge(
        narrative_grouped[
            ["narrative_id", "Grant", "Activity Number", "QPR Report Quarter", "narrative_count"]
        ],
        left_on=["Grant", "Activity Number", "QPR Actual Quarter"],
        right_on=["Grant", "Activity Number", "QPR Report Quarter"],
        how="left",
        validate="one_to_one",
    ).drop(columns=["QPR Report Quarter"])
    finance["has_narrative"] = finance["narrative_id"].notna()
    finance["narrative_id"] = finance["narrative_id"].astype("Int64")
    finance["narrative_count"] = finance["narrative_count"].fillna(0).astype("Int64")

    # ----------------------------- Geography -----------------------------
    activity_columns = [
        "Grant",
        "Grantee State",
        "Grantee",
        "Project Title",
        "Activity Number",
        "Activity Title",
        "Activity Type",
        "Activity Responsible Org",
    ]
    activities = (
        finance.sort_values("quarter_order")
        .drop_duplicates(["Grant", "Activity Number"])[activity_columns]
        .reset_index(drop=True)
    )
    matched = matcher.match_activities(activities)
    activity_geography = pd.concat([activities, matched.reset_index(drop=True)], axis=1)

    match_columns = [column for column in matched.columns if column not in {"state_fips", "state_abbr", "state_name"}]
    finance = finance.merge(
        activity_geography[["Grant", "Activity Number", *match_columns]],
        on=["Grant", "Activity Number"],
        how="left",
        validate="many_to_one",
    )

    state_lookup = {
        alias: {"state_fips": info[0], "state_abbr": info[1], "state_name": info[2]}
        for alias, info in matcher.state_by_name.items()
    }
    finance["state_fips"] = finance["Grantee State"].map(
        lambda value: state_lookup.get(str(value), {}).get("state_fips")
    ).astype("string")
    finance["state_abbr"] = finance["Grantee State"].map(
        lambda value: state_lookup.get(str(value), {}).get("state_abbr")
    ).astype("string")
    finance["state_name"] = finance["Grantee State"].map(
        lambda value: state_lookup.get(str(value), {}).get("state_name", value)
    ).astype("string")
    if finance["state_fips"].isna().any():
        missing_states = sorted(
            finance.loc[finance["state_fips"].isna(), "Grantee State"].dropna().unique()
        )
        raise ValueError(f"State mapping is incomplete: {missing_states}")

    for column, width in [("state_fips", 2), ("county_geoid", 5), ("city_county_geoid", 5), ("ua_geoid", 5)]:
        finance[column] = finance[column].astype("string").str.zfill(width)
        activity_geography[column] = activity_geography[column].astype("string").str.zfill(width)
    finance["city_id"] = finance["city_id"].astype("string")
    activity_geography["city_id"] = activity_geography["city_id"].astype("string")
    finance["county_display_name"] = np.where(
        finance["county_name"].notna(),
        finance["county_name"].astype("string") + ", " + finance["state_abbr"].astype("string"),
        pd.NA,
    )
    activity_geography["county_display_name"] = np.where(
        activity_geography["county_name"].notna(),
        activity_geography["county_name"].astype("string")
        + ", "
        + activity_geography["state_abbr"].astype("string"),
        pd.NA,
    )

    preferred_columns = [
        "Grant",
        "Appropriation",
        "Year",
        "Disaster Abbr",
        "Disaster Type",
        "Grantee",
        "Grantee State",
        "state_fips",
        "state_abbr",
        "state_name",
        "Project Number",
        "Project Title",
        "Activity Number",
        "Activity Title",
        "Activity Type",
        "Activity Responsible Org",
        "QPR Actual Begin Date",
        "QPR Actual Quarter",
        "quarter_order",
        *METRIC_COLUMNS,
        "has_narrative",
        "narrative_id",
        "narrative_count",
        "county_geoid",
        "county_name",
        "county_display_name",
        "county_match_source",
        "county_match_method",
        "county_match_confidence",
        "county_match_score",
        "county_match_basis",
        "city_id",
        "city_name",
        "city_display_name",
        "city_lat",
        "city_lng",
        "city_population",
        "city_incorporated",
        "city_county_geoid",
        "city_county_name",
        "city_match_source",
        "city_match_method",
        "city_match_confidence",
        "city_match_score",
        "city_match_alias",
        "city_match_evidence_sources",
        "city_match_ambiguous",
        "ua_geoid",
        "ua_name",
        "ua_match_source",
        "ua_match_method",
        "ua_match_confidence",
    ]
    finance = finance[preferred_columns].sort_values(
        ["quarter_order", "Grant", "Activity Number"]
    ).reset_index(drop=True)
    narrative_grouped = narrative_grouped.sort_values(
        ["quarter_order", "Grant", "Activity Number"]
    ).reset_index(drop=True)

    finance_path = output_dir / "finance_processed.csv.gz"
    narrative_path = output_dir / "narratives_processed.csv.gz"
    crosswalk_path = output_dir / "activity_geography_crosswalk.csv.gz"
    runtime_narrative_path = output_dir / "runtime_narratives.sqlite"
    finance.to_csv(finance_path, index=False, compression="gzip")
    narrative_grouped.to_csv(narrative_path, index=False, compression="gzip")
    activity_geography.to_csv(crosswalk_path, index=False, compression="gzip")
    write_runtime_narratives(narrative_grouped, runtime_narrative_path)

    # ----------------------- Geography QA / review files ------------------
    activity_usage = (
        finance.groupby(["Grant", "Activity Number"], dropna=False)
        .agg(
            finance_record_count=("QPR Actual Quarter", "size"),
            first_quarter_order=("quarter_order", "min"),
            last_quarter_order=("quarter_order", "max"),
        )
        .reset_index()
    )
    geography_review = activity_geography.merge(
        activity_usage,
        on=["Grant", "Activity Number"],
        how="left",
        validate="one_to_one",
    )
    review_columns = [
        *activity_columns,
        "state_abbr",
        "county_geoid",
        "county_display_name",
        "county_match_source",
        "county_match_method",
        "county_match_confidence",
        "county_match_basis",
        "city_id",
        "city_display_name",
        "city_match_source",
        "city_match_method",
        "city_match_confidence",
        "city_match_score",
        "city_match_alias",
        "city_match_ambiguous",
        "ua_geoid",
        "ua_name",
        "ua_match_method",
        "finance_record_count",
        "first_quarter_order",
        "last_quarter_order",
    ]
    geography_review[review_columns].to_csv(
        output_dir / "geography_match_review.csv.gz", index=False, compression="gzip"
    )
    geography_review.loc[
        geography_review["county_geoid"].isna() & geography_review["city_id"].isna(),
        review_columns,
    ].to_csv(
        output_dir / "unmatched_activity_geographies.csv.gz", index=False, compression="gzip"
    )
    geography_review.loc[
        geography_review["city_id"].notna()
        & (
            geography_review["city_match_confidence"].ne("high")
            | geography_review["city_match_ambiguous"].fillna(False)
        ),
        review_columns,
    ].to_csv(
        output_dir / "city_matches_requiring_review.csv", index=False
    )

    coverage_summary = pd.DataFrame(
        [
            {
                "geography_level": "State (direct)",
                "matched_finance_rows": int(finance["state_fips"].notna().sum()),
                "total_finance_rows": len(finance),
                "finance_row_coverage_pct": round(float(finance["state_fips"].notna().mean() * 100), 2),
                "matched_activities": int(activity_geography["state_fips"].notna().sum()),
                "total_activities": len(activity_geography),
                "activity_coverage_pct": round(float(activity_geography["state_fips"].notna().mean() * 100), 2),
            },
            {
                "geography_level": "County / county-equivalent (enhanced)",
                "matched_finance_rows": int(finance["county_geoid"].notna().sum()),
                "total_finance_rows": len(finance),
                "finance_row_coverage_pct": round(float(finance["county_geoid"].notna().mean() * 100), 2),
                "matched_activities": int(activity_geography["county_geoid"].notna().sum()),
                "total_activities": len(activity_geography),
                "activity_coverage_pct": round(float(activity_geography["county_geoid"].notna().mean() * 100), 2),
            },
            {
                "geography_level": "City / populated place (matched point)",
                "matched_finance_rows": int(finance["city_id"].notna().sum()),
                "total_finance_rows": len(finance),
                "finance_row_coverage_pct": round(float(finance["city_id"].notna().mean() * 100), 2),
                "matched_activities": int(activity_geography["city_id"].notna().sum()),
                "total_activities": len(activity_geography),
                "activity_coverage_pct": round(float(activity_geography["city_id"].notna().mean() * 100), 2),
            },
            {
                "geography_level": "2010 Census urban area (secondary)",
                "matched_finance_rows": int(finance["ua_geoid"].notna().sum()),
                "total_finance_rows": len(finance),
                "finance_row_coverage_pct": round(float(finance["ua_geoid"].notna().mean() * 100), 2),
                "matched_activities": int(activity_geography["ua_geoid"].notna().sum()),
                "total_activities": len(activity_geography),
                "activity_coverage_pct": round(float(activity_geography["ua_geoid"].notna().mean() * 100), 2),
            },
        ]
    )
    coverage_summary.to_csv(output_dir / "geography_coverage_summary.csv", index=False)

    method_frames: list[pd.DataFrame] = []
    for geography, method_column in [
        ("County", "county_match_method"),
        ("City / place", "city_match_method"),
        ("Urban area", "ua_match_method"),
    ]:
        activity_methods = (
            geography_review.dropna(subset=[method_column])
            .groupby(method_column, dropna=False)
            .agg(
                matched_activities=(method_column, "size"),
                matched_finance_rows=("finance_record_count", "sum"),
            )
            .reset_index()
            .rename(columns={method_column: "match_method"})
        )
        activity_methods.insert(0, "geography", geography)
        method_frames.append(activity_methods)
    pd.concat(method_frames, ignore_index=True).to_csv(
        output_dir / "geography_match_method_summary.csv", index=False
    )

    # ------------------------------ GeoJSON ------------------------------
    state_for_geojson = states.copy()
    state_for_geojson["display_name"] = state_for_geojson["NAME"].map(
        lambda value: STATE_DISPLAY_OVERRIDES.get(str(value), str(value))
    )
    write_geojson(
        state_for_geojson,
        output_dir / "state.geojson",
        property_map={
            "STATEFP": "state_fips",
            "STUSPS": "state_abbr",
            "display_name": "display_name",
        },
        id_property="state_fips",
        name_property="display_name",
        tolerance=0.01,
    )

    county_for_geojson = counties.merge(
        states[["STATEFP", "STUSPS"]], on="STATEFP", how="left"
    )
    county_for_geojson["display_name"] = (
        county_for_geojson["NAME"].astype(str) + ", " + county_for_geojson["STUSPS"].astype(str)
    )
    write_geojson(
        county_for_geojson,
        output_dir / "county.geojson",
        property_map={
            "GEOID": "county_geoid",
            "STATEFP": "state_fips",
            "STUSPS": "state_abbr",
            "display_name": "display_name",
        },
        id_property="county_geoid",
        name_property="display_name",
        tolerance=0.02,
    )

    urban_for_geojson = urban_areas.copy()
    urban_for_geojson["display_name"] = urban_for_geojson["NAME10"].astype(str)
    write_geojson(
        urban_for_geojson,
        output_dir / "urban_area.geojson",
        property_map={
            "GEOID10": "ua_geoid",
            "display_name": "display_name",
            "UATYP10": "ua_type",
        },
        id_property="ua_geoid",
        name_property="display_name",
        tolerance=0.02,
    )

    # -------------------------- Metadata / dictionary --------------------
    activity_count = len(activity_geography)
    direct_county_rows = finance["county_match_basis"].eq("direct-text")
    city_derived_county_rows = finance["county_match_basis"].eq("city-primary-county")
    direct_county_activities = activity_geography["county_match_basis"].eq("direct-text")
    city_derived_county_activities = activity_geography["county_match_basis"].eq(
        "city-primary-county"
    )

    metadata: dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_finance_rows": source_finance_rows,
        "dashboard_finance_rows": len(finance),
        "excluded_summary_rows_without_quarter": excluded_summary_rows,
        "source_narrative_rows": source_narrative_rows,
        "nonempty_narrative_rows": nonempty_narrative_rows,
        "collapsed_narrative_records": len(narrative_grouped),
        "finance_rows_with_narrative": int(finance["has_narrative"].sum()),
        "finance_narrative_coverage_pct": round(float(finance["has_narrative"].mean() * 100), 2),
        "source_city_place_rows": len(cities),
        "runtime_narrative_storage": "SQLite with per-record zlib-compressed UTF-8 narrative text",
        "runtime_narrative_db_bytes": runtime_narrative_path.stat().st_size,
        "state_mapping_coverage_pct": round(float(finance["state_fips"].notna().mean() * 100), 2),
        "county_direct_row_coverage_pct": round(float(direct_county_rows.mean() * 100), 2),
        "county_city_derived_row_coverage_pct": round(float(city_derived_county_rows.mean() * 100), 2),
        "county_enhanced_row_coverage_pct": round(float(finance["county_geoid"].notna().mean() * 100), 2),
        "city_matched_row_coverage_pct": round(float(finance["city_id"].notna().mean() * 100), 2),
        "urban_area_row_coverage_pct": round(float(finance["ua_geoid"].notna().mean() * 100), 2),
        "county_direct_activity_coverage_pct": round(float(direct_county_activities.mean() * 100), 2),
        "county_city_derived_activity_coverage_pct": round(float(city_derived_county_activities.mean() * 100), 2),
        "county_enhanced_activity_coverage_pct": round(
            float(activity_geography["county_geoid"].notna().mean() * 100), 2
        ),
        "city_matched_activity_coverage_pct": round(
            float(activity_geography["city_id"].notna().mean() * 100), 2
        ),
        "urban_area_activity_coverage_pct": round(
            float(activity_geography["ua_geoid"].notna().mean() * 100), 2
        ),
        "city_high_confidence_activity_matches": int(
            activity_geography["city_match_confidence"].eq("high").sum()
        ),
        "city_medium_confidence_activity_matches": int(
            activity_geography["city_match_confidence"].eq("medium").sum()
        ),
        "county_direct_activity_matches": int(direct_county_activities.sum()),
        "county_city_derived_activity_matches": int(city_derived_county_activities.sum()),
        "unique_grants": int(finance["Grant"].nunique()),
        "unique_grantees": int(finance["Grantee"].nunique()),
        "unique_projects": int(finance["Project Title"].nunique()),
        "unique_activities": int(activity_count),
        "quarter_min": str(finance.loc[finance["quarter_order"].idxmin(), "QPR Actual Quarter"]),
        "quarter_max": str(finance.loc[finance["quarter_order"].idxmax(), "QPR Actual Quarter"]),
        "metric_columns": METRIC_COLUMNS,
        "city_match_method_counts": {
            str(key): int(value)
            for key, value in activity_geography["city_match_method"].value_counts().items()
        },
        "county_match_method_counts": {
            str(key): int(value)
            for key, value in activity_geography["county_match_method"].value_counts().items()
        },
        "urban_area_match_method_counts": {
            str(key): int(value)
            for key, value in activity_geography["ua_match_method"].value_counts().items()
        },
        "geography_note": (
            "State geography is assigned directly from Grantee State. County/county-equivalent matches combine "
            "high-confidence direct county text with the primary county listed for a conservatively matched city/place. "
            "City/place geography uses point locations from the supplied U.S. cities database and is not a municipal-boundary layer. "
            "A city-derived county is an approximation for places that span more than one county. The 2010 Census urban-area layer is "
            "retained as a secondary analytical geography and is linked by matched city point-in-polygon where possible."
        ),
        "narrative_join_note": (
            "Narratives are linked to finance records by exact Grant + Activity Number + QPR quarter. "
            "Narrative-only filtering requires a nonempty narrative text."
        ),
        "city_data_attribution": (
            "City/place coordinates and primary-county attributes are derived from the user-supplied SimpleMaps U.S. Cities database. "
            "The free database requires visible SimpleMaps attribution."
        ),
        "input_sha256": {name: sha256(path) for name, path in inputs.items()},
    }
    (output_dir / "metadata.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    descriptions = {
        "Year": "Year parsed from the appropriation code; MIT is represented as 2015-2018.",
        "quarter_order": "Numeric chronological ordering key for QPR Actual Quarter.",
        "has_narrative": "True when a nonempty narrative is linked by exact Grant + Activity Number + quarter.",
        "narrative_id": "Identifier linking to runtime_narratives.sqlite and narratives_processed.csv.gz.",
        "state_fips": "Direct state/territory FIPS code derived from Grantee State.",
        "county_geoid": "Matched Census county/county-equivalent GEOID; may be direct text or city-derived primary county.",
        "county_match_basis": "direct-text or city-primary-county.",
        "county_match_confidence": "High for direct county text and medium for city-derived primary county.",
        "city_id": "Identifier from the supplied U.S. city/place database.",
        "city_display_name": "Matched city/place, state, and primary county label.",
        "city_lat": "Latitude of the matched city/place point.",
        "city_lng": "Longitude of the matched city/place point.",
        "city_match_confidence": "High or medium confidence based on source structure, ambiguity, and evidence strength.",
        "city_match_score": "Internal evidence score used to rank candidate place matches.",
        "city_match_ambiguous": "True when a near-tied candidate or duplicate same-state place name remains.",
        "ua_geoid": "Matched 2010 Census urban-area GEOID; blank when no conservative match exists.",
    }
    data_dictionary = [
        {"field": column, "description": descriptions.get(column, "Source field or derived dashboard field.")}
        for column in finance.columns
    ]
    pd.DataFrame(data_dictionary).to_csv(output_dir / "data_dictionary.csv", index=False)

    log_lines = [
        "DISASTER DASHBOARD DATA PREPARATION",
        "=" * 72,
        f"Generated (UTC): {metadata['generated_at_utc']}",
        f"Finance source rows: {source_finance_rows:,}",
        f"Dashboard quarter rows: {len(finance):,}",
        f"Unique activities: {activity_count:,}",
        f"Narrative-linked finance rows: {metadata['finance_rows_with_narrative']:,} ({metadata['finance_narrative_coverage_pct']:.2f}%)",
        f"Enhanced county row coverage: {metadata['county_enhanced_row_coverage_pct']:.2f}%",
        f"Matched city/place row coverage: {metadata['city_matched_row_coverage_pct']:.2f}%",
        f"Urban-area row coverage: {metadata['urban_area_row_coverage_pct']:.2f}%",
        "",
        metadata["geography_note"],
        "",
        metadata["narrative_join_note"],
    ]
    (output_dir / "preparation_log.txt").write_text("\n".join(log_lines), encoding="utf-8")

    print(json.dumps(metadata, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
