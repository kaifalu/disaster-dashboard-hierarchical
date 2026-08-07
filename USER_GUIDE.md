# Dashboard user guide

## Comparing two scenarios

Panel 1 and Panel 2 are independent. Set different filters in each panel to
compare years, disasters, grantees, projects, organizations, activity types,
activities, geographic levels, geographic scopes, dollar measures, and plot
basis.

## Hierarchical filters

The seven filters update downstream option lists. To keep the web page light,
project- and activity-level option lists populate after a grantee is selected.
Activity Title populates after at least one narrower project, responsible
organization, or activity type choice is made.

## Narrative-only filter

Selecting **Only show records with nonempty narratives** retains financial rows
with an exact narrative match for the same Grant, Activity Number, and QPR
quarter. The narrative accordion displays up to 40 recent linked records.

## Geographic levels

- **State:** direct assignment and full coverage.
- **County/county-equivalent:** direct county text plus city-primary-county
  inference; consult coverage and method summaries.
- **City/populated place:** matched point locations from the supplied cities
  file, not city-boundary polygons.
- **2010 Census urban area:** secondary Census urban-area polygons.

Choosing a specific geographic scope filters the map, plot, KPIs, narratives,
and aggregate download consistently.

## Financial measures

Select one or more measures for the funding plot. Choose one measure for map
coloring. Quarterly mode displays quarter transactions; Cumulative mode displays
chronological cumulative net sums.

## Downloads

- **Aggregate package:** ZIP containing time/geography summaries, geography
  totals, match-method summaries, selection context, and methodology notes.
- **Funding plot:** interactive Plotly HTML.
- **Map:** interactive Plotly HTML.

The Plotly mode bar also provides browser-side image export.
