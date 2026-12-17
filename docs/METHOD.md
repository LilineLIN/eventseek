# Method

This page describes how the Jalan Besar run of EventSeek was produced. Known problems are listed in the [README](../README.md#limitations).

## 1. Study area and plots

- Study area: a 1 km boundary around Jalan Besar, Singapore (`data/input/Study_Boundary_1km.gpkg`).
- Plots: 1,157 leftover-space polygons in EPSG:3414 (SVY21 / Singapore TM), with Master Plan zoning attributes (`data/input/SLOAP_3414_Final.gpkg`). "SLOAP" stands for *Space Left Over After Planning*.
- 1,147 distinct plots have metrics. `data_cleaner.py` drops 16 plots under 20 m², leaving 1,131.
- 10 plots appear twice in the base table, and the joins multiply them, so the SOM receives 1,197 records (see README).

## 2. Metrics (`pipeline/02_metrics/`)

| Metric | Source column | Formula |
|---|---|---|
| Area_sqm | polygon | area |
| Compactness | polygon | 4π · area / perimeter² |
| Connectivity | `NUMPOINTS` (QGIS count of junction points) | count |
| Openness_Ratio | `open_len` (QGIS) | open edge length / perimeter, capped at 1 |
| Shade_Ratio | `shade_area` (QGIS) | shaded area / area, capped at 1 |
| Enclosure_Ratio | `final_height_mean` (QGIS) | mean surrounding building height / √area |
| Flatness | `_mean` slope (QGIS) | 1 / (1 + slope) — **placeholder values, see README** |
| Centrality | `Gravity_PT` | bus-stop gravity score |

`data_cleaner.py` then:

1. drops plots smaller than 20 m²,
2. caps Enclosure_Ratio at 5,
3. fills remaining missing values with 0,
4. min–max scales all 8 metrics to 0–1.

## 3. Clustering (`pipeline/03_clustering/SOM.ipynb`)

- SOM: [SOMPY](https://github.com/sevamoo/SOMPY), 20 × 10 hexagonal map, variance normalisation, random initialisation.
- Typologies: k-means (k = 5, `random_state=42`) on the SOM codebook vectors. Each plot takes the label of its best-matching unit.
- Labels are re-ordered by size, so label 0 is the largest typology.

![SOM component planes](figures/urban_data_SOM.png)

*Component planes of the trained SOM. The top half of the map has openness and shade near 0 and flatness near 1: these are the plots with missing measurements.*

![SOM + k-means typology map](figures/kmeansoutput.png)

## Typology names

The names were revised between the notebook and the public website. Cluster numbers are the same in both.

| Cluster | Records | Name in notebook / CSV | Name on website | Behaviour (website) | Note |
|---|---|---|---|---|---|
| 0 | 308 | Exposed Plazas | Golden Nodes | Linger | open, high shade |
| 1 | 248 | Dead Pockets | Micro Dead Pockets | Linger | 246 of 248 records have missing measurements |
| 2 | 244 | Shadowed Verges | Cut-Off Exposed Grounds | Flow | 242 of 244 records have missing measurements |
| 3 | 230 | Transit Hubs | High-Flow Open Grounds | Gather | largest and most regular plots |
| 4 | 167 | Golden Nodes | Irregular Verges | Flow | open, low shade, irregular shape |

## 4. Street View steps (`pipeline/01_street_view/`, `pipeline/04_mapping/`)

- `plot_database.py` sorts Street View photos into one folder per plot and builds a per-plot photo count table (`data/input/Plot_Database.xlsx`).
- `pixel_analysis.py` reads Cityscapes-style segmented images and computes the share of each class (road, building, vegetation …) per image (`data/segmentation/`).
- `plots_comparison.py` compares two segmentation runs as an HTML dashboard.
- `folium_generator.py` builds an interactive map of plots, photo points, bus-stop accessibility and typologies.

These scripts need the original images in `data/external/`, which are not in this repository.

## 5. Demo website (`index.html`)

The demo is a single static page. It does not run the model. Search keywords map to 8 curated event categories, and each category has a hand-written recommendation (typology, score and reasons) informed by the analysis above. `data/web/` holds the 133-plot subset drawn on the demo map.
