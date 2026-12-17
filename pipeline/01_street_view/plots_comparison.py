from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pandas as pd


BASE_DIR = Path(__file__).resolve().parents[2]  # repository root

DATASET_1_RATIO_CSV = BASE_DIR / "data" / "segmentation" / "color_ratio_analysis.csv"
DATASET_1_TOP3_CSV = BASE_DIR / "data" / "segmentation" / "dominant_top3_per_image.csv"

DATASET_2_RATIO_CSV = BASE_DIR / "data" / "segmentation" / "color_ratio_analysis_2.csv"
DATASET_2_TOP3_CSV = BASE_DIR / "data" / "segmentation" / "dominant_top3_per_image_2.csv"

OUTPUT_DIR = BASE_DIR / "output"
OUTPUT_HTML = OUTPUT_DIR / "comparison_dashboard.html"


def _load_ratio(path: Path, dataset_label: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    needed = {"image_name", "class_name", "ratio_percent", "color_hex"}
    miss = needed - set(df.columns)
    if miss:
        raise ValueError(f"Missing columns in {path}: {sorted(miss)}")
    df = df[list(needed)].copy()
    df["dataset"] = dataset_label
    df["ratio_percent"] = pd.to_numeric(df["ratio_percent"], errors="coerce").fillna(0.0)
    df["color_hex"] = df["color_hex"].fillna("#999999")
    return df


def _load_top3(path: Path, dataset_label: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    needed = {"image_name", "rank", "class_name", "ratio_percent", "color_hex"}
    miss = needed - set(df.columns)
    if miss:
        raise ValueError(f"Missing columns in {path}: {sorted(miss)}")
    df = df[list(needed)].copy()
    df["dataset"] = dataset_label
    df["rank"] = pd.to_numeric(df["rank"], errors="coerce").fillna(0).astype(int)
    df["ratio_percent"] = pd.to_numeric(df["ratio_percent"], errors="coerce").fillna(0.0)
    df["color_hex"] = df["color_hex"].fillna("#999999")
    return df


def _build_palette(ratio_df: pd.DataFrame) -> dict[str, str]:
    palette = {}
    for _, row in ratio_df.iterrows():
        c = str(row["class_name"])
        if c not in palette:
            palette[c] = str(row["color_hex"])
    return palette


def _json(df: pd.DataFrame) -> str:
    return json.dumps(df.to_dict(orient="records"), ensure_ascii=False)


def build_dashboard() -> None:
    ratio_1 = _load_ratio(DATASET_1_RATIO_CSV, "Dataset A")
    ratio_2 = _load_ratio(DATASET_2_RATIO_CSV, "Dataset B")
    top3_1 = _load_top3(DATASET_1_TOP3_CSV, "Dataset A")
    top3_2 = _load_top3(DATASET_2_TOP3_CSV, "Dataset B")

    ratio_all = pd.concat([ratio_1, ratio_2], ignore_index=True)
    top3_all = pd.concat([top3_1, top3_2], ignore_index=True)
    ratio_all = ratio_all[ratio_all["class_name"] != "__other__"].copy()
    top3_all = top3_all[top3_all["class_name"] != "__other__"].copy()

    palette = _build_palette(ratio_all)

    class_avg = (
        ratio_all.groupby(["dataset", "class_name"], as_index=False)["ratio_percent"]
        .mean()
        .rename(columns={"ratio_percent": "avg_ratio_percent"})
    )
    class_delta = (
        class_avg.pivot(index="class_name", columns="dataset", values="avg_ratio_percent")
        .fillna(0.0)
        .reset_index()
    )
    if "Dataset A" not in class_delta.columns:
        class_delta["Dataset A"] = 0.0
    if "Dataset B" not in class_delta.columns:
        class_delta["Dataset B"] = 0.0
    class_delta["delta_b_minus_a"] = class_delta["Dataset B"] - class_delta["Dataset A"]

    top3_freq = (
        top3_all.groupby(["dataset", "class_name"], as_index=False)["image_name"]
        .count()
        .rename(columns={"image_name": "top3_count"})
    )
    top3_freq["ratio_in_dataset_percent"] = (
        top3_freq["top3_count"] / top3_freq.groupby("dataset")["top3_count"].transform("sum") * 100.0
    )

    image_dist = (
        ratio_all.groupby(["dataset", "image_name"], as_index=False)["ratio_percent"]
        .mean()
        .rename(columns={"ratio_percent": "mean_ratio_in_image"})
    )

    headline = {
        "dataset_a_images": int(ratio_1["image_name"].nunique()),
        "dataset_b_images": int(ratio_2["image_name"].nunique()),
        "dataset_a_rows": int(len(ratio_1)),
        "dataset_b_rows": int(len(ratio_2)),
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }

    html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>Comparison Dashboard - Two Segmentation Datasets</title>
  <script src="https://cdn.jsdelivr.net/npm/plotly.js-dist-min@2.35.2/plotly.min.js"></script>
  <style>
    :root {{
      --bg: #0b1020;
      --card: #121a2f;
      --card2: #16203a;
      --text: #eaf0ff;
      --muted: #a9b6d3;
      --border: #253253;
      --accent: #67e8f9;
      --good: #34d399;
      --bad: #f87171;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: "Segoe UI", Inter, Arial, sans-serif;
      background: radial-gradient(1200px 700px at 10% -20%, #1c2a4d, var(--bg));
      color: var(--text);
      padding: 20px;
    }}
    .container {{ max-width: 1500px; margin: 0 auto; }}
    .title-row {{
      display: flex; justify-content: space-between; align-items: end;
      gap: 20px; margin-bottom: 16px;
    }}
    h1 {{ margin: 0; font-size: 28px; }}
    .sub {{ color: var(--muted); font-size: 14px; }}
    .cards {{
      display: grid; gap: 12px; grid-template-columns: repeat(4, minmax(150px, 1fr));
      margin: 16px 0;
    }}
    .card {{
      background: linear-gradient(160deg, var(--card), var(--card2));
      border: 1px solid var(--border);
      border-radius: 14px; padding: 14px 16px;
      box-shadow: 0 10px 30px rgba(0,0,0,.2);
    }}
    .card .k {{ font-size: 12px; color: var(--muted); text-transform: uppercase; letter-spacing: .08em; }}
    .card .v {{ margin-top: 6px; font-size: 24px; font-weight: 700; }}
    .panel {{
      background: linear-gradient(160deg, var(--card), var(--card2));
      border: 1px solid var(--border);
      border-radius: 14px; padding: 14px;
      margin-bottom: 14px;
    }}
    .panel h3 {{ margin: 0 0 10px 0; font-size: 16px; }}
    .grid-2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }}
    .grid-1-2 {{ display: grid; grid-template-columns: 1.1fr .9fr; gap: 12px; }}
    .chart {{ min-height: 380px; }}
    .table-wrap {{ overflow: auto; max-height: 420px; border: 1px solid var(--border); border-radius: 10px; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
    th, td {{ padding: 8px; border-bottom: 1px solid var(--border); text-align: left; }}
    th {{ position: sticky; top: 0; background: #1a2643; z-index: 1; }}
    .badge {{ padding: 2px 8px; border-radius: 999px; font-size: 12px; border: 1px solid var(--border); }}
    .pos {{ color: var(--good); }}
    .neg {{ color: var(--bad); }}
    @media (max-width: 1100px) {{
      .cards {{ grid-template-columns: repeat(2, minmax(150px, 1fr)); }}
      .grid-2, .grid-1-2 {{ grid-template-columns: 1fr; }}
    }}
  </style>
</head>
<body>
  <div class="container">
    <div class="title-row">
      <div>
        <h1>Two-Dataset Segmentation Comparison</h1>
        <div class="sub">Dataset A: segmentation_analysis | Dataset B: segmentation_analysis_2</div>
      </div>
      <div class="sub">Generated at: {headline["generated_at"]}</div>
    </div>

    <div class="cards">
      <div class="card"><div class="k">Dataset A Images</div><div class="v">{headline["dataset_a_images"]}</div></div>
      <div class="card"><div class="k">Dataset B Images</div><div class="v">{headline["dataset_b_images"]}</div></div>
      <div class="card"><div class="k">Dataset A Rows</div><div class="v">{headline["dataset_a_rows"]}</div></div>
      <div class="card"><div class="k">Dataset B Rows</div><div class="v">{headline["dataset_b_rows"]}</div></div>
    </div>

    <div class="panel">
      <h3>Average Class Ratio Comparison (%)</h3>
      <div id="avgCompare" class="chart"></div>
    </div>

    <div class="panel grid-2">
      <div>
        <h3>Delta Heatmap (Dataset B - Dataset A, %)</h3>
        <div id="deltaHeatmap" class="chart"></div>
      </div>
      <div>
        <h3>Top-3 Dominant Class Frequency (%)</h3>
        <div id="top3Freq" class="chart"></div>
      </div>
    </div>

    <div class="panel grid-1-2">
      <div>
        <h3>Per-image Mean Ratio Distribution (%)</h3>
        <div id="imageDist" class="chart"></div>
      </div>
      <div>
        <h3>Class Delta Table</h3>
        <div class="table-wrap">
          <table id="deltaTable">
            <thead>
              <tr>
                <th>Class</th>
                <th>Dataset A (%)</th>
                <th>Dataset B (%)</th>
                <th>Delta (B-A)</th>
              </tr>
            </thead>
            <tbody></tbody>
          </table>
        </div>
      </div>
    </div>
  </div>

  <script>
    const classAvg = {_json(class_avg)};
    const classDelta = {_json(class_delta)};
    const top3Freq = {_json(top3_freq)};
    const imageDist = {_json(image_dist)};
    const palette = {json.dumps(palette, ensure_ascii=False)};

    const cls = [...new Set(classAvg.map(r => r.class_name))].sort((a, b) => a.localeCompare(b));
    const avgA = cls.map(c => (classAvg.find(r => r.dataset === "Dataset A" && r.class_name === c)?.avg_ratio_percent) ?? 0);
    const avgB = cls.map(c => (classAvg.find(r => r.dataset === "Dataset B" && r.class_name === c)?.avg_ratio_percent) ?? 0);
    const colors = cls.map(c => palette[c] || "#9ca3af");

    Plotly.newPlot("avgCompare", [
      {{
        x: cls,
        y: avgA,
        name: "Dataset A",
        type: "bar",
        marker: {{ color: "rgba(103, 232, 249, 0.75)" }}
      }},
      {{
        x: cls,
        y: avgB,
        name: "Dataset B",
        type: "bar",
        marker: {{ color: "rgba(129, 140, 248, 0.8)" }}
      }}
    ], {{
      barmode: "group",
      paper_bgcolor: "rgba(0,0,0,0)",
      plot_bgcolor: "rgba(0,0,0,0)",
      font: {{ color: "#eaf0ff" }},
      xaxis: {{ tickangle: -35 }},
      yaxis: {{ title: "Average ratio (%)", gridcolor: "rgba(255,255,255,0.08)" }},
      legend: {{ orientation: "h" }}
    }}, {{ responsive: true }});

    const heatY = classDelta.map(r => r.class_name);
    const heatZ = [classDelta.map(r => r.delta_b_minus_a)];
    Plotly.newPlot("deltaHeatmap", [{{
      z: heatZ,
      x: heatY,
      y: ["Delta"],
      type: "heatmap",
      colorscale: "RdBu",
      reversescale: true,
      zmid: 0,
      text: classDelta.map(r => r.delta_b_minus_a.toFixed(2)),
      texttemplate: "%{{text}}",
      colorbar: {{ title: "% pts" }}
    }}], {{
      paper_bgcolor: "rgba(0,0,0,0)",
      plot_bgcolor: "rgba(0,0,0,0)",
      font: {{ color: "#eaf0ff" }},
      xaxis: {{ tickangle: -35 }}
    }}, {{ responsive: true }});

    const tCls = [...new Set(top3Freq.map(r => r.class_name))].sort((a, b) => a.localeCompare(b));
    const tA = tCls.map(c => (top3Freq.find(r => r.dataset === "Dataset A" && r.class_name === c)?.ratio_in_dataset_percent) ?? 0);
    const tB = tCls.map(c => (top3Freq.find(r => r.dataset === "Dataset B" && r.class_name === c)?.ratio_in_dataset_percent) ?? 0);
    Plotly.newPlot("top3Freq", [
      {{ x: tCls, y: tA, type: "bar", name: "Dataset A", marker: {{ color: "rgba(52, 211, 153, 0.85)" }} }},
      {{ x: tCls, y: tB, type: "bar", name: "Dataset B", marker: {{ color: "rgba(248, 113, 113, 0.85)" }} }}
    ], {{
      barmode: "group",
      paper_bgcolor: "rgba(0,0,0,0)",
      plot_bgcolor: "rgba(0,0,0,0)",
      font: {{ color: "#eaf0ff" }},
      xaxis: {{ tickangle: -35 }},
      yaxis: {{ title: "Share inside Top-3 list (%)", gridcolor: "rgba(255,255,255,0.08)" }},
      legend: {{ orientation: "h" }}
    }}, {{ responsive: true }});

    const distA = imageDist.filter(r => r.dataset === "Dataset A").map(r => r.mean_ratio_in_image);
    const distB = imageDist.filter(r => r.dataset === "Dataset B").map(r => r.mean_ratio_in_image);
    Plotly.newPlot("imageDist", [
      {{ y: distA, type: "box", name: "Dataset A", marker: {{ color: "rgba(103,232,249,0.9)" }} }},
      {{ y: distB, type: "box", name: "Dataset B", marker: {{ color: "rgba(129,140,248,0.9)" }} }}
    ], {{
      paper_bgcolor: "rgba(0,0,0,0)",
      plot_bgcolor: "rgba(0,0,0,0)",
      font: {{ color: "#eaf0ff" }},
      yaxis: {{ title: "Mean ratio per image (%)", gridcolor: "rgba(255,255,255,0.08)" }}
    }}, {{ responsive: true }});

    const tbody = document.querySelector("#deltaTable tbody");
    const sorted = [...classDelta].sort((a, b) => Math.abs(b.delta_b_minus_a) - Math.abs(a.delta_b_minus_a));
    tbody.innerHTML = sorted.map(r => {{
      const d = Number(r.delta_b_minus_a || 0);
      const cls = d >= 0 ? "pos" : "neg";
      const sign = d >= 0 ? "+" : "";
      return `
        <tr>
          <td><span class="badge">${{r.class_name}}</span></td>
          <td>${{Number(r["Dataset A"] || 0).toFixed(2)}}</td>
          <td>${{Number(r["Dataset B"] || 0).toFixed(2)}}</td>
          <td class="${{cls}}">${{sign}}${{d.toFixed(2)}}</td>
        </tr>
      `;
    }}).join("");
  </script>
</body>
</html>
"""

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_HTML.write_text(html, encoding="utf-8")

    print(f"Dashboard saved to: {OUTPUT_HTML}")


if __name__ == "__main__":
    build_dashboard()
