from __future__ import annotations

import os
from typing import Any, Callable

import gradio as gr

from dashboard.config import (
    ALL,
    DEFAULT_GEOGRAPHY_LEVEL,
    DEFAULT_MAP_METRIC,
    DEFAULT_METRICS,
    EXPORT_DIR,
    FILTER_COLUMNS,
    GEOGRAPHY_LEVELS,
    METRIC_COLUMNS,
)
from dashboard.core import (
    FILTER_ORDER,
    build_aggregate_package,
    build_hierarchy_updates,
    export_figure_html,
    render_panel,
)
from dashboard.data_store import DATA

CSS = r"""
:root {
  --bg: #f3f6fa;
  --surface: #ffffff;
  --ink: #0f172a;
  --muted: #64748b;
  --line: #dbe4ef;
  --panel1: #0f766e;
  --panel2: #7c3aed;
  --shadow: 0 10px 30px rgba(15, 23, 42, 0.08);
}
.gradio-container {
  max-width: 1920px !important;
  margin: 0 auto !important;
  background: var(--bg) !important;
  color: var(--ink) !important;
}
#page-header {
  padding: 24px 26px 18px 26px;
  border: 1px solid var(--line);
  border-radius: 18px;
  background: linear-gradient(135deg, #ffffff 0%, #f1f5ff 55%, #eefbf7 100%);
  box-shadow: var(--shadow);
  margin-bottom: 16px;
}
#page-header h1 { margin: 0 0 6px 0; font-size: 29px; letter-spacing: -0.02em; }
#page-header p { margin: 3px 0; color: var(--muted); font-size: 14px; line-height: 1.55; }
.data-badges { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
.data-badge {
  background: rgba(255,255,255,0.88);
  border: 1px solid #cbd5e1;
  border-radius: 999px;
  padding: 6px 10px;
  font-size: 12px;
  color: #334155;
  font-weight: 650;
}
.panel-shell {
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 18px;
  box-shadow: var(--shadow);
  padding: 12px 14px 18px 14px;
  min-width: 0;
}
.panel-one { border-top: 5px solid var(--panel1); }
.panel-two { border-top: 5px solid var(--panel2); }
.panel-heading { display: flex; align-items: center; justify-content: space-between; padding: 4px 4px 10px 4px; }
.panel-heading h2 { margin: 0; font-size: 21px; }
.panel-heading p { margin: 3px 0 0 0; color: var(--muted); font-size: 12px; }
.panel-pill { color: white; border-radius: 999px; padding: 5px 10px; font-size: 11px; font-weight: 700; }
.panel-one .panel-pill { background: var(--panel1); }
.panel-two .panel-pill { background: var(--panel2); }
.filter-accordion { border-radius: 14px !important; border-color: var(--line) !important; }
.filter-accordion > .label-wrap { font-weight: 700 !important; }
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 9px;
  margin: 12px 0 10px 0;
}
.kpi-card {
  border: 1px solid var(--line);
  border-radius: 12px;
  padding: 10px 11px;
  background: linear-gradient(180deg, #ffffff, #f8fafc);
  min-height: 84px;
}
.kpi-label { color: var(--muted); font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: .035em; }
.kpi-value { color: var(--ink); font-size: 21px; font-weight: 760; margin-top: 4px; white-space: nowrap; }
.kpi-note { color: #64748b; font-size: 10px; margin-top: 3px; line-height: 1.25; }
.analysis-note {
  border-left: 4px solid #94a3b8;
  background: #f8fafc;
  border-radius: 8px;
  padding: 9px 11px;
  color: #475569;
  font-size: 11.5px;
  line-height: 1.45;
  margin: 5px 0 10px 0;
}
.plot-card { border: 1px solid var(--line) !important; border-radius: 14px !important; overflow: hidden; background: white; }
.download-row { margin: 5px 0 9px 0; }
.download-row button { font-size: 12px !important; }
.narrative-status { color: var(--muted); font-size: 12px; padding: 4px 1px 8px 1px; }
#method-note, #attribution-note {
  margin-top: 16px;
  border: 1px solid var(--line);
  border-radius: 14px;
  background: #ffffff;
  padding: 12px 16px;
  color: #475569;
  font-size: 12px;
  line-height: 1.55;
}
#attribution-note { margin-top: 9px; }
#attribution-note a { color: #0f766e; font-weight: 700; }
footer { display: none !important; }
@media (max-width: 1200px) {
  .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 850px) {
  .kpi-grid { grid-template-columns: 1fr 1fr; }
  #page-header h1 { font-size: 23px; }
}
"""


def header_html() -> str:
    metadata = DATA.metadata
    return f"""
    <div id="page-header">
      <h1>🌪️ Disaster Dashboard: Hierarchical Dropdowns &amp; Narrative Filtering</h1>
      <p>Compare two independent scenarios across seven linked filters; map financial activity by state, enhanced county/county-equivalent, matched city/place point, or 2010 Census urban area; review exact-key narratives; and export aggregate data and interactive figures.</p>
      <p><b>Geographic interpretation:</b> state assignment is direct. Enhanced county coverage combines direct county text and the primary county of a conservatively matched city/place. City symbols are point locations—not municipal boundary polygons—and carry auditable method and confidence fields.</p>
      <div class="data-badges">
        <span class="data-badge">{metadata['dashboard_finance_rows']:,} quarter-level finance records</span>
        <span class="data-badge">{metadata['finance_rows_with_narrative']:,} narrative-linked records</span>
        <span class="data-badge">State coverage {metadata['state_mapping_coverage_pct']:.1f}%</span>
        <span class="data-badge">Enhanced county coverage {metadata['county_enhanced_row_coverage_pct']:.1f}%</span>
        <span class="data-badge">Matched city/place coverage {metadata['city_matched_row_coverage_pct']:.1f}%</span>
        <span class="data-badge">Urban-area coverage {metadata['urban_area_row_coverage_pct']:.1f}%</span>
        <span class="data-badge">{metadata['quarter_min']}–{metadata['quarter_max']}</span>
      </div>
    </div>
    """


def panel_heading(panel_number: int) -> str:
    return f"""
    <div class="panel-heading">
      <div><h2>Panel {panel_number}</h2><p>Independent comparison scenario</p></div>
      <span class="panel-pill">SCENARIO {panel_number}</span>
    </div>
    """


def initial_hierarchy():
    values = {column: ALL for column in FILTER_ORDER}
    return build_hierarchy_updates(
        values=values,
        show_narrative=False,
        geography_level=DEFAULT_GEOGRAPHY_LEVEL,
        geography_value=ALL,
        trigger="initial",
    )


INITIAL_OPTIONS, INITIAL_VALUES, INITIAL_GEO_CHOICES, INITIAL_GEO_VALUE = initial_hierarchy()


def create_panel(panel_number: int) -> dict[str, Any]:
    accent_class = "panel-one" if panel_number == 1 else "panel-two"
    components: dict[str, Any] = {}
    with gr.Column(elem_classes=["panel-shell", accent_class], min_width=580):
        gr.HTML(panel_heading(panel_number))
        with gr.Accordion(
            "Filters and display settings", open=True, elem_classes=["filter-accordion"]
        ):
            components["show_narrative"] = gr.Checkbox(
                label="Only show records with nonempty narratives",
                value=False,
                info="Uses an exact Grant + Activity Number + QPR quarter link.",
            )
            gr.Markdown(
                "Project and activity-level option lists populate after a grantee is selected; Activity Title populates after a project, responsible organization, or activity type is selected.",
                elem_classes=["small-help"],
            )
            with gr.Row():
                components["Year"] = gr.Dropdown(
                    choices=INITIAL_OPTIONS["Year"],
                    value=INITIAL_VALUES["Year"],
                    label="1. Year",
                )
                components["Disaster Type"] = gr.Dropdown(
                    choices=INITIAL_OPTIONS["Disaster Type"],
                    value=INITIAL_VALUES["Disaster Type"],
                    label="2. Disaster Type",
                )
            with gr.Row():
                components["Grantee"] = gr.Dropdown(
                    choices=INITIAL_OPTIONS["Grantee"],
                    value=INITIAL_VALUES["Grantee"],
                    label="3. Grantee",
                )
                components["Project Title"] = gr.Dropdown(
                    choices=INITIAL_OPTIONS["Project Title"],
                    value=INITIAL_VALUES["Project Title"],
                    label="4. Project",
                )
            with gr.Row():
                components["Activity Responsible Org"] = gr.Dropdown(
                    choices=INITIAL_OPTIONS["Activity Responsible Org"],
                    value=INITIAL_VALUES["Activity Responsible Org"],
                    label="5. Activity Responsible Org",
                )
                components["Activity Type"] = gr.Dropdown(
                    choices=INITIAL_OPTIONS["Activity Type"],
                    value=INITIAL_VALUES["Activity Type"],
                    label="6. Activity Type",
                )
            components["Activity Title"] = gr.Dropdown(
                choices=INITIAL_OPTIONS["Activity Title"],
                value=INITIAL_VALUES["Activity Title"],
                label="7. Activity Title",
            )
            with gr.Row():
                components["geography_level"] = gr.Dropdown(
                    choices=list(GEOGRAPHY_LEVELS),
                    value=DEFAULT_GEOGRAPHY_LEVEL,
                    label="Geographic level",
                )
                components["geography_value"] = gr.Dropdown(
                    choices=INITIAL_GEO_CHOICES,
                    value=INITIAL_GEO_VALUE,
                    label="Geographic scope",
                    info="Choose All or one mapped geography.",
                )
            components["selected_metrics"] = gr.CheckboxGroup(
                choices=METRIC_COLUMNS,
                value=DEFAULT_METRICS,
                label="Financial metrics shown in the funding plot",
                show_select_all=True,
            )
            with gr.Row():
                components["map_metric"] = gr.Dropdown(
                    choices=METRIC_COLUMNS,
                    value=DEFAULT_MAP_METRIC,
                    label="Single metric used to color the map",
                )
                components["plot_basis"] = gr.Radio(
                    choices=["Cumulative", "Quarterly"],
                    value="Cumulative",
                    label="Funding plot basis",
                )

        components["kpis"] = gr.HTML()
        components["status"] = gr.HTML()
        components["map_plot"] = gr.Plot(
            label="Geographic distribution", elem_classes=["plot-card"]
        )
        components["timeline_plot"] = gr.Plot(
            label="Funding over time", elem_classes=["plot-card"]
        )

        with gr.Row(elem_classes=["download-row"]):
            components["aggregate_download"] = gr.DownloadButton(
                "Download aggregate package", variant="primary", size="sm"
            )
            components["timeline_download"] = gr.DownloadButton(
                "Download funding plot (HTML)", size="sm"
            )
            components["map_download"] = gr.DownloadButton(
                "Download map (HTML)", size="sm"
            )

        with gr.Accordion("Linked narrative records", open=False):
            components["narrative_status"] = gr.Markdown(
                elem_classes=["narrative-status"]
            )
            components["narratives"] = gr.Dataframe(
                headers=[
                    "QPR quarter",
                    "Grantee",
                    "Activity title",
                    "Activity type",
                    "Narrative excerpt",
                ],
                datatype=["str", "str", "str", "str", "str"],
                interactive=False,
                wrap=True,
                max_height=520,
                column_widths=[95, 145, 190, 190, 520],
                buttons=["fullscreen", "copy"],
                show_search="search",
            )
    return components


def component_inputs(panel: dict[str, Any]) -> list[Any]:
    return [
        *[panel[column] for column in FILTER_ORDER],
        panel["selected_metrics"],
        panel["show_narrative"],
        panel["geography_level"],
        panel["geography_value"],
        panel["map_metric"],
        panel["plot_basis"],
    ]


def unpack_inputs(
    args: tuple[Any, ...]
) -> tuple[dict[str, Any], list[str], bool, str, Any, str, str]:
    filter_values = args[: len(FILTER_ORDER)]
    selections = dict(zip(FILTER_ORDER, filter_values))
    selected_metrics, show_narrative, geography_level, geography_value, map_metric, plot_basis = args[
        len(FILTER_ORDER) :
    ]
    return (
        selections,
        selected_metrics or [],
        bool(show_narrative),
        geography_level or DEFAULT_GEOGRAPHY_LEVEL,
        geography_value or ALL,
        map_metric or DEFAULT_MAP_METRIC,
        plot_basis or "Cumulative",
    )


def make_render_callback(panel_number: int) -> Callable[..., Any]:
    def callback(*args):
        selections, metrics, narrative, level, geography, map_metric, basis = unpack_inputs(args)
        return render_panel(
            selections,
            metrics,
            narrative,
            level,
            geography,
            map_metric,
            basis,
            f"Panel {panel_number}",
        )

    return callback


def make_hierarchy_callback(trigger: str) -> Callable[..., Any]:
    def callback(*args):
        filter_values = args[: len(FILTER_ORDER)]
        show_narrative, geography_level, geography_value = args[len(FILTER_ORDER) :]
        selections = dict(zip(FILTER_ORDER, filter_values))
        options, normalized, geography_choices, normalized_geography = build_hierarchy_updates(
            selections,
            bool(show_narrative),
            geography_level or DEFAULT_GEOGRAPHY_LEVEL,
            geography_value or ALL,
            trigger,
        )
        updates = [
            gr.update(choices=options[column], value=normalized[column])
            for column in FILTER_ORDER
        ]
        updates.append(
            gr.update(choices=geography_choices, value=normalized_geography)
        )
        return tuple(updates)

    return callback


def make_aggregate_callback(panel_number: int) -> Callable[..., str]:
    def callback(*args):
        selections, metrics, narrative, level, geography, map_metric, basis = unpack_inputs(args)
        return build_aggregate_package(
            selections,
            metrics,
            narrative,
            level,
            geography,
            map_metric,
            basis,
            f"Panel {panel_number}",
        )

    return callback


def make_figure_export_callback(panel_number: int, kind: str) -> Callable[..., str]:
    def callback(*args):
        selections, metrics, narrative, level, geography, map_metric, basis = unpack_inputs(args)
        return export_figure_html(
            kind,
            selections,
            metrics,
            narrative,
            level,
            geography,
            map_metric,
            basis,
            f"Panel {panel_number}",
        )

    return callback


def wire_panel(panel: dict[str, Any], panel_number: int, demo: gr.Blocks) -> None:
    hierarchy_inputs = [
        *[panel[column] for column in FILTER_ORDER],
        panel["show_narrative"],
        panel["geography_level"],
        panel["geography_value"],
    ]
    hierarchy_outputs = [
        *[panel[column] for column in FILTER_ORDER],
        panel["geography_value"],
    ]
    render_inputs = component_inputs(panel)
    render_outputs = [
        panel["kpis"],
        panel["status"],
        panel["map_plot"],
        panel["timeline_plot"],
        panel["narratives"],
        panel["narrative_status"],
    ]
    render_callback = make_render_callback(panel_number)

    trigger_components = {
        panel["show_narrative"]: "show_narrative",
        panel["geography_level"]: "geography_level",
        **{panel[column]: column for column in FILTER_ORDER},
    }
    for component, trigger in trigger_components.items():
        dependency = component.change(
            fn=make_hierarchy_callback(trigger),
            inputs=hierarchy_inputs,
            outputs=hierarchy_outputs,
            show_progress="hidden",
            trigger_mode="always_last",
        )
        dependency.then(
            fn=render_callback,
            inputs=render_inputs,
            outputs=render_outputs,
            show_progress="minimal",
            trigger_mode="always_last",
        )

    for component in [
        panel["geography_value"],
        panel["selected_metrics"],
        panel["map_metric"],
        panel["plot_basis"],
    ]:
        component.change(
            fn=render_callback,
            inputs=render_inputs,
            outputs=render_outputs,
            show_progress="minimal",
            trigger_mode="always_last",
        )

    panel["aggregate_download"].click(
        fn=make_aggregate_callback(panel_number),
        inputs=render_inputs,
        outputs=panel["aggregate_download"],
        show_progress="minimal",
    )
    panel["timeline_download"].click(
        fn=make_figure_export_callback(panel_number, "timeline"),
        inputs=render_inputs,
        outputs=panel["timeline_download"],
        show_progress="minimal",
    )
    panel["map_download"].click(
        fn=make_figure_export_callback(panel_number, "map"),
        inputs=render_inputs,
        outputs=panel["map_download"],
        show_progress="minimal",
    )

    demo.load(
        fn=render_callback,
        inputs=render_inputs,
        outputs=render_outputs,
        show_progress="minimal",
    )


THEME = gr.themes.Soft(
    primary_hue="teal",
    secondary_hue="violet",
    neutral_hue="slate",
    radius_size="lg",
    text_size="md",
)


with gr.Blocks(title="Disaster Dashboard") as demo:
    gr.HTML(header_html())
    with gr.Row(equal_height=False):
        panel1 = create_panel(1)
        panel2 = create_panel(2)

    gr.HTML(
        """
        <div id="method-note"><b>Data and export notes.</b> Financial values are source-quarter transactions, so cumulative curves are chronological cumulative sums and may decline when a reversal, correction, or deobligation occurs. Aggregate downloads contain quarter-by-geography summaries, geography totals, match-method summaries, filter context, and methodology notes—never raw financial rows or raw narrative text. Plotly charts retain the camera control for browser-side PNG export.</div>
        <div id="attribution-note"><b>City/place data attribution.</b> City/place coordinates and primary-county attributes are derived from the user-supplied <a href="https://simplemaps.com/data/us-cities" target="_blank" rel="noopener noreferrer">SimpleMaps U.S. Cities database</a>. Census cartographic boundary files provide the state, county, and 2010 urban-area polygons.</div>
        """
    )

    wire_panel(panel1, 1, demo)
    wire_panel(panel2, 2, demo)


demo.queue(max_size=64, default_concurrency_limit=2)


def _optional_auth() -> tuple[str, str] | None:
    username = os.getenv("DASHBOARD_USERNAME", "").strip()
    password = os.getenv("DASHBOARD_PASSWORD", "").strip()
    return (username, password) if username and password else None


if __name__ == "__main__":
    port = int(os.getenv("PORT", "7860"))
    demo.launch(
        server_name=os.getenv("SERVER_NAME", "0.0.0.0"),
        server_port=port,
        auth=_optional_auth(),
        show_error=True,
        allowed_paths=[str(EXPORT_DIR)],
        footer_links=[],
        max_threads=int(os.getenv("MAX_THREADS", "20")),
        ssr_mode=False,
        theme=THEME,
        css=CSS,
    )
