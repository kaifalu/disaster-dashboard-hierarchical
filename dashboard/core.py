from __future__ import annotations

import html
import json
import math
import re
import tempfile
import time
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import plotly.io as pio

from .config import (
    ALL,
    DEFAULT_MAP_METRIC,
    DEFAULT_METRICS,
    EXPORT_DIR,
    FILTER_COLUMNS,
    GEOGRAPHY_LEVELS,
    METRIC_COLUMNS,
)
from .data_store import DATA

FILTER_ORDER = [column for column, _ in FILTER_COLUMNS]
FILTER_LABEL = dict(FILTER_COLUMNS)


@dataclass
class FilterResult:
    data: pd.DataFrame
    pre_geography_records: int
    mapped_records: int
    geography_id_col: str
    geography_name_col: str
    geography_label: str
    geography_inferred: bool
    map_type: str
    geography_info: dict[str, Any]

    @property
    def mapping_coverage(self) -> float:
        if self.pre_geography_records == 0:
            return 0.0
        return self.mapped_records / self.pre_geography_records


def _sort_values(values: Iterable[Any], column: str) -> list[str]:
    cleaned = [str(value) for value in values if value is not None and not pd.isna(value)]
    if column == "Year":
        return sorted(
            set(cleaned),
            key=lambda value: (
                int(re.match(r"\d{4}", value).group()) if re.match(r"\d{4}", value) else 9999,
                value,
            ),
        )
    return sorted(set(cleaned), key=lambda value: value.casefold())


def _valid_value(value: Any) -> str:
    if value is None or pd.isna(value) or str(value).strip() == "":
        return ALL
    return str(value)


def _equals(series: pd.Series, value: str) -> pd.Series:
    # Direct category comparison avoids allocating a full temporary string array.
    try:
        return series.eq(value)
    except (TypeError, ValueError):
        return series.astype("string").eq(value)


def build_hierarchy_updates(
    values: dict[str, Any],
    show_narrative: bool,
    geography_level: str,
    geography_value: Any,
    trigger: str,
) -> tuple[dict[str, list[str]], dict[str, str], list[tuple[str, str]], str]:
    """Return seven-tier choices and a geography scope list.

    Changing a higher tier resets all lower tiers. Narrative toggles reset the
    hierarchy to prevent a hidden, invalid lower-tier selection.
    """
    current = {column: _valid_value(values.get(column, ALL)) for column in FILTER_ORDER}
    if trigger in {"initial", "show_narrative"}:
        current = {column: ALL for column in FILTER_ORDER}
        geography_value = ALL
    elif trigger == "geography_level":
        geography_value = ALL
    elif trigger in FILTER_ORDER:
        index = FILTER_ORDER.index(trigger)
        for lower_column in FILTER_ORDER[index + 1 :]:
            current[lower_column] = ALL

    running = DATA.finance
    if show_narrative:
        running = running[running["has_narrative"]]

    options: dict[str, list[str]] = {}
    normalized_values: dict[str, str] = {}
    for column in FILTER_ORDER:
        # Keep the initial page compact and honor the hierarchy. Project and
        # activity-level lists are loaded only after a grantee is selected; the
        # very large Activity Title list is loaded only after at least one more
        # specific project/activity filter is chosen. This avoids embedding tens
        # of thousands of options twice in the first HTML response.
        grantee_selected = normalized_values.get("Grantee", current.get("Grantee", ALL)) != ALL
        activity_context_selected = any(
            normalized_values.get(name, current.get(name, ALL)) != ALL
            for name in ["Project Title", "Activity Responsible Org", "Activity Type"]
        )
        gated = (
            column in {"Project Title", "Activity Responsible Org", "Activity Type"}
            and not grantee_selected
        ) or (column == "Activity Title" and not activity_context_selected)
        if gated:
            choices = [ALL]
            value = ALL
        else:
            available = _sort_values(running[column].dropna().unique(), column)
            choices = [ALL, *available]
            value = current[column] if current[column] in choices else ALL
        options[column] = choices
        normalized_values[column] = value
        if value != ALL:
            running = running[_equals(running[column], value)]

    geography_info = GEOGRAPHY_LEVELS.get(
        geography_level, next(iter(GEOGRAPHY_LEVELS.values()))
    )
    id_col = geography_info["id_col"]
    name_col = geography_info["name_col"]
    geography_rows = running[[id_col, name_col]].dropna().drop_duplicates().copy()
    geography_rows[id_col] = geography_rows[id_col].astype("string")
    geography_rows[name_col] = geography_rows[name_col].astype("string")
    geography_rows = geography_rows.sort_values(
        name_col, key=lambda series: series.str.casefold()
    )
    geography_choices = [(ALL, ALL)] + [
        (str(row[name_col]), str(row[id_col])) for _, row in geography_rows.iterrows()
    ]
    valid_ids = {value for _, value in geography_choices}
    normalized_geography = _valid_value(geography_value)
    if normalized_geography not in valid_ids:
        normalized_geography = ALL
    return options, normalized_values, geography_choices, normalized_geography


def filter_finance(
    selections: dict[str, Any],
    show_narrative: bool,
    geography_level: str,
    geography_value: Any,
) -> FilterResult:
    level = geography_level if geography_level in GEOGRAPHY_LEVELS else next(iter(GEOGRAPHY_LEVELS))
    frame = DATA.finance
    if show_narrative:
        frame = frame[frame["has_narrative"]]
    for column in FILTER_ORDER:
        value = _valid_value(selections.get(column, ALL))
        if value != ALL:
            frame = frame[_equals(frame[column], value)]

    pre_geography_records = len(frame)
    geography_info = GEOGRAPHY_LEVELS[level]
    id_col = geography_info["id_col"]
    name_col = geography_info["name_col"]
    mapped = frame[frame[id_col].notna()].copy()
    mapped_records = len(mapped)

    selected_geography = _valid_value(geography_value)
    if selected_geography != ALL:
        mapped = mapped[_equals(mapped[id_col], selected_geography)]

    return FilterResult(
        data=mapped,
        pre_geography_records=pre_geography_records,
        mapped_records=mapped_records,
        geography_id_col=id_col,
        geography_name_col=name_col,
        geography_label=geography_info["label"],
        geography_inferred=bool(geography_info["inferred"]),
        map_type=geography_info["map_type"],
        geography_info=geography_info,
    )


def _empty_figure(title: str, message: str, height: int = 450) -> go.Figure:
    figure = go.Figure()
    figure.add_annotation(
        text=message,
        x=0.5,
        y=0.5,
        xref="paper",
        yref="paper",
        showarrow=False,
        font={"size": 15, "color": "#64748b"},
        align="center",
    )
    figure.update_layout(
        title={"text": title, "x": 0.02, "xanchor": "left"},
        height=height,
        margin={"l": 20, "r": 20, "t": 60, "b": 20},
        paper_bgcolor="white",
        plot_bgcolor="white",
        xaxis={"visible": False},
        yaxis={"visible": False},
    )
    return figure


def make_timeline_figure(
    result: FilterResult,
    selected_metrics: list[str] | None,
    plot_basis: str,
    panel_title: str,
) -> go.Figure:
    metrics = [metric for metric in (selected_metrics or []) if metric in METRIC_COLUMNS]
    if not metrics:
        return _empty_figure("Funding over time", "Select at least one financial metric.")
    if result.data.empty:
        return _empty_figure(
            "Funding over time", "No mapped records match the current selections."
        )

    grouped = (
        result.data.groupby(
            ["quarter_order", "QPR Actual Quarter"], observed=True, as_index=False
        )[metrics]
        .sum()
        .sort_values("quarter_order")
    )
    basis_label = "Quarterly net amount"
    if plot_basis == "Cumulative":
        grouped[metrics] = grouped[metrics].cumsum()
        basis_label = "Cumulative net amount"

    long = grouped.melt(
        id_vars=["quarter_order", "QPR Actual Quarter"],
        value_vars=metrics,
        var_name="Metric",
        value_name="Amount",
    )
    figure = px.line(
        long,
        x="QPR Actual Quarter",
        y="Amount",
        color="Metric",
        markers=True,
        custom_data=["Metric"],
    )
    figure.update_traces(
        hovertemplate="<b>%{customdata[0]}</b><br>%{x}<br>$%{y:,.0f}<extra></extra>",
        line={"width": 2.4},
        marker={"size": 6},
    )
    figure.add_hline(y=0, line_width=1, line_dash="dot", line_color="#94a3b8")
    figure.update_layout(
        title={
            "text": f"{panel_title}: {basis_label} by QPR quarter",
            "x": 0.02,
            "xanchor": "left",
        },
        height=455,
        margin={"l": 70, "r": 20, "t": 65, "b": 85},
        paper_bgcolor="white",
        plot_bgcolor="white",
        legend_title_text="Metric",
        hovermode="x unified",
        xaxis={
            "title": "QPR quarter",
            "tickangle": -45,
            "showgrid": False,
            "categoryorder": "array",
            "categoryarray": grouped["QPR Actual Quarter"].astype(str).tolist(),
        },
        yaxis={
            "title": basis_label + " (USD)",
            "tickprefix": "$",
            "tickformat": ",.2s",
            "gridcolor": "#e2e8f0",
            "zeroline": False,
        },
        font={"family": "Inter, Arial, sans-serif", "color": "#0f172a"},
    )
    return figure


def _coordinate_pairs(coordinates: Any):
    if not isinstance(coordinates, list):
        return
    if coordinates and isinstance(coordinates[0], (int, float)) and len(coordinates) >= 2:
        yield float(coordinates[0]), float(coordinates[1])
        return
    for item in coordinates:
        yield from _coordinate_pairs(item)


def _polygon_map_view(features: list[dict[str, Any]]) -> tuple[dict[str, float], float]:
    if not features or len(features) > 120:
        return {"lat": 38.2, "lon": -96.5}, 2.25
    points: list[tuple[float, float]] = []
    for feature in features:
        points.extend(_coordinate_pairs(feature.get("geometry", {}).get("coordinates", [])))
    if not points:
        return {"lat": 38.2, "lon": -96.5}, 2.25
    longitudes = [point[0] for point in points]
    latitudes = [point[1] for point in points]
    lon_span = max(longitudes) - min(longitudes)
    lat_span = max(latitudes) - min(latitudes)
    if lon_span > 80:
        return {"lat": 38.2, "lon": -96.5}, 2.25
    span = max(lon_span, lat_span * 1.6, 0.15)
    zoom = min(9.0, max(2.0, math.log2(300 / span)))
    return {
        "lat": (max(latitudes) + min(latitudes)) / 2,
        "lon": (max(longitudes) + min(longitudes)) / 2,
    }, zoom


def _point_map_view(latitudes: pd.Series, longitudes: pd.Series) -> tuple[dict[str, float], float]:
    lat = pd.to_numeric(latitudes, errors="coerce").dropna()
    lon = pd.to_numeric(longitudes, errors="coerce").dropna()
    if lat.empty or lon.empty or len(lat) > 120:
        return {"lat": 38.2, "lon": -96.5}, 2.25
    lon_span = float(lon.max() - lon.min())
    lat_span = float(lat.max() - lat.min())
    if lon_span > 80:
        return {"lat": 38.2, "lon": -96.5}, 2.25
    span = max(lon_span, lat_span * 1.6, 0.15)
    zoom = min(10.0, max(2.0, math.log2(300 / span)))
    return {"lat": float((lat.max() + lat.min()) / 2), "lon": float((lon.max() + lon.min()) / 2)}, zoom


def _map_grouped(result: FilterResult, metric: str) -> pd.DataFrame:
    frame = result.data.copy()
    frame["activity_key"] = (
        frame["Grant"].astype("string") + "|" + frame["Activity Number"].astype("string")
    )
    group_columns = [result.geography_id_col, result.geography_name_col]
    if result.map_type == "point":
        group_columns.extend(
            [result.geography_info["lat_col"], result.geography_info["lon_col"]]
        )
    grouped = (
        frame.groupby(group_columns, observed=True, as_index=False)
        .agg(
            amount=(metric, "sum"),
            records=("Grant", "size"),
            grants=("Grant", "nunique"),
            projects=("Project Title", "nunique"),
            activities=("activity_key", "nunique"),
            narrative_records=("has_narrative", "sum"),
        )
        .sort_values("amount", ascending=False)
    )
    grouped[result.geography_id_col] = grouped[result.geography_id_col].astype("string")
    grouped[result.geography_name_col] = grouped[result.geography_name_col].astype("string")
    grouped["narrative_share"] = np.where(
        grouped["records"] > 0,
        grouped["narrative_records"] / grouped["records"],
        0.0,
    )
    return grouped


def _color_parameters(values: np.ndarray) -> tuple[str, dict[str, float]]:
    finite = values[np.isfinite(values)]
    if finite.size == 0:
        return "Blues", {}
    minimum, maximum = float(finite.min()), float(finite.max())
    if minimum < 0 < maximum:
        bound = max(abs(minimum), abs(maximum), 1.0)
        return "RdBu", {"cmin": -bound, "cmax": bound, "cmid": 0.0}
    if math.isclose(minimum, maximum):
        padding = max(abs(minimum) * 0.05, 1.0)
        return "Blues", {"cmin": minimum - padding, "cmax": maximum + padding}
    return "Blues", {"cmin": minimum, "cmax": maximum}


def make_map_figure(
    result: FilterResult,
    geography_level: str,
    map_metric: str,
    panel_title: str,
) -> go.Figure:
    metric = map_metric if map_metric in METRIC_COLUMNS else DEFAULT_MAP_METRIC
    if result.data.empty:
        return _empty_figure(
            "Geographic distribution", "No mapped records match the current selections.", 510
        )

    grouped = _map_grouped(result, metric)
    if grouped.empty:
        return _empty_figure("Geographic distribution", "No geography could be aggregated.", 510)
    values = grouped["amount"].to_numpy(dtype=float)
    colorscale, color_parameters = _color_parameters(values)
    customdata = np.column_stack(
        [
            grouped[result.geography_name_col].astype(str),
            grouped["records"].astype(int),
            grouped["grants"].astype(int),
            grouped["projects"].astype(int),
            grouped["activities"].astype(int),
            grouped["narrative_share"].astype(float),
        ]
    )
    hovertemplate = (
        "<b>%{customdata[0]}</b><br>"
        + html.escape(metric)
        + ": $%{marker.color:,.0f}<br>Records: %{customdata[1]:,}<br>"
        + "Grants: %{customdata[2]:,}<br>Projects: %{customdata[3]:,}<br>"
        + "Activities: %{customdata[4]:,}<br>Narrative-linked: %{customdata[5]:.1%}<extra></extra>"
    )

    if result.map_type == "point":
        lat_col = result.geography_info["lat_col"]
        lon_col = result.geography_info["lon_col"]
        absolute = np.abs(values)
        maximum = float(absolute.max()) if len(absolute) else 0.0
        sizes = np.full(len(grouped), 10.0) if maximum <= 0 else 9 + 28 * np.sqrt(absolute / maximum)
        marker: dict[str, Any] = {
            "size": sizes,
            "color": values,
            "colorscale": colorscale,
            "showscale": True,
            "opacity": 0.82,
            "colorbar": {
                "title": "USD",
                "tickprefix": "$",
                "tickformat": ",.2s",
                "thickness": 14,
            },
            **color_parameters,
        }
        figure = go.Figure(
            go.Scattermap(
                lat=grouped[lat_col],
                lon=grouped[lon_col],
                mode="markers",
                marker=marker,
                customdata=customdata,
                hovertemplate=hovertemplate,
            )
        )
        center, zoom = _point_map_view(grouped[lat_col], grouped[lon_col])
    else:
        key = result.geography_info["geojson_key"]
        lookup = DATA.feature_lookup[key]
        features = [
            lookup[geoid]
            for geoid in grouped[result.geography_id_col].astype(str)
            if geoid in lookup
        ]
        valid_ids = {str(feature["properties"]["id"]) for feature in features}
        grouped = grouped[grouped[result.geography_id_col].astype(str).isin(valid_ids)]
        if grouped.empty:
            return _empty_figure(
                "Geographic distribution",
                "Mapped records were found, but no matching boundary features were available.",
                510,
            )
        # Rebuild custom data after boundary filtering.
        customdata = np.column_stack(
            [
                grouped[result.geography_name_col].astype(str),
                grouped["records"].astype(int),
                grouped["grants"].astype(int),
                grouped["projects"].astype(int),
                grouped["activities"].astype(int),
                grouped["narrative_share"].astype(float),
            ]
        )
        values = grouped["amount"].to_numpy(dtype=float)
        colorscale, color_parameters = _color_parameters(values)
        trace_kwargs: dict[str, Any] = {
            "geojson": {"type": "FeatureCollection", "features": features},
            "locations": grouped[result.geography_id_col],
            "z": values,
            "featureidkey": "properties.id",
            "colorscale": colorscale,
            "marker_line_color": "rgba(255,255,255,0.75)",
            "marker_line_width": 0.55,
            "customdata": customdata,
            "colorbar": {
                "title": "USD",
                "tickprefix": "$",
                "tickformat": ",.2s",
                "thickness": 14,
            },
            "hovertemplate": hovertemplate.replace("%{marker.color", "%{z"),
        }
        if "cmid" in color_parameters:
            trace_kwargs["zmid"] = color_parameters["cmid"]
        if "cmin" in color_parameters:
            trace_kwargs["zmin"] = color_parameters["cmin"]
        if "cmax" in color_parameters:
            trace_kwargs["zmax"] = color_parameters["cmax"]
        figure = go.Figure(go.Choroplethmap(**trace_kwargs))
        center, zoom = _polygon_map_view(features)

    figure.update_layout(
        title={
            "text": f"{panel_title}: {metric} by {result.geography_label}",
            "x": 0.02,
            "xanchor": "left",
        },
        height=510,
        margin={"l": 0, "r": 0, "t": 60, "b": 0},
        paper_bgcolor="white",
        map={"style": "carto-positron", "center": center, "zoom": zoom},
        font={"family": "Inter, Arial, sans-serif", "color": "#0f172a"},
        uirevision=f"{geography_level}-{','.join(grouped[result.geography_id_col].astype(str).head(20))}",
    )
    return figure


def _format_currency(value: float) -> str:
    sign = "-" if value < 0 else ""
    amount = abs(value)
    if amount >= 1_000_000_000:
        return f"{sign}${amount / 1_000_000_000:.2f}B"
    if amount >= 1_000_000:
        return f"{sign}${amount / 1_000_000:.2f}M"
    if amount >= 1_000:
        return f"{sign}${amount / 1_000:.1f}K"
    return f"{sign}${amount:,.0f}"


def make_kpi_html(result: FilterResult, map_metric: str) -> str:
    metric = map_metric if map_metric in METRIC_COLUMNS else DEFAULT_MAP_METRIC
    frame = result.data
    activity_count = (
        frame[["Grant", "Activity Number"]].drop_duplicates().shape[0] if not frame.empty else 0
    )
    narrative_share = float(frame["has_narrative"].mean()) if not frame.empty else 0.0
    total = float(frame[metric].sum()) if not frame.empty else 0.0
    mapping_note = (
        "Direct state assignment"
        if not result.geography_inferred
        else f"{result.mapped_records:,} of {result.pre_geography_records:,} pre-geography rows mapped"
    )
    cards = [
        ("Displayed records", f"{len(frame):,}", result.geography_label),
        ("Unique grants", f"{frame['Grant'].nunique():,}" if not frame.empty else "0", "Distinct HUD grants"),
        ("Unique activities", f"{activity_count:,}", "Grant + activity number"),
        ("Net selected metric", _format_currency(total), metric),
        ("Narrative-linked", f"{narrative_share:.1%}", "Exact-key nonempty narrative"),
        ("Mapping coverage", f"{result.mapping_coverage:.1%}", mapping_note),
    ]
    return '<div class="kpi-grid">' + "".join(
        f'<div class="kpi-card"><div class="kpi-label">{html.escape(label)}</div>'
        f'<div class="kpi-value">{html.escape(value)}</div><div class="kpi-note">{html.escape(note)}</div></div>'
        for label, value, note in cards
    ) + "</div>"


def narrative_table(result: FilterResult, limit: int = 40) -> tuple[pd.DataFrame, str]:
    columns = ["QPR quarter", "Grantee", "Activity title", "Activity type", "Narrative excerpt"]
    if result.data.empty:
        return pd.DataFrame(columns=columns), "No narratives are available for the current mapped selection."
    linked = result.data.loc[
        result.data["has_narrative"] & result.data["narrative_id"].notna(),
        ["narrative_id", "quarter_order"],
    ].drop_duplicates("narrative_id")
    total = len(linked)
    if total == 0:
        return pd.DataFrame(columns=columns), "No exact-key, nonempty narratives are linked to these records."
    top_ids = (
        linked.sort_values(["quarter_order", "narrative_id"], ascending=False)
        .head(limit)["narrative_id"]
        .astype("int64")
        .tolist()
    )
    narratives = DATA.fetch_narratives(top_ids)
    if narratives.empty:
        return pd.DataFrame(columns=columns), "Narrative IDs were present, but the runtime narrative index returned no rows."
    narratives["Narrative excerpt"] = narratives["narrative_text"].astype("string").map(
        lambda text: str(text) if len(str(text)) <= 1400 else str(text)[:1397].rstrip() + "..."
    )
    display = narratives.rename(
        columns={
            "QPR Report Quarter": "QPR quarter",
            "Activity Title": "Activity title",
            "Activity Type": "Activity type",
        }
    )[["QPR quarter", "Grantee", "Activity title", "Activity type", "Narrative excerpt"]]
    status = f"Showing the {min(limit, total):,} most recent narrative records out of {total:,} linked records."
    return display, status


def _method_summary(result: FilterResult) -> str:
    method_col = result.geography_info.get("method_col")
    if not method_col or result.data.empty or method_col not in result.data:
        return ""
    counts = result.data[method_col].dropna().astype("string").value_counts().head(4)
    if counts.empty:
        return ""
    return "; ".join(f"{method}: {count:,}" for method, count in counts.items())


def make_status_html(result: FilterResult, geography_level: str, geography_value: Any) -> str:
    selected_geography = _valid_value(geography_value)
    geography_text = (
        "all mapped geographies"
        if selected_geography == ALL
        else f"selected geography ID {selected_geography}"
    )
    if result.map_type == "point":
        interpretation = (
            "City/place symbols are matched gazetteer points, not municipal boundary polygons. "
            "County values derived from a city use that place's listed primary county."
        )
    elif result.geography_label.startswith("County"):
        interpretation = (
            "County coverage combines direct county text and city-derived primary counties; unmatched rows are excluded."
        )
    elif result.geography_label.startswith("2010"):
        interpretation = (
            "Urban areas are secondary Census statistical geographies linked through matched city points or conservative locality text."
        )
    else:
        interpretation = "State geography is assigned directly from Grantee State and covers all dashboard finance rows."
    methods = _method_summary(result)
    method_text = f" Match methods in displayed data: {methods}." if methods else ""
    return (
        '<div class="analysis-note"><b>Analysis scope:</b> '
        + html.escape(f"{geography_level}; {geography_text}. {interpretation}{method_text}")
        + "</div>"
    )


def render_panel(
    selections: dict[str, Any],
    selected_metrics: list[str] | None,
    show_narrative: bool,
    geography_level: str,
    geography_value: Any,
    map_metric: str,
    plot_basis: str,
    panel_title: str,
):
    result = filter_finance(selections, show_narrative, geography_level, geography_value)
    kpis = make_kpi_html(result, map_metric)
    map_figure = make_map_figure(result, geography_level, map_metric, panel_title)
    timeline = make_timeline_figure(result, selected_metrics, plot_basis, panel_title)
    narratives, narrative_status = narrative_table(result)
    status = make_status_html(result, geography_level, geography_value)
    return kpis, status, map_figure, timeline, narratives, narrative_status


def selection_context(
    selections: dict[str, Any],
    selected_metrics: list[str] | None,
    show_narrative: bool,
    geography_level: str,
    geography_value: Any,
    map_metric: str,
    plot_basis: str,
) -> dict[str, Any]:
    context = {
        FILTER_LABEL[column]: _valid_value(selections.get(column, ALL)) for column in FILTER_ORDER
    }
    context.update(
        {
            "Only records with narratives": bool(show_narrative),
            "Geography level": geography_level,
            "Geography ID": _valid_value(geography_value),
            "Selected plot metrics": [
                metric for metric in (selected_metrics or []) if metric in METRIC_COLUMNS
            ],
            "Map metric": map_metric if map_metric in METRIC_COLUMNS else DEFAULT_MAP_METRIC,
            "Plot basis": plot_basis,
        }
    )
    return context


def _safe_stem(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("_")
    return cleaned[:80] or "dashboard_export"


def _cleanup_exports(max_age_hours: int = 24, max_files: int = 120) -> None:
    paths = sorted(
        [path for path in EXPORT_DIR.iterdir() if path.is_file()],
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    cutoff = time.time() - max_age_hours * 3600
    for index, path in enumerate(paths):
        if index >= max_files or path.stat().st_mtime < cutoff:
            try:
                path.unlink()
            except OSError:
                pass


def _aggregate_tables(
    result: FilterResult, metrics: list[str]
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    frame = result.data.copy()
    id_col, name_col = result.geography_id_col, result.geography_name_col
    base_columns = [
        "QPR Actual Quarter",
        "Geography Level",
        "Geography ID",
        "Geography Name",
        "Record Count",
        "Unique Grants",
        "Unique Projects",
        "Unique Activities",
        "Narrative-linked Records",
    ]
    if frame.empty:
        return (
            pd.DataFrame(columns=base_columns),
            pd.DataFrame(columns=base_columns[1:]),
            pd.DataFrame(columns=["Match Method", "Match Confidence", "Record Count", "Unique Activities"]),
        )

    frame["activity_key"] = (
        frame["Grant"].astype("string") + "|" + frame["Activity Number"].astype("string")
    )
    geography_keys = [id_col, name_col]
    if result.map_type == "point":
        geography_keys.extend(
            [result.geography_info["lat_col"], result.geography_info["lon_col"]]
        )
    named: dict[str, tuple[str, str]] = {
        "Record Count": ("Grant", "size"),
        "Unique Grants": ("Grant", "nunique"),
        "Unique Projects": ("Project Title", "nunique"),
        "Unique Activities": ("activity_key", "nunique"),
        "Narrative-linked Records": ("has_narrative", "sum"),
    }
    for metric in metrics:
        named[f"{metric} - Quarterly net"] = (metric, "sum")
    quarterly = (
        frame.groupby(
            ["quarter_order", "QPR Actual Quarter", *geography_keys],
            observed=True,
            as_index=False,
        )
        .agg(**named)
        .sort_values([name_col, "quarter_order"])
    )
    for metric in metrics:
        quarterly_column = f"{metric} - Quarterly net"
        quarterly[f"{metric} - Cumulative net"] = quarterly.groupby(
            id_col, observed=True
        )[quarterly_column].cumsum()
    quarterly.insert(2, "Geography Level", result.geography_label)
    rename = {id_col: "Geography ID", name_col: "Geography Name"}
    if result.map_type == "point":
        rename[result.geography_info["lat_col"]] = "Latitude"
        rename[result.geography_info["lon_col"]] = "Longitude"
    quarterly = quarterly.rename(columns=rename).drop(columns=["quarter_order"])

    overall_named = {name.replace("Quarterly net", "Net total"): aggregation for name, aggregation in named.items()}
    overall = frame.groupby(geography_keys, observed=True, as_index=False).agg(**overall_named)
    overall.insert(0, "Geography Level", result.geography_label)
    overall = overall.rename(columns=rename).sort_values(
        f"{metrics[0]} - Net total" if metrics else "Record Count", ascending=False
    )

    method_col = result.geography_info.get("method_col")
    confidence_col = result.geography_info.get("confidence_col")
    if method_col and method_col in frame:
        method_keys = [method_col]
        if confidence_col and confidence_col in frame:
            method_keys.append(confidence_col)
        match_summary = (
            frame.groupby(method_keys, observed=True, dropna=False, as_index=False)
            .agg(
                **{
                    "Record Count": ("Grant", "size"),
                    "Unique Activities": ("activity_key", "nunique"),
                    "Narrative-linked Records": ("has_narrative", "sum"),
                    **{f"{metric} - Net total": (metric, "sum") for metric in metrics},
                }
            )
            .rename(
                columns={
                    method_col: "Match Method",
                    **({confidence_col: "Match Confidence"} if confidence_col else {}),
                }
            )
            .sort_values("Record Count", ascending=False)
        )
    else:
        match_summary = pd.DataFrame(
            [
                {
                    "Match Method": "direct-state-assignment",
                    "Match Confidence": "high",
                    "Record Count": len(frame),
                    "Unique Activities": frame["activity_key"].nunique(),
                    "Narrative-linked Records": int(frame["has_narrative"].sum()),
                    **{f"{metric} - Net total": float(frame[metric].sum()) for metric in metrics},
                }
            ]
        )
    return quarterly, overall, match_summary


def build_aggregate_package(
    selections: dict[str, Any],
    selected_metrics: list[str] | None,
    show_narrative: bool,
    geography_level: str,
    geography_value: Any,
    map_metric: str,
    plot_basis: str,
    panel_title: str,
) -> str:
    _cleanup_exports()
    result = filter_finance(selections, show_narrative, geography_level, geography_value)
    metrics = [metric for metric in (selected_metrics or []) if metric in METRIC_COLUMNS]
    if map_metric in METRIC_COLUMNS and map_metric not in metrics:
        metrics.append(map_metric)
    if not metrics:
        metrics = list(DEFAULT_METRICS)
    quarterly, overall, match_summary = _aggregate_tables(result, metrics)
    context = selection_context(
        selections,
        selected_metrics,
        show_narrative,
        geography_level,
        geography_value,
        map_metric,
        plot_basis,
    )
    coverage = {
        "Pre-geography records": result.pre_geography_records,
        "Mapped records before a single-geography restriction": result.mapped_records,
        "Mapping coverage": result.mapping_coverage,
        "Displayed records after all restrictions": len(result.data),
    }

    token = uuid.uuid4().hex[:10]
    zip_path = EXPORT_DIR / f"{_safe_stem(panel_title.lower())}_aggregate_{token}.zip"
    with tempfile.TemporaryDirectory(prefix="dashboard_export_") as temporary:
        temporary_dir = Path(temporary)
        quarterly.to_csv(temporary_dir / "aggregate_by_quarter_and_geography.csv", index=False)
        overall.to_csv(temporary_dir / "aggregate_by_geography.csv", index=False)
        match_summary.to_csv(temporary_dir / "geography_match_summary.csv", index=False)
        (temporary_dir / "filter_context.json").write_text(
            json.dumps({"filters": context, "coverage": coverage}, indent=2), encoding="utf-8"
        )
        readme = (
            "DISASTER DASHBOARD AGGREGATE EXPORT\n"
            "===================================\n\n"
            "This ZIP contains aggregate analytical output only. It does not contain raw financial rows or raw narrative text.\n\n"
            "Files:\n"
            "- aggregate_by_quarter_and_geography.csv: quarterly net and cumulative net values.\n"
            "- aggregate_by_geography.csv: totals over the selected time/filter scope.\n"
            "- geography_match_summary.csv: matching method and confidence counts.\n"
            "- filter_context.json: exact filter choices and mapping coverage.\n\n"
            "Quarterly fields sum source QPR transactions. Cumulative fields are chronological net cumulative sums and may decline after reversals, deobligations, or corrections.\n\n"
            + DATA.metadata.get("geography_note", "")
            + "\n\n"
            + DATA.metadata.get("narrative_join_note", "")
        )
        (temporary_dir / "README.txt").write_text(readme, encoding="utf-8")
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(temporary_dir.iterdir()):
                archive.write(path, path.name)
    return str(zip_path)


def export_figure_html(
    figure_kind: str,
    selections: dict[str, Any],
    selected_metrics: list[str] | None,
    show_narrative: bool,
    geography_level: str,
    geography_value: Any,
    map_metric: str,
    plot_basis: str,
    panel_title: str,
) -> str:
    _cleanup_exports()
    result = filter_finance(selections, show_narrative, geography_level, geography_value)
    figure = (
        make_map_figure(result, geography_level, map_metric, panel_title)
        if figure_kind == "map"
        else make_timeline_figure(result, selected_metrics, plot_basis, panel_title)
    )
    token = uuid.uuid4().hex[:10]
    path = EXPORT_DIR / f"{_safe_stem(panel_title.lower())}_{figure_kind}_{token}.html"
    pio.write_html(
        figure,
        file=str(path),
        include_plotlyjs=True,
        full_html=True,
        config={
            "displaylogo": False,
            "responsive": True,
            "toImageButtonOptions": {"format": "png", "scale": 2},
        },
        auto_open=False,
    )
    return str(path)
