"""Count Mount Pleasant incidents within 200 or 250 metres of boarding stops, 2021–2025."""

from pathlib import Path
from zipfile import BadZipFile, ZipFile
import argparse
import html
import math
import sys

import pandas as pd
import geopandas as gpd
import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator


ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OUTPUTS = ROOT / "outputs"
YEARS = list(range(2021, 2026))
AREA = "Mount Pleasant"
METRIC_CRS = "EPSG:32610"
BOUNDARY_NAME_COLUMN = "name"  # Verify this against the downloaded City GeoJSON.
DEFAULT_BUFFER_M = 200
BUFFER_OPTIONS = (200, 250)


def input_files():
    """Reject ambiguous inputs instead of silently choosing the wrong download."""
    files = sorted((p for p in DATA.iterdir() if p.is_file()), key=lambda p: p.name) if DATA.is_dir() else []
    selected, errors = [], []
    for extension, label in [(".csv", "VPD CSV"), (".zip", "GTFS ZIP"), (".geojson", "City GeoJSON")]:
        candidates = [p for p in files if p.suffix.lower() == extension]
        if len(candidates) != 1:
            errors.append(f"{label}: expected exactly one {extension} file; found {len(candidates)}: "
                          + (", ".join(p.name for p in candidates) or "(none)"))
        else:
            selected.append(candidates[0])
    if errors:
        raise ValueError(f"Missing or ambiguous input files in {DATA}:\n" + "\n".join(errors)
                         + "\nFiles found: " + (", ".join(p.name for p in files) or "(none)")
                         + "\nPlace the three downloaded inputs in data/ and run again.")
    return selected


def inspect_table(table, label):
    print(f"\n{label}: {len(table):,} rows; columns found: {list(table.columns)}")
    print(table.dtypes.to_string())
    print(table.head().to_string(index=False))


def require_columns(table, required, label):
    missing = sorted(set(required) - set(table.columns))
    if missing:
        raise ValueError(f"{label}: missing required columns {missing}. Columns found: {list(table.columns)}")


def main(buffer_m=DEFAULT_BUFFER_M):
    count_column = f"incidents_{buffer_m}m"
    suffix = "" if buffer_m == DEFAULT_BUFFER_M else f"_{buffer_m}m"
    # 1. LOAD — Seeing the schema and yearly coverage prevents analyzing the wrong extract.
    print("\n1. Load inputs and check coverage")
    crime_path, gtfs_path, boundary_path = input_files()

    raw = pd.read_csv(crime_path)
    inspect_table(raw, "VPD")
    require_columns(raw, ["TYPE", "YEAR", "NEIGHBOURHOOD", "X", "Y"], "VPD")
    require_columns(raw, ["MONTH"], "VPD monthly completeness check")
    raw["YEAR"] = pd.to_numeric(raw["YEAR"], errors="coerce")
    crimes = raw.loc[raw["NEIGHBOURHOOD"].eq(AREA) & raw["YEAR"].isin(YEARS)].copy()
    crimes["YEAR"] = crimes["YEAR"].astype(int)
    months = pd.to_numeric(crimes["MONTH"], errors="coerce")
    valid_months = months.between(1, 12) & months.mod(1).eq(0)
    crimes["MONTH"] = months.where(valid_months)
    if (~valid_months).any():
        print(f"WARNING: {(~valid_months).sum():,} selected rows have missing or invalid MONTH values.")
    print(f"Rows loaded: {len(raw):,}; selected {AREA}, 2021-2025: {len(crimes):,}")
    for year in YEARS:
        subset = crimes.loc[crimes["YEAR"].eq(year)]
        maximum = subset["MONTH"].max()
        print(f"{year}: {len(subset):,} incidents; maximum month: {int(maximum) if pd.notna(maximum) else 'unavailable'}")
        if subset.empty:
            print(f"WARNING: {year} has zero selected incidents.")
        elif pd.isna(maximum) or maximum < 12:
            print(f"WARNING: {year} may not cover a full calendar year.")

    # 2. CLEAN COORDINATES — Unlocated incidents cannot support a reliable distance count.
    print("\n2. Remove unusable coordinates")
    for column in ["X", "Y"]:
        crimes[column] = pd.to_numeric(crimes[column], errors="coerce")
    usable = crimes[["X", "Y"]].apply(lambda column: column.map(math.isfinite) & column.ne(0)).all(axis=1)
    removed = int((~usable).sum())
    share = removed / len(crimes) * 100 if len(crimes) else 0
    print(f"Removed: {removed:,} / {len(crimes):,} ({share:.2f}%); retained: {usable.sum():,}")
    by_type = crimes.assign(removed=~usable).groupby("TYPE", dropna=False)["removed"].agg(["size", "sum"])
    by_type.columns = ["selected", "removed"]
    by_type["removed_pct"] = by_type["removed"] / by_type["selected"] * 100
    print(by_type.to_string(float_format=lambda value: f"{value:.2f}"))
    crimes = crimes.loc[usable].copy()  # Keep the CSV row index as the incident identity.
    if crimes.empty:
        raise ValueError("No selected incidents have usable coordinates; CRS checks and analysis cannot proceed.")

    # 3. CHECK CRS — A plausible location and boundary overlap expose a wrong CRS assumption.
    print("\n3. Validate incident CRS and neighborhood overlap")
    incidents = gpd.GeoDataFrame(crimes, geometry=gpd.points_from_xy(crimes["X"], crimes["Y"]), crs=METRIC_CRS)
    geographic = incidents.to_crs("EPSG:4326")
    median_lon, median_lat = geographic.geometry.x.median(), geographic.geometry.y.median()
    print(f"Median incident: longitude {median_lon:.6f}, latitude {median_lat:.6f}")
    if not (-123.30 <= median_lon <= -123.00 and 49.19 <= median_lat <= 49.32):
        raise ValueError("Median incident is outside the Vancouver sanity bounds; verify X/Y and the EPSG:32610 assumption.")
    boundaries = gpd.read_file(boundary_path)
    inspect_table(boundaries, "City boundaries")
    require_columns(boundaries, [BOUNDARY_NAME_COLUMN], "City boundaries")
    names = boundaries[BOUNDARY_NAME_COLUMN].astype("string")
    area = boundaries.loc[names.str.strip().eq(AREA).fillna(False)].copy()
    if area.empty:
        raise ValueError(f"No boundary named {AREA!r} in {BOUNDARY_NAME_COLUMN!r}. Available names: "
                         f"{sorted(names.dropna().unique().tolist())}. Columns found: {list(boundaries.columns)}")
    if area.crs is None:
        raise ValueError("City boundary CRS is missing; provide a GeoJSON with a verifiable CRS.")
    if area.geometry.isna().any() or area.geometry.is_empty.any() or not area.geometry.is_valid.all():
        raise ValueError("Mount Pleasant contains missing, empty, or invalid boundary geometry.")
    if not area.geometry.geom_type.isin(["Polygon", "MultiPolygon"]).all():
        raise ValueError("Mount Pleasant boundaries must be Polygon or MultiPolygon geometries.")
    boundary = area.to_crs(METRIC_CRS).geometry.union_all()
    inside_pct = incidents.geometry.covered_by(boundary).mean() * 100
    print(f"Selected boundary features: {len(area)}; incidents inside boundary: {inside_pct:.2f}%")
    if inside_pct < 90:
        print("WARNING: Fewer than 90% of incidents are inside the City boundary. Review CRS and neighborhood definitions; continuing with the VPD neighborhood filter.")

    # 4. SELECT STOPS — Boarding points inside the boundary define which stops we compare.
    print("\n4. Select Mount Pleasant boarding stops")
    with ZipFile(gtfs_path) as archive:
        members = [name for name in archive.namelist() if Path(name).name == "stops.txt"]
        if len(members) != 1:
            raise ValueError(f"GTFS needs exactly one stops.txt; found {members}. ZIP members: {archive.namelist()}")
        with archive.open(members[0]) as source:
            stops = pd.read_csv(source, dtype={"stop_id": "string"}, keep_default_na=False)
    inspect_table(stops, "GTFS stops")
    require_columns(stops, ["stop_id", "stop_name", "stop_lat", "stop_lon"], "GTFS stops")
    if "location_type" not in stops:
        print(f"location_type is absent; GTFS defaults all rows to boarding stops. Columns found: {list(stops.columns)}")
        stops["location_type"] = ""
    location = stops["location_type"].astype("string").str.strip().fillna("")
    boarding = location.eq("") | pd.to_numeric(location, errors="coerce").eq(0)
    print(f"Excluded non-boarding locations (including stations and entrances): {(~boarding).sum():,}")
    stops = stops.loc[boarding].copy()
    if stops["stop_id"].isna().any() or stops["stop_id"].str.strip().eq("").any() or stops["stop_id"].duplicated().any():
        raise ValueError("GTFS boarding stop_id values must be nonempty and unique.")
    for column in ["stop_lat", "stop_lon"]:
        stops[column] = pd.to_numeric(stops[column], errors="coerce")
    valid = stops["stop_lat"].between(-90, 90) & stops["stop_lon"].between(-180, 180)
    if not valid.all():
        raise ValueError(f"GTFS has {(~valid).sum():,} boarding stops with invalid stop_lat/stop_lon. Columns found: {list(stops.columns)}")
    stops = gpd.GeoDataFrame(stops, geometry=gpd.points_from_xy(stops["stop_lon"], stops["stop_lat"]), crs="EPSG:4326").to_crs(METRIC_CRS)
    stops = stops.loc[stops.geometry.covered_by(boundary)].copy()
    print(f"Boarding stops inside or on the Mount Pleasant boundary: {len(stops):,}")
    if stops.empty:
        raise ValueError("No boarding stops are covered by the Mount Pleasant boundary; check the GTFS and boundary inputs.")

    # 5. COUNT — A full stop-by-year grid keeps zero-incident years visible.
    print(f"\n5. Count incidents within an inclusive {buffer_m} metres")
    matches = gpd.sjoin(incidents[["YEAR", "geometry"]], stops[["stop_id", "geometry"]],
                        how="inner", predicate="dwithin", distance=buffer_m)
    grid = pd.MultiIndex.from_product([sorted(stops["stop_id"]), YEARS], names=["stop_id", "year"])
    counts = matches.groupby(["stop_id", "YEAR"]).size()
    counts.index = counts.index.set_names(["stop_id", "year"])
    results = counts.reindex(grid, fill_value=0).rename(count_column).reset_index()
    metadata = stops[["stop_id", "stop_name", "stop_lat", "stop_lon"]].rename(columns={"stop_lat": "lat", "stop_lon": "lon"})
    results = results.merge(metadata, on="stop_id", validate="many_to_one")
    print(f"Incident-stop matches: {len(matches):,}; complete stop x year rows: {len(results):,}")

    # 6. KPI — Undefined growth stays blank, and tied totals have a reproducible order.
    print("\n6. Calculate yearly change and stop rankings")
    results = results.sort_values(["stop_id", "year"]).reset_index(drop=True)
    previous = results.groupby("stop_id")[count_column].shift(1)
    results["yoy_pct"] = (results[count_column] - previous) / previous.where(previous.ne(0)) * 100
    totals = results.groupby("stop_id", as_index=False)[count_column].sum().rename(columns={count_column: "total_2021_2025"})
    totals = totals.sort_values(["total_2021_2025", "stop_id"], ascending=[False, True]).reset_index(drop=True)
    totals["rank"] = totals.index + 1
    results = results.merge(totals, on="stop_id", validate="many_to_one")
    results = results[["stop_id", "stop_name", "lat", "lon", "year", count_column, "yoy_pct", "total_2021_2025", "rank"]]
    top10 = totals.head(10).merge(metadata, on="stop_id", validate="one_to_one").sort_values("rank")
    unique_incidents = matches.loc[~matches.index.duplicated()]
    trend = unique_incidents.groupby("YEAR").size().reindex(YEARS, fill_value=0)
    print(f"Unique incidents within {buffer_m} m of at least one selected stop: {len(unique_incidents):,}")
    print(trend.rename(f"unique_incidents_{buffer_m}m").to_string())
    print(top10[["rank", "stop_id", "stop_name", "total_2021_2025"]].to_string(index=False))

    # 7. OUTPUT — Clear single-series charts and a tidy CSV make the findings reviewable.
    print("\n7. Write CSV and charts")
    dpi = 150
    matplotlib.rcParams.update({"figure.facecolor": "white", "axes.facecolor": "white",
                               "text.color": "#191919", "axes.labelcolor": "#191919",
                               "xtick.color": "#666666", "ytick.color": "#666666",
                               "font.size": 11, "axes.titleweight": "bold"})

    def style_axes(ax, grid_axis):
        ax.set_axisbelow(True)
        ax.grid(axis=grid_axis, color="#e6e6e6", linewidth=0.4, linestyle="-")
        for spine in ax.spines.values():
            spine.set_visible(False)
        ax.tick_params(length=0, pad=8)

    OUTPUTS.mkdir(exist_ok=True)
    results.to_csv(OUTPUTS / f"results{suffix}.csv", index=False, na_rep="")
    fig, ax = plt.subplots(figsize=(9, 5), dpi=dpi, layout="constrained")
    ax.plot(YEARS, trend.to_numpy(), color="#257de0", linewidth=2 * 72 / dpi,
            marker="o", markersize=8 * 72 / dpi)
    ax.set(title="Mount Pleasant: incidents near boarding stops", xlabel="Year",
           ylabel=f"Unique incidents within {buffer_m} m")
    ax.set_xticks(YEARS)
    ax.set_ylim(0, max(1, trend.max() * 1.15))
    ax.yaxis.set_major_locator(MaxNLocator(integer=True))
    style_axes(ax, "y")
    fig.savefig(OUTPUTS / f"yearly_trend{suffix}.png", dpi=dpi)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(11, 7), dpi=dpi, layout="constrained")
    labels = top10["stop_name"].astype(str) + " [" + top10["stop_id"].astype(str) + "]"
    bars = ax.barh(range(len(top10)), top10["total_2021_2025"], color="#257de0")
    ax.set_yticks(range(len(top10)), labels=labels)
    ax.invert_yaxis()
    ax.bar_label(bars, padding=4, fmt="%d", color="#191919")
    ax.set(title="Top 10 Mount Pleasant stops, 2021–2025", xlabel=f"Incidents within {buffer_m} m")
    ax.set_xlim(0, max(1, top10["total_2021_2025"].max() * 1.22))
    ax.xaxis.set_major_locator(MaxNLocator(integer=True))
    style_axes(ax, "x")
    fig.savefig(OUTPUTS / f"top10_stops{suffix}.png", dpi=dpi)
    plt.close(fig)
    print(f"Wrote results{suffix}.csv ({len(results):,} rows), yearly_trend{suffix}.png, and top10_stops{suffix}.png to {OUTPUTS}")

    if buffer_m == 250:
        import folium

        map_boundary = gpd.GeoSeries([boundary], crs=METRIC_CRS).to_crs("EPSG:4326")
        west, south, east, north = map_boundary.total_bounds
        stop_map = folium.Map(tiles="OpenStreetMap")
        stop_map.fit_bounds([[south, west], [north, east]])
        folium.GeoJson(
            map_boundary.__geo_interface__,
            style_function=lambda feature: {"color": "#191919", "fill": False},
        ).add_to(stop_map)
        map_stops = totals.merge(metadata, on="stop_id", validate="one_to_one").sort_values(
            ["total_2021_2025", "stop_id"], ascending=[False, True]
        )
        max_total = map_stops["total_2021_2025"].max()
        for stop in map_stops.itertuples(index=False):
            total = int(stop.total_2021_2025)
            radius = 22 * math.sqrt(total / max_total) if max_total > 0 else 0
            popup = (f"{html.escape(str(stop.stop_name))}<br>"
                     f"Incidents within 250 m, 2021-2025: {total}")
            folium.CircleMarker(
                location=[stop.lat, stop.lon], radius=radius,
                color="#257de0", fill=True, fill_opacity=0.5,
                popup=popup,
            ).add_to(stop_map)
        stop_map.save(OUTPUTS / "map_250m.html")
        print(f"Wrote map_250m.html to {OUTPUTS}")

    # 8. DOCUMENT — Recording actual coverage and exclusions keeps conclusions honest.
    print("\n8. Record the real run in README.md")
    print(f"Run summary: loaded {len(raw):,} -> selected {len(crimes) + removed:,} -> removed {removed:,} -> retained {len(incidents):,}.")
    print("Review the README run results against these diagnostics.")
    print("Do not describe incident counts as passenger risk; overlapping stop circles share incidents.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--buffer", type=int, choices=BUFFER_OPTIONS, default=DEFAULT_BUFFER_M,
                        help="Incident search radius in metres (default: %(default)s)")
    args = parser.parse_args()
    try:
        main(args.buffer)
    except (ValueError, OSError, BadZipFile) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        sys.exit(1)
