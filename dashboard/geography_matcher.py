"""High-precision U.S. county, city/place, and urban-area matching helpers.

The matcher is deliberately conservative. It does not geocode free text over the
internet. It uses only the supplied Census state/county/urban-area boundaries and
the supplied U.S. cities/place gazetteer. Every match carries a method, source,
score, and confidence label so downstream users can distinguish direct evidence
from city-derived county approximations.
"""
from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Iterable

import geopandas as gpd
import numpy as np
import pandas as pd

STATE_NAME_ALIASES = {
    "Virgin Islands": "United States Virgin Islands",
    "Northern Mariana Islands": "Commonwealth of the Northern Mariana Islands",
}
STATE_DISPLAY_OVERRIDES = {
    "United States Virgin Islands": "Virgin Islands",
    "Commonwealth of the Northern Mariana Islands": "Northern Mariana Islands",
}

# Token forms are used so multiword county-equivalent types remain exact.
COUNTY_SUFFIX_BY_LSAD: dict[str, list[list[str]]] = {
    "06": [["county"]],
    "15": [["parish"]],
    "04": [["borough"]],
    "05": [["census", "area"]],
    "03": [["city", "and", "borough"], ["borough"]],
    "12": [["municipality"], ["borough"], ["city", "and", "borough"]],
    "13": [["municipio"], ["municipality"]],
    "25": [["city"], ["independent", "city"]],
    "00": [["city"], ["district"]],
    "10": [["district"]],
    "07": [["district"]],
}

LOCALITY_TYPES = {"city", "town", "village", "borough", "municipality", "township"}
COUNTY_TOKENS = {"county", "parish", "municipio", "census"}
BAD_GOV_TOKENS = {"jury", "police", "sheriff", "sheriffs"}
DIRECTIONAL_PREFIXES = {
    "north",
    "south",
    "east",
    "west",
    "central",
    "downtown",
    "metro",
    "metropolitan",
    "greater",
    "upper",
    "lower",
}
ORG_SUFFIX_SEQS: list[tuple[str, ...]] = [
    ("housing", "authority"),
    ("public", "housing", "authority"),
    ("redevelopment", "authority"),
    ("redevelopment", "agency"),
    ("development", "authority"),
    ("development", "corporation"),
    ("development", "commission"),
    ("housing", "development"),
    ("community", "development"),
    ("economic", "development"),
    ("urban", "renewal"),
    ("planning", "commission"),
    ("planning", "department"),
    ("city", "hall"),
    ("town", "hall"),
    ("village", "hall"),
    ("borough", "hall"),
    ("public", "works"),
    ("department",),
    ("housing",),
    ("public", "schools"),
    ("school", "district"),
    ("board", "of", "education"),
    ("utilities", "authority"),
    ("utility", "authority"),
    ("port", "authority"),
    ("port", "commission"),
    ("municipal", "authority"),
    ("city", "council"),
    ("town", "council"),
    ("city", "government"),
    ("town", "government"),
    ("neighborhood", "housing"),
]

# Single-word names that occur frequently in non-geographic organizational text.
# They are accepted only when stronger structure or population evidence exists.
AMBIGUOUS_CITY_WORDS = {
    "atlanta",
    "athens",
    "auburn",
    "bay",
    "beach",
    "beacon",
    "boston",
    "bridge",
    "brazos",
    "center",
    "centre",
    "chicago",
    "city",
    "clinton",
    "college",
    "columbus",
    "commerce",
    "community",
    "conway",
    "county",
    "dallas",
    "development",
    "detroit",
    "enterprise",
    "fairview",
    "federal",
    "franklin",
    "georgetown",
    "grant",
    "greenville",
    "hamilton",
    "highland",
    "hope",
    "housing",
    "houston",
    "independence",
    "industry",
    "jackson",
    "jefferson",
    "kingston",
    "lake",
    "lexington",
    "lincoln",
    "liberty",
    "madison",
    "marion",
    "miami",
    "midland",
    "mission",
    "mobile",
    "monroe",
    "national",
    "newport",
    "normal",
    "ocean",
    "orange",
    "paris",
    "park",
    "progress",
    "prosper",
    "prosperity",
    "public",
    "reading",
    "richmond",
    "riverside",
    "salem",
    "shelby",
    "springfield",
    "state",
    "union",
    "university",
    "victoria",
    "village",
    "washington",
}

SOURCE_PRIORITY = {
    "Grantee": 4,
    "Activity Responsible Org": 3,
    "Activity Title": 2,
    "Project Title": 1,
}

UA_EXCLUSION_TERMS = [
    "county",
    "parish",
    "census area",
    "state of",
    "department of",
    "state university",
]
UA_LOCAL_AUTHORITY_TERMS = [
    "housing authority",
    "redevelopment authority",
    "development authority",
    "municipal authority",
    "city housing",
    "city government",
    "city council",
    "public works",
]


def normalize_text(value: Any) -> str:
    """Normalize names while preserving word boundaries and removing footnotes."""
    if value is None or pd.isna(value):
        return ""
    text = unicodedata.normalize("NFKD", str(value)).encode("ascii", "ignore").decode("ascii")
    text = text.lower().replace("&", " and ")
    # Source values sometimes have attached footnote numbers: County1, City2.
    text = re.sub(r"(?<=[a-z])\d+\b", "", text)
    text = re.sub(r"\bsaint\b", "st", text)
    text = re.sub(r"\bmount\b", "mt", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    text = re.sub(r"\bmc\s+([a-z])", r"mc\1", text)
    return re.sub(r"\s+", " ", text).strip()


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "y"}


def alias_matches_in_tokens(
    tokens: list[str], alias_map: dict[str, list[dict[str, Any]]], max_n: int = 8
):
    """Yield longest-first exact alias token spans."""
    total = len(tokens)
    for length in range(min(max_n, total), 0, -1):
        for start in range(total - length + 1):
            alias = " ".join(tokens[start : start + length])
            if alias in alias_map:
                yield start, start + length, alias, alias_map[alias]


def _starts_with_any(sequence: list[str], patterns: Iterable[tuple[str, ...]]) -> bool:
    return any(tuple(sequence[: len(pattern)]) == pattern for pattern in patterns if len(sequence) >= len(pattern))


def _split_segments(value: Any) -> list[str]:
    if value is None or pd.isna(value):
        return []
    parts = re.split(r"\s[-–—:]\s+|\s[-–—]\s*|[();]", str(value))
    return [part.strip() for part in parts if part.strip()]


def _parse_ua_name(name: str) -> tuple[list[str], list[str]]:
    before, separator, after = name.partition(",")
    state_codes = [item.strip() for item in after.split("--") if item.strip()] if separator else []
    aliases = [normalize_text(item) for item in before.split("--")]
    return [item for item in aliases if item], state_codes


def _compile_phrase_regex(phrase_map: dict[str, str]) -> re.Pattern[str] | None:
    phrases = sorted(phrase_map, key=lambda value: (len(value), value), reverse=True)
    if not phrases:
        return None
    return re.compile(r"(?<![a-z0-9])(" + "|".join(re.escape(value) for value in phrases) + r")(?![a-z0-9])")


@dataclass(frozen=True)
class GeographyMatch:
    values: dict[str, Any]


class GeographyMatcher:
    """Conservative text matcher with auditable match metadata."""

    def __init__(
        self,
        states: gpd.GeoDataFrame,
        counties: gpd.GeoDataFrame,
        cities: pd.DataFrame,
        urban_areas: gpd.GeoDataFrame | None = None,
    ) -> None:
        self.states = states.copy()
        self.counties = counties.copy()
        self.urban_areas = urban_areas.copy() if urban_areas is not None else None
        self.cities = cities.copy()
        self._build_state_index()
        self._build_county_index()
        self._build_city_index()
        self._build_urban_index()
        self._build_city_to_urban_area()

    def _build_state_index(self) -> None:
        self.state_by_name: dict[str, tuple[str, str, str]] = {}
        self.state_code_to_fips: dict[str, str] = {}
        self.state_abbr_to_name: dict[str, str] = {}
        for row in self.states.itertuples():
            display = STATE_DISPLAY_OVERRIDES.get(str(row.NAME), str(row.NAME))
            self.state_by_name[str(row.NAME)] = (str(row.STATEFP), str(row.STUSPS), display)
            self.state_by_name[display] = (str(row.STATEFP), str(row.STUSPS), display)
            self.state_code_to_fips[str(row.STUSPS)] = str(row.STATEFP)
            self.state_abbr_to_name[str(row.STUSPS)] = display
        for alias, official in STATE_NAME_ALIASES.items():
            if official in self.state_by_name:
                self.state_by_name[alias] = self.state_by_name[official]

    def _build_county_index(self) -> None:
        counties = self.counties.copy()
        counties["name_norm"] = counties["NAME"].map(normalize_text)
        self.county_by_geoid: dict[str, dict[str, Any]] = {}
        self.county_alias_map: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
        for row in counties.itertuples():
            state_abbr = self.states.loc[self.states["STATEFP"].astype(str).eq(str(row.STATEFP)), "STUSPS"]
            state_code = str(state_abbr.iloc[0]) if not state_abbr.empty else ""
            record = {
                "geoid": str(row.GEOID),
                "name": str(row.NAME),
                "name_norm": str(row.name_norm),
                "lsad": str(row.LSAD),
                "state_fips": str(row.STATEFP),
                "state_abbr": state_code,
            }
            self.county_by_geoid[record["geoid"]] = record
            self.county_alias_map[state_code][record["name_norm"]].append(record)

    def _build_city_index(self) -> None:
        required = {
            "city_ascii",
            "state_id",
            "state_name",
            "county_fips",
            "county_name",
            "lat",
            "lng",
            "population",
            "incorporated",
            "id",
        }
        missing = sorted(required.difference(self.cities.columns))
        if missing:
            raise ValueError(f"The city file is missing required columns: {missing}")

        cities = self.cities.copy()
        cities["id"] = cities["id"].astype("string")
        cities["county_fips"] = cities["county_fips"].astype("string").str.zfill(5)
        cities["city_ascii"] = cities["city_ascii"].astype("string").str.strip()
        cities["alias_norm"] = cities["city_ascii"].map(normalize_text)
        cities["population"] = pd.to_numeric(cities["population"], errors="coerce").fillna(0).astype("int64")
        cities["lat"] = pd.to_numeric(cities["lat"], errors="coerce")
        cities["lng"] = pd.to_numeric(cities["lng"], errors="coerce")
        cities["incorporated"] = cities["incorporated"].map(_as_bool)
        cities["ranking"] = pd.to_numeric(cities.get("ranking"), errors="coerce").fillna(99).astype("int64")
        cities = cities[
            cities["state_id"].notna()
            & cities["id"].notna()
            & cities["alias_norm"].ne("")
            & cities["lat"].notna()
            & cities["lng"].notna()
        ].copy()

        self.city_by_id: dict[str, dict[str, Any]] = {}
        self.city_alias_map: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
        self.max_city_alias_tokens: dict[str, int] = defaultdict(lambda: 1)
        for row in cities.itertuples(index=False):
            record = {
                "city_id": str(row.id),
                "city_name": str(row.city_ascii),
                "state_abbr": str(row.state_id),
                "state_name": str(row.state_name),
                "county_geoid": str(row.county_fips).zfill(5),
                "county_name": str(row.county_name),
                "lat": float(row.lat),
                "lng": float(row.lng),
                "population": int(row.population),
                "incorporated": bool(row.incorporated),
                "ranking": int(row.ranking),
                "alias_norm": str(row.alias_norm),
            }
            record["display_name"] = f"{record['city_name']}, {record['state_abbr']} ({record['county_name']})"
            self.city_by_id[record["city_id"]] = record
            self.city_alias_map[record["state_abbr"]][record["alias_norm"]].append(record)
            self.max_city_alias_tokens[record["state_abbr"]] = max(
                self.max_city_alias_tokens[record["state_abbr"]], len(record["alias_norm"].split())
            )

        # Deterministic primary record for duplicate place names. Direct county
        # evidence is used later to override this order when possible.
        for aliases in self.city_alias_map.values():
            for alias, records in aliases.items():
                aliases[alias] = sorted(
                    records,
                    key=lambda record: (
                        record["incorporated"],
                        record["population"],
                        -record["ranking"],
                        record["city_id"],
                    ),
                    reverse=True,
                )

    def _build_urban_index(self) -> None:
        self.ua_by_geoid: dict[str, dict[str, Any]] = {}
        self.ua_alias_map: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
        self.ua_explicit_map: dict[str, dict[str, str]] = defaultdict(dict)
        self.ua_explicit_regex: dict[str, re.Pattern[str] | None] = {}
        self.ua_alias_start_regex: dict[str, re.Pattern[str]] = {}
        if self.urban_areas is None:
            return

        for row in self.urban_areas.itertuples():
            record = {
                "geoid": str(row.GEOID10),
                "name": str(row.NAME10),
                "type": str(row.UATYP10),
                "aland": float(row.ALAND10),
            }
            self.ua_by_geoid[record["geoid"]] = record
            aliases, state_codes = _parse_ua_name(record["name"])
            for state_code in state_codes:
                for alias in aliases:
                    if len(alias) < 4:
                        continue
                    self.ua_alias_map[state_code][alias].append(record["geoid"])
                    for phrase in [
                        f"city of {alias}",
                        f"{alias} city of",
                        f"town of {alias}",
                        f"{alias} town of",
                        f"village of {alias}",
                        f"{alias} village of",
                        f"borough of {alias}",
                        f"municipality of {alias}",
                        f"{alias} municipality",
                    ]:
                        self.ua_explicit_map[state_code][phrase] = record["geoid"]

        for state_code, mapping in self.ua_explicit_map.items():
            self.ua_explicit_regex[state_code] = _compile_phrase_regex(mapping)
        for state_code, mapping in self.ua_alias_map.items():
            aliases = sorted(mapping, key=lambda value: (len(value), value), reverse=True)
            if aliases:
                self.ua_alias_start_regex[state_code] = re.compile(
                    r"^(" + "|".join(re.escape(value) for value in aliases) + r")(?=\s|$)"
                )

    def _build_city_to_urban_area(self) -> None:
        self.city_to_ua: dict[str, tuple[str, str]] = {}
        if self.urban_areas is None or not self.city_by_id:
            return
        city_rows = list(self.city_by_id.values())
        points = gpd.GeoDataFrame(
            {
                "city_id": [row["city_id"] for row in city_rows],
                "population": [row["population"] for row in city_rows],
            },
            geometry=gpd.points_from_xy(
                [row["lng"] for row in city_rows],
                [row["lat"] for row in city_rows],
                crs="EPSG:4326",
            ),
        )
        urban = self.urban_areas[["GEOID10", "NAME10", "geometry"]].copy().to_crs(4326)
        joined = gpd.sjoin(points, urban, how="left", predicate="within")
        joined = joined.dropna(subset=["GEOID10"]).sort_values(["city_id", "population"], ascending=[True, False])
        for row in joined.drop_duplicates("city_id").itertuples():
            self.city_to_ua[str(row.city_id)] = (str(row.GEOID10), str(row.NAME10))

    def state_info(self, state_name: Any) -> tuple[str, str, str] | None:
        if state_name is None or pd.isna(state_name):
            return None
        return self.state_by_name.get(str(state_name).strip())

    def _lookup_city_alias(self, state: str, text: Any) -> tuple[list[dict[str, Any]], str | None]:
        normalized = normalize_text(text)
        if not normalized:
            return [], None
        candidates = [normalized]
        for prefix in [
            "city of ",
            "town of ",
            "village of ",
            "borough of ",
            "municipality of ",
            "township of ",
        ]:
            if normalized.startswith(prefix):
                candidates.append(normalized[len(prefix) :].strip())
        for suffix in [
            " city of",
            " town of",
            " village of",
            " borough of",
            " municipality of",
            " township of",
            " city",
            " town",
            " village",
            " borough",
            " municipality",
            " township",
        ]:
            if normalized.endswith(suffix):
                candidates.append(normalized[: -len(suffix)].strip())
        seen: set[str] = set()
        aliases = self.city_alias_map.get(state, {})
        for candidate in candidates:
            if not candidate or candidate in seen:
                continue
            seen.add(candidate)
            records = aliases.get(candidate, [])
            if records:
                return records, candidate
        return [], None

    def _parse_grantee_localities(self, raw: Any, state: str) -> list[str]:
        if raw is None or pd.isna(raw):
            return []
        text = str(raw).strip()
        candidates: list[str] = []
        match = re.match(r"^\s*(.+?)\s*,\s*([A-Za-z]{2})\s*$", text)
        if match and match.group(2).upper() == state:
            locality = match.group(1).strip()
            normalized = normalize_text(locality)
            if not any(
                re.search(rf"\b{re.escape(term)}\b", normalized)
                for term in ["county", "parish", "census area", "municipio"]
            ):
                candidates.append(locality)
        normalized = normalize_text(text)
        if any(
            normalized.startswith(prefix)
            for prefix in [
                "city of ",
                "town of ",
                "village of ",
                "borough of ",
                "municipality of ",
                "township of ",
            ]
        ):
            candidates.append(text)
        if any(
            normalized.endswith(suffix)
            for suffix in [
                " city of",
                " town of",
                " village of",
                " borough of",
                " municipality of",
                " township of",
            ]
        ):
            candidates.append(text)
        return candidates

    def _direct_county_candidates(self, state: str, field: str, raw: Any) -> list[dict[str, Any]]:
        if raw is None or pd.isna(raw):
            return []
        tokens = normalize_text(raw).split()
        aliases = self.county_alias_map.get(state, {})
        if not tokens or not aliases:
            return []
        output: list[dict[str, Any]] = []
        for start, end, alias, records in alias_matches_in_tokens(tokens, aliases, max_n=6):
            for record in records:
                before = tokens[max(0, start - 4) : start]
                after = tokens[end : end + 5]
                method: str | None = None
                for suffix in COUNTY_SUFFIX_BY_LSAD.get(record["lsad"], []):
                    length = len(suffix)
                    if after[:length] == suffix:
                        method = "explicit-name-and-type"
                        break
                    if len(before) >= length + 1 and before[-(length + 1) : -1] == suffix and before[-1] == "of":
                        method = "type-of-name"
                        break
                if method is None and len(before) >= 2 and before[-2:] in [
                    ["county", "of"],
                    ["parish", "of"],
                    ["borough", "of"],
                    ["municipio", "of"],
                ]:
                    method = "type-of-name"
                if method:
                    score = {
                        "Grantee": 100,
                        "Activity Responsible Org": 98,
                        "Activity Title": 92,
                        "Project Title": 90,
                    }.get(field, 88)
                    output.append(
                        {
                            "geoid": record["geoid"],
                            "score": score,
                            "method": method,
                            "source": field,
                            "alias": alias,
                            "record": record,
                        }
                    )
        return output

    @staticmethod
    def _choose_county_candidate(candidates: list[dict[str, Any]]) -> dict[str, Any] | None:
        if not candidates:
            return None
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for candidate in candidates:
            grouped[candidate["geoid"]].append(candidate)
        ranked = []
        for geoid, items in grouped.items():
            best = max(
                items,
                key=lambda item: (
                    item["score"],
                    len(item["alias"].split()),
                    len(item["alias"]),
                    SOURCE_PRIORITY.get(item["source"], 0),
                ),
            )
            source_count = len({item["source"] for item in items})
            combined = best["score"] + min(6, (source_count - 1) * 3)
            ranked.append(
                (
                    combined,
                    best["score"],
                    len(best["alias"].split()),
                    len(best["alias"]),
                    SOURCE_PRIORITY.get(best["source"], 0),
                    geoid,
                    best,
                    items,
                )
            )
        ranked.sort(reverse=True)
        selected = ranked[0][6].copy()
        selected["combined_score"] = ranked[0][0]
        selected["sources"] = sorted({item["source"] for item in ranked[0][7]})
        selected["confidence"] = "high"
        return selected

    def _city_candidates_for_field(self, state: str, field: str, raw: Any) -> list[dict[str, Any]]:
        if raw is None or pd.isna(raw):
            return []
        normalized = normalize_text(raw)
        tokens = normalized.split()
        aliases = self.city_alias_map.get(state, {})
        if not normalized or not aliases:
            return []
        state_name_norm = normalize_text(self.state_abbr_to_name.get(state, ""))
        output: list[dict[str, Any]] = []

        def add(records: list[dict[str, Any]], score: int, method: str, alias: str) -> None:
            if not records:
                return
            output.append(
                {
                    "records": records,
                    "score": score,
                    "method": method,
                    "source": field,
                    "alias": alias,
                    "alias_tokens": len(alias.split()),
                    "alias_chars": len(alias),
                }
            )

        if field == "Activity Responsible Org":
            if normalized != state_name_norm and not any(token in tokens for token in COUNTY_TOKENS):
                records, alias = self._lookup_city_alias(state, raw)
                if records and alias and not (alias == state_name_norm and "state" in tokens):
                    add(records, 97, "exact-locality", alias)

        if field == "Grantee":
            for locality in self._parse_grantee_localities(raw, state):
                records, alias = self._lookup_city_alias(state, locality)
                if records and alias:
                    add(records, 100, "local-grantee-exact", alias)
                else:
                    locality_tokens = normalize_text(locality).split()
                    for _, _, matched_alias, matched_records in alias_matches_in_tokens(
                        locality_tokens, aliases, self.max_city_alias_tokens.get(state, 5)
                    ):
                        if locality_tokens[: len(matched_alias.split())] == matched_alias.split():
                            add(matched_records, 95, "local-grantee-compound", matched_alias)
                            break

        for start, end, alias, records in alias_matches_in_tokens(
            tokens, aliases, self.max_city_alias_tokens.get(state, 5)
        ):
            primary = records[0]
            before = tokens[:start]
            after = tokens[end:]
            before2 = tokens[max(0, start - 2) : start]
            after2 = tokens[end : end + 2]
            explicit_before = len(before2) >= 2 and before2[-2] in LOCALITY_TYPES and before2[-1] == "of"
            explicit_after = len(after2) >= 2 and after2[0] in LOCALITY_TYPES and after2[1] == "of"
            explicit_city_county = len(before) >= 4 and before[-4:] == ["city", "and", "county", "of"]
            locality_suffix = bool(after2 and after2[0] in LOCALITY_TYPES)
            if explicit_before or explicit_after or explicit_city_county:
                score = {
                    "Grantee": 100,
                    "Activity Responsible Org": 98,
                    "Activity Title": 94,
                    "Project Title": 92,
                }.get(field, 90)
                add(records, score, "explicit-locality-phrase", alias)
                continue
            if locality_suffix and (start == 0 or field in {"Grantee", "Activity Responsible Org"}):
                score = {
                    "Grantee": 98,
                    "Activity Responsible Org": 96,
                    "Activity Title": 90,
                    "Project Title": 88,
                }.get(field, 86)
                add(records, score, "locality-type-suffix", alias)
                continue

            if field == "Activity Responsible Org":
                if alias == state_name_norm and "state" in tokens:
                    continue
                if any(token in tokens for token in COUNTY_TOKENS):
                    continue
                if any(token in tokens for token in BAD_GOV_TOKENS):
                    continue
                at_start = start == 0
                directional = start == 1 and tokens[0] in DIRECTIONAL_PREFIXES
                after_struct = _starts_with_any(after, ORG_SUFFIX_SEQS)
                of_struct = (
                    start > 0
                    and tokens[start - 1] == "of"
                    and any(word in tokens[:start] for word in {"housing", "authority", "development", "commission", "opportunities"})
                )
                company_location = (
                    len(alias.split()) >= 2
                    and start > 0
                    and tokens[start - 1] == "of"
                    and after
                    and after[0] in {"lp", "llc", "inc", "corporation"}
                )
                housing_near = at_start and (
                    "housing" in after[:5] or "redevelopment" in after[:4] or "development" in after[:4]
                )
                if (at_start or directional) and after_struct:
                    if len(alias.split()) >= 2 or alias not in AMBIGUOUS_CITY_WORDS or primary["population"] >= 50_000:
                        add(records, 94 if at_start else 91, "local-authority-name", alias)
                        continue
                if of_struct or company_location or housing_near:
                    if len(alias.split()) >= 2 or alias not in AMBIGUOUS_CITY_WORDS:
                        add(records, 90, "organization-location", alias)
                        continue

        if field in {"Activity Title", "Project Title"}:
            for segment in _split_segments(raw):
                records, alias = self._lookup_city_alias(state, segment)
                if not records or not alias:
                    continue
                primary = records[0]
                if len(alias.split()) >= 2 or alias not in AMBIGUOUS_CITY_WORDS or primary["population"] >= 25_000:
                    add(records, 86 if field == "Activity Title" else 84, "title-segment", alias)
        return output

    @staticmethod
    def _record_for_candidate(candidate: dict[str, Any], direct_county: dict[str, Any] | None) -> dict[str, Any]:
        records = candidate["records"]
        if direct_county:
            matching = [record for record in records if record["county_geoid"] == direct_county["geoid"]]
            if matching:
                return matching[0]
        return records[0]

    def _choose_city_candidate(
        self, candidates: list[dict[str, Any]], direct_county: dict[str, Any] | None
    ) -> dict[str, Any] | None:
        if not candidates:
            return None
        materialized: list[dict[str, Any]] = []
        for candidate in candidates:
            item = candidate.copy()
            item["record"] = self._record_for_candidate(candidate, direct_county)
            # When the same text field explicitly names a county and the place
            # gazetteer candidate falls in a different county, the direct county
            # evidence is stronger (for example, Washington Township, Bergen
            # County versus Washington borough in Warren County).
            if (
                direct_county
                and candidate["source"] == direct_county["source"]
                and item["record"]["county_geoid"] != direct_county["geoid"]
            ):
                continue
            item["city_id"] = item["record"]["city_id"]
            item["duplicate_place_count"] = len(candidate["records"])
            materialized.append(item)

        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for candidate in materialized:
            grouped[candidate["city_id"]].append(candidate)
        ranked = []
        for city_id, items in grouped.items():
            best = max(
                items,
                key=lambda item: (
                    item["score"],
                    item["alias_tokens"],
                    item["alias_chars"],
                    SOURCE_PRIORITY.get(item["source"], 0),
                ),
            )
            source_count = len({item["source"] for item in items})
            combined = best["score"] + min(6, (source_count - 1) * 3)
            record = best["record"]
            ranked.append(
                (
                    combined,
                    best["score"],
                    best["alias_tokens"],
                    best["alias_chars"],
                    SOURCE_PRIORITY.get(best["source"], 0),
                    record["incorporated"],
                    record["population"],
                    city_id,
                    best,
                    items,
                )
            )
        ranked.sort(reverse=True)

        for rank in ranked:
            best = rank[8]
            if rank[0] < 84:
                continue
            if direct_county and best["source"] in {"Activity Title", "Project Title"}:
                if normalize_text(best["alias"]) == normalize_text(direct_county["record"]["name"]):
                    continue
            selected = best.copy()
            selected["combined_score"] = rank[0]
            selected["sources"] = sorted({item["source"] for item in rank[9]})
            selected["ambiguous_competitor"] = None
            for other in ranked:
                if other is rank:
                    continue
                if other[0] >= rank[0] - 2:
                    selected["ambiguous_competitor"] = other[8]["record"]["city_name"]
                    break
            strong_methods = {
                "local-grantee-exact",
                "explicit-locality-phrase",
                "exact-locality",
                "locality-type-suffix",
            }
            high = (
                selected["method"] in strong_methods
                and selected["combined_score"] >= 96
                and selected["ambiguous_competitor"] is None
                and selected["duplicate_place_count"] == 1
            )
            selected["confidence"] = "high" if high else "medium"
            return selected
        return None

    def _choose_urban_area(self, state: str, alias_or_phrase: str, explicit: bool = False) -> dict[str, Any] | None:
        if explicit:
            geoid = self.ua_explicit_map.get(state, {}).get(alias_or_phrase)
            return self.ua_by_geoid.get(geoid) if geoid else None
        geoids = self.ua_alias_map.get(state, {}).get(alias_or_phrase, [])
        if not geoids:
            return None
        return max(
            (self.ua_by_geoid[geoid] for geoid in geoids),
            key=lambda record: (record["type"] == "U", record["aland"]),
        )

    def _legacy_urban_match(self, state: str, row: pd.Series) -> dict[str, Any] | None:
        organization = normalize_text(row.get("Activity Responsible Org"))
        if organization and not any(term in organization for term in UA_EXCLUSION_TERMS):
            pattern = self.ua_explicit_regex.get(state)
            found = pattern.search(organization) if pattern else None
            if found:
                urban = self._choose_urban_area(state, found.group(1), explicit=True)
                if urban:
                    return {
                        "record": urban,
                        "source": "Activity Responsible Org",
                        "method": "explicit-locality-text",
                        "confidence": "medium",
                    }
            if organization in self.ua_alias_map.get(state, {}):
                urban = self._choose_urban_area(state, organization)
                if urban:
                    return {
                        "record": urban,
                        "source": "Activity Responsible Org",
                        "method": "exact-locality-text",
                        "confidence": "medium",
                    }
            pattern = self.ua_alias_start_regex.get(state)
            found = pattern.match(organization) if pattern else None
            if found and any(term in organization for term in UA_LOCAL_AUTHORITY_TERMS):
                urban = self._choose_urban_area(state, found.group(1))
                if urban:
                    return {
                        "record": urban,
                        "source": "Activity Responsible Org",
                        "method": "local-authority-text",
                        "confidence": "medium",
                    }
        for locality in self._parse_grantee_localities(row.get("Grantee"), state):
            normalized = normalize_text(locality)
            if normalized in self.ua_alias_map.get(state, {}):
                urban = self._choose_urban_area(state, normalized)
                if urban:
                    return {
                        "record": urban,
                        "source": "Grantee",
                        "method": "local-grantee-text",
                        "confidence": "medium",
                    }
        return None

    def match_activity(self, row: pd.Series) -> GeographyMatch:
        state_info = self.state_info(row.get("Grantee State"))
        if not state_info:
            return GeographyMatch(values={})
        state_fips, state_abbr, state_name = state_info

        county_candidates: list[dict[str, Any]] = []
        for field in ["Grantee", "Activity Responsible Org", "Activity Title", "Project Title"]:
            county_candidates.extend(self._direct_county_candidates(state_abbr, field, row.get(field)))
        direct_county = self._choose_county_candidate(county_candidates)

        city_candidates: list[dict[str, Any]] = []
        for field in ["Grantee", "Activity Responsible Org", "Activity Title", "Project Title"]:
            city_candidates.extend(self._city_candidates_for_field(state_abbr, field, row.get(field)))
        city = self._choose_city_candidate(city_candidates, direct_county)

        county = direct_county
        if county is None and city is not None:
            city_record = city["record"]
            county_record = self.county_by_geoid.get(
                city_record["county_geoid"],
                {
                    "geoid": city_record["county_geoid"],
                    "name": city_record["county_name"],
                    "state_abbr": city_record["state_abbr"],
                },
            )
            county = {
                "geoid": city_record["county_geoid"],
                "record": county_record,
                "score": max(0, city["score"] - 5),
                "combined_score": max(0, city["combined_score"] - 5),
                "method": "city-derived-primary-county",
                "source": city["source"],
                "alias": city["alias"],
                "sources": city["sources"],
                "confidence": "medium",
            }

        urban: dict[str, Any] | None = None
        if city is not None and city["record"]["city_id"] in self.city_to_ua:
            ua_geoid, ua_name = self.city_to_ua[city["record"]["city_id"]]
            urban = {
                "record": {"geoid": ua_geoid, "name": ua_name},
                "source": "Matched city/place point",
                "method": "city-point-in-urban-area",
                "confidence": city["confidence"],
            }
        if urban is None:
            urban = self._legacy_urban_match(state_abbr, row)

        values: dict[str, Any] = {
            "state_fips": state_fips,
            "state_abbr": state_abbr,
            "state_name": state_name,
            "county_geoid": None,
            "county_name": None,
            "county_match_source": None,
            "county_match_method": None,
            "county_match_confidence": None,
            "county_match_score": None,
            "county_match_basis": None,
            "city_id": None,
            "city_name": None,
            "city_display_name": None,
            "city_lat": None,
            "city_lng": None,
            "city_population": None,
            "city_incorporated": None,
            "city_county_geoid": None,
            "city_county_name": None,
            "city_match_source": None,
            "city_match_method": None,
            "city_match_confidence": None,
            "city_match_score": None,
            "city_match_alias": None,
            "city_match_evidence_sources": None,
            "city_match_ambiguous": None,
            "ua_geoid": None,
            "ua_name": None,
            "ua_match_source": None,
            "ua_match_method": None,
            "ua_match_confidence": None,
        }

        if city is not None:
            record = city["record"]
            values.update(
                {
                    "city_id": record["city_id"],
                    "city_name": record["city_name"],
                    "city_display_name": record["display_name"],
                    "city_lat": record["lat"],
                    "city_lng": record["lng"],
                    "city_population": record["population"],
                    "city_incorporated": record["incorporated"],
                    "city_county_geoid": record["county_geoid"],
                    "city_county_name": record["county_name"],
                    "city_match_source": city["source"],
                    "city_match_method": city["method"],
                    "city_match_confidence": city["confidence"],
                    "city_match_score": city["combined_score"],
                    "city_match_alias": city["alias"],
                    "city_match_evidence_sources": " | ".join(city["sources"]),
                    "city_match_ambiguous": bool(
                        city["ambiguous_competitor"] is not None or city["duplicate_place_count"] > 1
                    ),
                }
            )

        if county is not None:
            record = county["record"]
            values.update(
                {
                    "county_geoid": county["geoid"],
                    "county_name": record["name"],
                    "county_match_source": county["source"],
                    "county_match_method": county["method"],
                    "county_match_confidence": county.get("confidence", "high"),
                    "county_match_score": county["combined_score"],
                    "county_match_basis": (
                        "city-primary-county"
                        if county["method"] == "city-derived-primary-county"
                        else "direct-text"
                    ),
                }
            )

        if urban is not None:
            values.update(
                {
                    "ua_geoid": urban["record"]["geoid"],
                    "ua_name": urban["record"]["name"],
                    "ua_match_source": urban["source"],
                    "ua_match_method": urban["method"],
                    "ua_match_confidence": urban["confidence"],
                }
            )
        return GeographyMatch(values=values)

    def match_activities(self, activities: pd.DataFrame) -> pd.DataFrame:
        records = [self.match_activity(row).values for _, row in activities.iterrows()]
        return pd.DataFrame(records, index=activities.index)
