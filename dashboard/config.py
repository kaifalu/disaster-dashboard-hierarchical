from __future__ import annotations

from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT_DIR / "data" / "processed"
EXPORT_DIR = ROOT_DIR / "exports"

FINANCE_FILE = DATA_DIR / "finance_processed.csv.gz"
NARRATIVE_SQLITE_FILE = DATA_DIR / "runtime_narratives.sqlite"
STATE_GEOJSON_FILE = DATA_DIR / "state.geojson"
COUNTY_GEOJSON_FILE = DATA_DIR / "county.geojson"
URBAN_AREA_GEOJSON_FILE = DATA_DIR / "urban_area.geojson"
METADATA_FILE = DATA_DIR / "metadata.json"

FILTER_COLUMNS = [
    ("Year", "Year"),
    ("Disaster Type", "Disaster Type"),
    ("Grantee", "Grantee"),
    ("Project Title", "Project"),
    ("Activity Responsible Org", "Activity Responsible Org"),
    ("Activity Type", "Activity Type"),
    ("Activity Title", "Activity Title"),
]

METRIC_COLUMNS = [
    "QPR Funds Obligated $",
    "QPR Fund Expended $",
    "QPR Grant Disbursed $",
    "QPR Activity Program Income Disbursed $",
    "QPR Activity Program Income Received $",
]

DEFAULT_METRICS = METRIC_COLUMNS[:3]
DEFAULT_MAP_METRIC = METRIC_COLUMNS[0]

GEOGRAPHY_LEVELS = {
    "State (direct assignment)": {
        "id_col": "state_fips",
        "name_col": "state_name",
        "label": "State",
        "map_type": "polygon",
        "geojson_key": "state",
        "inferred": False,
        "method_col": None,
        "confidence_col": None,
    },
    "County / county-equivalent (enhanced match)": {
        "id_col": "county_geoid",
        "name_col": "county_display_name",
        "label": "County / county-equivalent",
        "map_type": "polygon",
        "geojson_key": "county",
        "inferred": True,
        "method_col": "county_match_method",
        "confidence_col": "county_match_confidence",
    },
    "City / populated place (matched point)": {
        "id_col": "city_id",
        "name_col": "city_display_name",
        "label": "City / populated place",
        "map_type": "point",
        "lat_col": "city_lat",
        "lon_col": "city_lng",
        "inferred": True,
        "method_col": "city_match_method",
        "confidence_col": "city_match_confidence",
    },
    "2010 Census urban area (secondary match)": {
        "id_col": "ua_geoid",
        "name_col": "ua_name",
        "label": "2010 Census urban area",
        "map_type": "polygon",
        "geojson_key": "urban_area",
        "inferred": True,
        "method_col": "ua_match_method",
        "confidence_col": "ua_match_confidence",
    },
}

DEFAULT_GEOGRAPHY_LEVEL = next(iter(GEOGRAPHY_LEVELS))
ALL = "All"

EXPORT_DIR.mkdir(parents=True, exist_ok=True)
