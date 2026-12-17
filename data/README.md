# Data

All tables are keyed by `Plot_ID` (rounded SVY21 coordinates of the plot centre). Note that 10 plots appear twice in the base tables, see the [README](../README.md#limitations).

## `input/`

| File | Content |
|---|---|
| `SLOAP_3414_Final.gpkg` | 1,157 leftover-space polygons, EPSG:3414, with zoning attributes |
| `Study_Boundary_1km.gpkg` | study area boundary |
| `final_4.gpkg`, `plots_info.csv` | 129 plots used in the Street View photo survey |
| `busstop_location.gpkg` | 14 bus stops in the study area |
| `points_4326_2.csv` | Street View sample points on the road network (OpenStreetMap attributes) |
| `gsv_points_joined.csv` | photo file name → plot |
| `Plot_Database.xlsx` | photo counts per plot (open / edge / clutter) |
| `Base Geometrics.csv` | area, perimeter, compactness, bus-stop gravity per plot |
| `Urban Form & Enclosure_1.csv` | surrounding building height per plot |
| `open_len.csv`, `shade_area.csv` | open edge length and shaded area per plot (QGIS) |
| `_mean&numpoints.csv` | raw slope and junction count per plot (the slope values are unusable, see README) |

## `processed/`

| File | Content |
|---|---|
| `Fixed_mean_numpoints.csv` | junction count + **placeholder** slope from `fix_slope.py` |
| `Ultimate_SLOAP_Metrics.csv` | the 8 metrics in real units |
| `SLOAP_Ready_for_SOM.csv` | cleaned and min–max scaled metrics (SOM input) |
| `SLOAP_Clustered_Final.csv` | SOM input + best-matching unit + cluster label |
| `SLOAP_GIS_Ready.csv` | cluster label and notebook typology name, for joining in GIS |
| `accessibility_score_by_plot.csv` | bus-stop accessibility for the 129 survey plots |

## `segmentation/`

Per-image pixel-class ratios and top-3 classes for two runs of street-image segmentation.

## `web/`

The 133-plot subset (with curated examples and per-typology summaries) used by the demo map. `index.html` embeds this data inline; the files are kept for reference.

## Not included

- **Street View images** (`data/external/GSV_JALAN/`) and **segmented images** (`data/external/segmentation_2/`). Google Street View imagery cannot be redistributed.

## Sources and licences

- Derived tables and polygons produced in this project: CC BY 4.0.
- Plot polygons and zoning attributes come from the Singapore city model of [The World Avatar](https://theworldavatar.io/) (URA Master Plan 2019 data).
- Road-network attributes in `points_4326_2.csv` are © OpenStreetMap contributors, available under the [ODbL](https://opendatacommons.org/licenses/odbl/).
- Bus-stop locations come from a public Singapore bus-stop layer (Land Transport Authority).
