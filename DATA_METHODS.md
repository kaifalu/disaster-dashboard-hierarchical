# Data preparation and geographic matching methods

## Source tables

The analytical workflow combines one quarter-level financial table, two
narrative files, 2018 Census state and county/county-equivalent cartographic
boundaries, the 2010 Census urban-area cartographic layer, and the supplied U.S.
cities/place file.

## Financial records

The source financial table has 130,605 rows. A total of 128,382 rows have a
recognized QPR quarter and are used by the dashboard. The 2,223 source summary
rows without a valid quarter are excluded from time-series and map analyses.
Dollar fields are parsed as numeric quarter transactions. Cumulative lines are
chronological cumulative net sums; corrections, reversals, or deobligations can
therefore produce downward movement.

## Narrative linking

The two narrative files contain 206,073 source rows, of which 174,200 contain a
nonempty activity narrative. Narratives are linked to financial records using
an exact three-field key:

1. Grant
2. Activity Number
3. QPR quarter

This links 95,530 financial rows, or 74.41% of the dashboard's quarter-level
records. The narrative-only filter never uses approximate text matching.

## State assignment

State or territory is assigned from `Grantee State`. Missing state values are
recovered only when the Grant identifier contains a recognized two-digit state
or territory FIPS component. State coverage is 100.00%.

## Direct county/county-equivalent matching

Within the already assigned state, the matcher searches the Grantee, Activity
Responsible Organization, Activity Title, and Project Title for a Census county
or county-equivalent name accompanied by the appropriate legal type, including
county, parish, borough, census area, municipality, municipio, district, or
independent city where applicable. Longest exact token matches are ranked by
source reliability and supporting evidence.

Direct county text maps 31.12% of financial rows and 28.63% of activities.

## City/place matching

The matcher uses state-constrained aliases from the supplied U.S. cities file.
It does not send text to an external geocoder. Accepted evidence includes:

- an exact local-government grantee name;
- explicit structures such as `City of`, `Town of`, or `Village of`;
- an exact locality organization;
- a locality followed by a recognized authority/department structure;
- a clearly delimited activity-title or project-title segment.

Generic and ambiguous terms are blocked unless stronger structure or population
evidence exists. Candidates are ranked by source, method, alias length,
population, incorporation status, and duplicate-name ambiguity. A city candidate
that conflicts with an explicitly named county in the same activity is rejected.

Each accepted match records:

- source field;
- method;
- evidence score;
- confidence;
- matched alias;
- ambiguity flag;
- coordinates;
- city-file primary county.

The final city/place point match covers 37.39% of financial rows and 39.47% of
activities. There are 5,837 high-confidence and 538 medium-confidence activity
matches.

## Enhanced county matching

When no direct county is found but a city/place is accepted, the city file's
primary county is used as a medium-confidence county approximation. Direct
county evidence always takes precedence. City-derived primary county adds
34.56 percentage points of row coverage. Combined enhanced county coverage is
65.68% of financial rows and 64.92% of activities.

A city-derived county can be imperfect when a municipality or populated place
spans multiple counties. The `county_match_basis` field distinguishes
`direct-text` from `city-primary-county` so users can filter or audit it.

## Urban-area linkage

Matched city/place coordinates are spatially joined to the supplied 2010 Census
urban-area polygons. Conservative text-based urban-area matches are retained
when point linkage is unavailable and evidence is sufficient. Urban-area
coverage is 29.69% of financial rows and 31.34% of activities.

The urban-area layer is not presented as municipal geography.

## QA and review outputs

- `activity_geography_crosswalk.csv.gz`: one record per Grant + Activity Number.
- `geography_match_review.csv.gz`: crosswalk plus finance record counts and
  quarter range.
- `unmatched_activity_geographies.csv.gz`: activities with neither county nor
  city/place match.
- `city_matches_requiring_review.csv`: medium-confidence or ambiguous city
  matches.
- `geography_coverage_summary.csv`: row- and activity-level coverage.
- `geography_match_method_summary.csv`: match counts by method.
- `metadata.json`: totals, coverage, method counts, notes, and SHA-256 hashes.

## Reproducibility

The `scripts/prepare_data.py` process writes all runtime and QA products. It
stores SHA-256 digests for all seven source inputs in `metadata.json`, enabling
verification that a rebuild used the same files.
