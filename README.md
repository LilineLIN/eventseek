# EventSeek

**An urban search engine that matches event ideas to leftover urban spaces.**

EventSeek asks a simple question: *if I want to run a night market, a workshop or a yoga class, which small, unused spaces in the city could host it?*
It answers by turning the needs of an event into measurable spatial qualities, scoring every leftover plot in a neighbourhood on those qualities, and grouping the plots into spatial typologies with a Self-Organizing Map (SOM).

The case study is **Jalan Besar, Singapore** (1,131 leftover plots).

- **Live demo:** https://zhiyiarchi.com
- **Context:** NUS Architecture, AR5802 Advanced Architecture Studio, 2026
- **Author:** Lin Zhiyi

> The most reusable part of this project is the **framework**: user type → event → spatial needs → measurable metrics → typology → behaviour strategy.
> The Jalan Besar numbers are a first, partial run of that framework. Please read [Limitations](#limitations) before reusing the data.

---

## The framework

```
 1. User type          6 groups, e.g. micro-entrepreneurs, community organisers, independent artists
        │
 2. Event intent       what each group wants to run (markets, open studios, busking, outdoor cinema …)
        │
 3. Needs → metrics    8 measurable plot metrics (see below)
        │
 4. Urban data + SOM   every plot scored on the 8 metrics, SOM + k-means → 5 typologies
        │
 5. Site typology      e.g. "High-Flow Open Grounds", "Micro Dead Pockets"
        │
 6. Behaviour          Gather (stay together) · Linger (stay a while) · Flow (keep moving)
        │
 7. Recommendation     which typologies suit which events, and how to activate them
```

### The 8 metrics

| Metric | What it measures | How it is computed |
|---|---|---|
| Area | size of the plot | polygon area (m²) |
| Compactness | how regular the shape is | 4πA / P² |
| Connectivity | pedestrian network access | number of junction points within the plot (QGIS count) |
| Openness ratio | how much of the edge is open to the street | open edge length / perimeter |
| Shade ratio | how much of the plot is shaded | shaded area / plot area |
| Enclosure ratio | how enclosed the plot feels | mean surrounding building height / √area |
| Flatness | how level the ground is | 1 / (1 + mean slope) — **see Limitations** |
| Centrality | transport accessibility | bus-stop gravity score |

Full definitions and the typology table are in [docs/METHOD.md](docs/METHOD.md).

---

## Repository layout

```
├── index.html               the public demo (single file, no build step; deployed by Vercel)
├── vercel.json
├── pipeline/
│   ├── 01_street_view/      sort Street View photos per plot, pixel ratios from segmented images
│   ├── 02_metrics/          compute the 8 metrics and normalise them for the SOM
│   ├── 03_clustering/       SOM.ipynb: SOM training, k-means on the codebook, typology export
│   └── 04_mapping/          interactive Folium map of plots, photos and typologies
├── data/
│   ├── input/               plot polygons (GeoPackage) and per-plot QGIS exports
│   ├── processed/           metric tables, SOM input and clustering results
│   ├── segmentation/        pixel-class ratios from segmented street images
│   └── web/                 the 133-plot subset shown on the demo map
└── docs/
    ├── METHOD.md            metrics, pipeline and typology naming
    ├── DEPLOY.md            how the demo is deployed
    └── figures/             SOM component planes and typology map
```

## Running the pipeline

```bash
pip install -r requirements.txt

python pipeline/02_metrics/fix_slope.py        # see Limitations: writes placeholder slopes
python pipeline/02_metrics/metrics_engine.py   # → data/processed/Ultimate_SLOAP_Metrics.csv
python pipeline/02_metrics/data_cleaner.py     # → data/processed/SLOAP_Ready_for_SOM.csv
jupyter notebook pipeline/03_clustering/SOM.ipynb   # run from inside pipeline/03_clustering/
```

The Street View steps (`01_street_view`, `04_mapping`) need the original images in `data/external/`, which are not included (see [data/README.md](data/README.md)).

The demo site is a static file. Open `index.html` in a browser, or see [docs/DEPLOY.md](docs/DEPLOY.md).

---

## Limitations

This was a one-semester studio project. These are the known problems, stated plainly so that nobody reuses the numbers by mistake.

1. **Flatness is a placeholder, not a measurement.**
   The slope exported from QGIS came out at about 89.9° for almost every plot, which is not physically plausible (most likely a raster or unit error).
   `pipeline/02_metrics/fix_slope.py` replaces these values with random numbers drawn from a Gamma distribution (shape 2.0, scale 1.5, clipped to 0.5–15°, seed 42).
   Flatness therefore carries no real information, but it was still one of the 8 SOM inputs.

2. **Missing measurements were filled with 0.**
   485 of the 1,131 plots have no record in the open-edge, shade and slope exports.
   `metrics_engine.py` fills these gaps with 0, which gives openness = 0, shade = 0 and flatness = 1.
   These plots make up almost all of typology 1 (246 of 248 records) and typology 2 (242 of 244 records).
   So those two typologies mostly reflect **missing data**, not real spatial character. Typologies 0, 3 and 4 are not affected by this issue.

3. **Some plots are counted more than once.**
   10 plots appear twice in the base table. Because every table is joined on `Plot_ID`, these duplicates multiply in the merge: 1,131 distinct plots become 1,197 records, and one plot appears 8 times with mixed values. All counts on the website (e.g. 308 / 248 / 244 / 230 / 167) are record counts.

4. **Typology names changed after the analysis.**
   The notebook names (e.g. cluster 0 = "Exposed Plazas") differ from the names used on the website (cluster 0 = "Golden Nodes"). The mapping is in [docs/METHOD.md](docs/METHOD.md#typology-names).

5. **The demo does not run the model live.**
   `index.html` maps search keywords to 8 curated event categories. Each category's recommended typology, match score and reasons were written by hand, informed by the typology analysis. The demo map shows a 133-plot subset of the study area.

6. **"1,197" counts plot records, not panoramas.** An earlier version of the demo called them "Street View panoramas"; they are leftover-plot records (see point 3).

7. **One neighbourhood, no field validation.** The typologies have not been tested against real events.

A cleaner second run would measure slope properly, treat missing values as missing (drop or impute them, rather than set them to 0), remove duplicate plots before joining, and then retrain the SOM.

---

## How to cite

If you use the framework or the code, please cite it. GitHub shows a **"Cite this repository"** button built from [CITATION.cff](CITATION.cff).

```
Lin, Z. (2026). EventSeek: An urban search engine for matching events and spatial conditions
[Computer software]. https://github.com/LilineLIN/eventseek
```

## License

- Code: [MIT](LICENSE)
- Derived data in `data/`: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Third-party source layers keep their own licences, see [data/README.md](data/README.md).
