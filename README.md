# Mount Pleasant transit safety mini-analysis

This plain Python script counts VPD incidents within an inclusive 200 metres of each Mount Pleasant boarding stop for 2021–2025. It produces incident counts, not estimates of passenger risk. Results of the real run are at the end of this file.

**Interactive map (250 m):** https://herman-li-dev.github.io/transit-safety-mini/outputs/map_250m.html

## Inputs and download dates

Manually place exactly one file of each type in `data/` beside `analysis.py`. Filenames are flexible; extensions are matched without case sensitivity. Files must be directly in `data/`, not nested in subdirectories. Missing or multiple candidates produce an error listing the files found. The script does not download or modify inputs.

| Input | Source | Required format | Download date |
| --- | --- | --- | --- |
| VPD incidents | Vancouver Police Department, GeoDASH open crime data | One `.csv` covering 2021–2025 (the file used here contains only Mount Pleasant rows for 2021–2025) | 2026-12-02 (file timestamp) |
| TransLink stops | TransLink open data, static GTFS schedule feed | One `.zip` containing exactly one `stops.txt` | 2026-12-02 (file timestamp); feed version 26SEP_20261127, valid 2026-09-07 to 2027-01-03 |
| City neighborhoods | City of Vancouver Open Data Portal, Local area boundary dataset | One `.geojson` containing Mount Pleasant | 2026-12-02 (file timestamp) |

VPD must contain `TYPE`, `YEAR`, `NEIGHBOURHOOD`, `X`, and `Y`; `MONTH` is also required to report the maximum observed month in each year. GTFS must contain `stop_id`, `stop_name`, `stop_lat`, and `stop_lon`. Missing `location_type` defaults to boarding stops, consistent with GTFS; if present, only 0 or blank is retained. Stop IDs are read as strings, including leading zeros and literal IDs such as `NA`; boarding stop IDs must be nonempty and unique.

The City boundary name column defaults to `name`, set by `BOUNDARY_NAME_COLUMN` near the start of `analysis.py`. The file used here has that column. If a future download differs, inspect the reported columns and update that constant to the actual name field. The script prints columns, types, and sample rows before checking each table. Missing-column errors list the columns found; missing Mount Pleasant errors list available names. Boundary geometry must be valid polygons with a declared CRS. Invalid boarding-stop coordinates cause an error.

## Run

From the project folder:

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe analysis.py
```

All paths are relative to the script, so the working directory does not matter. With empty `data/`, execution exits with status 1 and a readable missing-file message, without a traceback or outputs. With valid data, the script creates `outputs/` if needed and overwrites only its three named deliverables. Charts use Matplotlib's noninteractive Agg backend.

The default run above uses 200 m. You can also select the radius explicitly; only 200 and 250 are accepted:

```powershell
.\.venv\Scripts\python.exe analysis.py --buffer 200
.\.venv\Scripts\python.exe analysis.py --buffer 250
```

The three-deliverable behavior described above applies to 200 m, which creates no map. The 250 m run uses the same analysis with an inclusive 250 m distance and writes four separate files, leaving all 200 m outputs untouched:

- `outputs/results_250m.csv`: the same column order and KPI definitions, with `incidents_250m` replacing `incidents_200m`.
- `outputs/yearly_trend_250m.png`: unique incidents within 250 m of at least one selected stop, by year.
- `outputs/top10_stops_250m.png`: up to ten stops ranked by their five-year counts within 250 m.
- `outputs/map_250m.html`: an interactive map of all selected boarding stops and their five-year counts within 250 m.

`outputs/map_250m.png` is a screenshot of that map taken in headless Chrome; the script does not create it.

Each run overwrites only the files for its selected radius. The steps and results below describe the default 200 m analysis; the 250 m results are in the last section.

### Reading the 250 m map

Open `outputs/map_250m.html` in a browser with internet access to load the OpenStreetMap tiles and Leaflet resources. The view fits the Mount Pleasant boundary, shown as a dark outline with no fill. Blue circles mark boarding stops; their area is proportional to the five-year incident total, with the largest circle having a 22-pixel radius. These symbols are measured in screen pixels and do not depict geographic 250 m buffers. Larger circles are drawn first so smaller circles remain on top. Click a circle for the stop name and its total within 250 m for 2021–2025. Zero totals have zero-radius symbols. The HTML contains random IDs, so reruns are not byte-identical.

What the circles mean:

- Each circle is one of the 68 boarding stops inside the boundary, centred on the stop. The largest is Northbound Cambie St @ W 7th Ave (1,903 incidents).
- Color carries no meaning: every stop is the same blue. Darker patches are only semi-transparent circles overlapping.
- A larger circle does not mean a more dangerous stop. It is a count, not divided by ridership, and incidents against people have no coordinates, so it mostly reflects theft and other property crime.
- Do not add circles together: nearby stops share incidents.
- Stops near the boundary are likely undercounted because adjacent neighborhoods are not in the data. The three largest circles sit on the western boundary.

### Additional 250 m limitations

All limitations below also apply to 250 m. Wider search circles can overlap more, increasing shared incidents between stops; summing stop totals still double-counts incidents. Wider circles also extend farther beyond the neighborhood boundary, increasing the potential for omitted incidents from adjacent neighborhoods. Only VPD rows labeled Mount Pleasant are available, so this boundary undercount cannot be quantified here. The wider radius changes proximity counts and rankings; it does not estimate passenger risk.

## Eight steps and interview explanations

1. **Load and check coverage.** “I inspect the schema and yearly coverage before trusting the extract.” Filter exactly `NEIGHBOURHOOD = Mount Pleasant` and years 2021–2025. Print counts, maximum valid month per year, and warnings for zero years, invalid months, or a maximum below December. Seeing December alone does not prove completeness.
2. **Remove unusable coordinates.** “I exclude incidents that cannot be placed reliably on a map.” Convert X/Y to numbers; remove a row if either value is missing, nonnumeric, nonfinite, or zero. Print total removals, the percentage of selected incidents removed, and removals by TYPE with percentages within each TYPE. Stop if nothing remains.
3. **Validate the CRS.** “I check where the points land before measuring distances.” Assume VPD X/Y are WGS84 / UTM zone 10N, EPSG:32610. Transform to EPSG:4326 for a median-location sanity check: longitude −123.30 to −123.00, latitude 49.19 to 49.32. These broad bounds are a diagnostic, not a City boundary. Print the percentage of retained incidents covered by the Mount Pleasant boundary; below 90% prints an explicit warning and continues for review. This boundary check does not remove VPD-selected incidents.
4. **Select boarding stops.** “I compare boarding locations within the neighborhood, including its edge.” Read `stops.txt` directly from the ZIP, exclude non-boarding locations such as stations and entrances, and print the exclusion count. Project stops into EPSG:32610 and use `covered_by` to include stops on the boundary. Multiple matching boundary features are combined. Stop with a clear error if no stops qualify.
5. **Count nearby incidents.** “I measure in metres and keep every stop-year combination, including zeros.” Use `geopandas.sjoin(predicate="dwithin", distance=200)` with both datasets in EPSG:32610. Exactly 200 metres is included. Complete the selected stops × five years grid.
6. **Calculate KPIs.** “I leave undefined growth blank and make tied rankings reproducible.” Calculate annual counts, year-over-year change, five-year totals, and ordered ranks. Deduplicate joined incidents by their original CSV row index for the yearly trend.
7. **Export and chart.** “I show unique yearly incidents alongside the busiest individual stops.” Write the CSV and two PNG charts. Use blue `#257de0`, dark text `#191919`/`#666666`, white backgrounds, light solid hairline grids, and no single-series legends. The trend uses a 2-pixel line, 8-pixel markers at the saved DPI, integer year ticks, and a zero-based count axis. Horizontal bars have a zero-based count axis, largest values at the top, stop IDs in labels, and values at bar tips; their vertical axis is categorical.
8. **Document the real run.** “I record data dates and quality checks so the numbers can be challenged and reproduced.” Print the row-count chain and a reminder to update the results below after reviewing the actual outputs. The script does not automatically edit this README.

## Outputs and KPI definitions

`outputs/results.csv` has one row per selected stop per year, with columns in this order:

| Column | Meaning |
| --- | --- |
| `stop_id` | GTFS string ID; preserve as text when importing the CSV elsewhere |
| `stop_name` | GTFS boarding-stop name |
| `lat`, `lon` | Original GTFS latitude and longitude; never used for distance calculations |
| `year` | Integer 2021–2025 |
| `incidents_200m` | Retained VPD incidents within 200 m of this stop, including zero |
| `yoy_pct` | `(current − previous) / previous × 100`; empty in 2021 or when the prior year is zero |
| `total_2021_2025` | Sum of this stop's five annual counts, repeated on each year row |
| `rank` | Unique position ordered by total descending, then string `stop_id` ascending; repeated on each year row |

`outputs/yearly_trend.png` counts unique retained incidents within 200 m of **at least one selected stop** in each year. An incident near multiple stops appears once in this trend. CSV rows are treated as incident identities; identical-looking source rows are not silently deduplicated.

`outputs/top10_stops.png` shows up to ten stops ordered by five-year total descending, breaking ties by string `stop_id` ascending. Stops with identical names remain distinguishable by ID. Every selected stop appears in the CSV, including stops with zero incidents throughout the period.

## Limitations

- Only VPD rows labeled Mount Pleasant are included. Stops near the boundary can miss incidents from adjacent neighborhoods even when those incidents are within 200 m. 23 of the 68 stops are within 200 m of the boundary, including ranks 1 and 2 (8 m and 4 m away), so their counts are likely too low. The input holds no other neighborhoods, so the gap cannot be measured here.
- VPD property incidents are located at block level; incidents involving people have their location withheld. In this extract all 875 `Offence Against a Person` rows and the 1 `Homicide` row have X/Y = 0 and were removed, and no other type lost rows, so these results describe property crime and vehicle collisions, not violence against people.
- The incident CRS is assumed to be EPSG:32610; the checks on this data (see the end of this file) are consistent with it. NAD83 / UTM zone 10N (EPSG:26910) can differ by approximately 1–2 m, affecting observations near the 200 m threshold. The median and boundary checks diagnose gross problems; they do not establish the true datum.
- Stop circles overlap, so summing stop counts can count one incident multiple times. Opposite-direction boarding stops are counted separately.
- These are incident counts, not risk per passenger: no ridership, exposure, or population denominator is used. Proximity does not establish that an incident involved transit.
- The current GTFS feed is used for all five years; it does not reconstruct historical stop locations or service. No route or mode filter is applied beyond the boarding-location rule. The boundary also splits Broadway-City Hall Station: Platform 1 is inside and kept, Platform 2 is outside.
- Distances are straight-line projected distances, not walking routes or travel times. Distances are computed only in EPSG:32610, never in latitude/longitude.
- VPD neighborhood labels and City neighborhood boundaries may not align exactly. The under-90% warning requires review before interpreting results.
- A zero can reflect missing coverage as well as no recorded incidents. Maximum observed month and annual counts are diagnostics, not proof that the source extract is complete.

## Real run results (run 2026-12-02)

- Rows: 10,891 loaded, 10,891 selected, 876 removed for coordinates (8.04%), 10,015 retained.
- Removed by TYPE: Offence Against a Person 875 of 875; Homicide 1 of 1; every other type 0.
- Selected rows per year: 2021 2,269; 2022 2,273; 2023 2,256; 2024 1,979; 2025 2,114. Every year has a December record.
- CRS check (EPSG:32610): median point 49.264149, -123.102726; 97.65% of retained incidents fall inside the City boundary.
- Stops: 187 non-boarding locations excluded system-wide; 68 boarding stops kept in Mount Pleasant. 27,395 incident-stop matches. No stop has a zero total.

Unique incidents within 200 m of at least one stop (8,587 in total):

| Year | Incidents | Change |
| --- | --- | --- |
| 2021 | 1,783 | |
| 2022 | 1,743 | -2.2% |
| 2023 | 1,755 | +0.7% |
| 2024 | 1,548 | -11.8% |
| 2025 | 1,758 | +13.6% |

Top 10 stops, 2021-2025 total:

| Rank | Stop | stop_id | Incidents |
| --- | --- | --- | --- |
| 1 | Northbound Cambie St @ W 7th Ave | 11227 | 1,806 |
| 2 | Broadway-City Hall Station @ Platform 1 | 11279 | 1,264 |
| 3 | Westbound Kingsway @ E Broadway | 8622 | 996 |
| 4 | Eastbound E Broadway @ Kingsway | 887 | 959 |
| 5 | Westbound E 10 Ave @ Kingsway | 10895 | 942 |
| 6 | Eastbound Kingsway @ E Broadway | 1143 | 906 |
| 7 | Westbound E Broadway @ Scotia St | 857 | 886 |
| 8 | Eastbound E Broadway @ Kingsway | 779 | 803 |
| 9 | Westbound E Broadway @ Prince Edward St | 856 | 686 |
| 10 | Eastbound E 2nd Ave @ Ontario St | 10362 | 677 |

What the top stop shows: at stop 11227, 1,566 of 1,806 incidents (87%) are `Other Theft`, and 1,087 are on the 23XX block of Cambie St. The ranking reflects where theft is recorded, not danger at the stop.

Checks done on this run: stops 176, 13202, 784 (random) and 11227 were recounted with pyproj distances in EPSG:32610 and matched `results.csv` for every year; a rerun in an empty output folder gave byte-identical files; both charts were reviewed by eye.

## 250 m results (run 2026-12-02)

Same inputs and the same 10,015 located incidents and 68 stops as the 200 m run. Unique incidents within 250 m of at least one stop: 9,398 (8,587 at 200 m).

| Year | Incidents | Change |
| --- | --- | --- |
| 2021 | 1,944 | |
| 2022 | 1,923 | -1.1% |
| 2023 | 1,957 | +1.8% |
| 2024 | 1,711 | -12.6% |
| 2025 | 1,863 | +8.9% |

Top 10 stops within 250 m, 2021-2025 total:

| Rank | Stop | stop_id | Incidents (250 m) | Rank at 200 m | Incidents (200 m) |
| --- | --- | --- | --- | --- | --- |
| 1 | Northbound Cambie St @ W 7th Ave | 11227 | 1,903 | 1 | 1,806 |
| 2 | Broadway-City Hall Station @ Platform 1 | 11279 | 1,483 | 2 | 1,264 |
| 3 | Broadway-City Hall Station @ Bay 2 | 12960 | 1,262 | 59 | 114 |
| 4 | Eastbound E Broadway @ Main St | 2120 | 1,248 | 11 | 673 |
| 5 | Eastbound E Broadway @ Kingsway | 887 | 1,242 | 4 | 959 |
| 6 | Westbound Kingsway @ E Broadway | 8622 | 1,225 | 3 | 996 |
| 7 | Eastbound Kingsway @ E Broadway | 1143 | 1,195 | 6 | 906 |
| 8 | Westbound E Broadway @ Scotia St | 857 | 1,139 | 7 | 886 |
| 9 | Westbound E 10 Ave @ Kingsway | 10895 | 1,111 | 5 | 942 |
| 10 | Eastbound E Broadway @ Kingsway | 779 | 1,097 | 8 | 803 |

Changes from 200 m: ranks 1 and 2 are the same stops. Stops 12960 (Bay 2) and 2120 enter the top 10; 856 and 10362 leave it (ranks 13 and 12).

**The ranking is sensitive to the radius.** Stop 12960 goes from rank 59 (114 incidents) to rank 3 (1,262). Of the 1,148 incidents added, 852 are on the 23XX block of Cambie St and 252 on the 4XX block of W 8th Ave, which fall 219-245 m from the stop. VPD places property incidents at block level, so a whole block can cross the threshold at once. 1,051 of the 1,148 are `Other Theft`.

At 250 m, 29 of 68 stops are within 250 m of the boundary, including ranks 1-3 (8 m, 4 m and 4 m), so their counts are likely too low.

Checks done on this run: all 68 stops were recounted with pyproj distances in EPSG:32610 and matched `results_250m.csv` for every year; no stop has fewer incidents at 250 m than at 200 m; the 200 m CSV and charts are byte-identical to before; the map has 68 circles whose position, radius, name and total match the CSV; the map screenshot and both 250 m charts were reviewed by eye.
