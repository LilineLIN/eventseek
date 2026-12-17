from __future__ import annotations

import csv
import base64
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
from PIL import Image


# Input/output paths — INPUT_DIR 是外部原始分割图像来源
BASE_DIR = Path(__file__).resolve().parents[2]  # repository root
INPUT_DIR = BASE_DIR / "data" / "external" / "segmentation_2"  # segmented images, not included in the repo
OUTPUT_DIR = BASE_DIR / "data" / "segmentation"
CSV_PATH = OUTPUT_DIR / "color_ratio_analysis_2.csv"
TOP3_CSV_PATH = OUTPUT_DIR / "dominant_top3_per_image_2.csv"
HTML_PATH = BASE_DIR / "output" / "color_ratio_dashboard.html"


# Cityscapes-style palette (matches the legend colors shown in your sample image)
PALETTE: Dict[str, Tuple[int, int, int]] = {
    "road": (128, 64, 128),
    "sidewalk": (244, 35, 232),
    "building": (70, 70, 70),
    "wall": (102, 102, 156),
    "fence": (190, 153, 153),
    "pole": (153, 153, 153),
    "traffic light": (250, 170, 30),
    "traffic sign": (220, 220, 0),
    "vegetation": (107, 142, 35),
    "terrain": (152, 251, 152),
    "sky": (70, 130, 180),
    "person": (220, 20, 60),
    "car": (0, 0, 142),
    "truck": (0, 0, 70),
    "bus": (0, 60, 100),
}


def rgb_to_hex(rgb: Tuple[int, int, int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def list_images(input_dir: Path) -> List[Path]:
    exts = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}
    return sorted([p for p in input_dir.iterdir() if p.is_file() and p.suffix.lower() in exts])


def load_segmentation_region(image_path: Path) -> np.ndarray:
    """
    Images are side-by-side in your dataset:
    - left half: segmentation map (flat class colors)
    - right half: original image + legend
    We only analyze the left half.
    """
    img = Image.open(image_path).convert("RGB")
    arr = np.array(img)
    w = arr.shape[1]
    return arr[:, : w // 2, :]


def classify_pixels(seg_arr: np.ndarray, tolerance: float = 30.0) -> Dict[str, int]:
    """
    Match each pixel to nearest palette color.
    If nearest distance is larger than tolerance, assign to '__other__'.
    """
    h, w, _ = seg_arr.shape
    flat = seg_arr.reshape(-1, 3).astype(np.float32)

    class_names = list(PALETTE.keys())
    palette = np.array([PALETTE[n] for n in class_names], dtype=np.float32)  # (C,3)

    # Distances: (N,C)
    dists = np.linalg.norm(flat[:, None, :] - palette[None, :, :], axis=2)
    min_idx = np.argmin(dists, axis=1)
    min_dist = dists[np.arange(dists.shape[0]), min_idx]

    counts = defaultdict(int)
    for idx, dist in zip(min_idx, min_dist):
        if dist <= tolerance:
            counts[class_names[int(idx)]] += 1
        else:
            counts["__other__"] += 1

    # Ensure all classes exist in output, even if zero
    for name in class_names:
        counts[name] += 0
    counts["__other__"] += 0
    counts["__total__"] = h * w
    return dict(counts)


def build_rows(images: List[Path]) -> List[dict]:
    rows: List[dict] = []
    for p in images:
        seg = load_segmentation_region(p)
        counts = classify_pixels(seg, tolerance=30.0)
        total = counts["__total__"]

        # Per-class rows
        for cls in list(PALETTE.keys()) + ["__other__"]:
            cnt = counts.get(cls, 0)
            ratio = cnt / total if total else 0.0
            rows.append(
                {
                    "image_name": p.name,
                    "class_name": cls,
                    "pixel_count": cnt,
                    "total_pixels": total,
                    "ratio": ratio,
                    "ratio_percent": ratio * 100.0,
                    "color_rgb": (
                        str(PALETTE[cls]) if cls in PALETTE else "(unmapped)"
                    ),
                    "color_hex": rgb_to_hex(PALETTE[cls]) if cls in PALETTE else "#999999",
                }
            )
    return rows


def write_csv(rows: List[dict], csv_path: Path) -> None:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "image_name",
        "class_name",
        "pixel_count",
        "total_pixels",
        "ratio",
        "ratio_percent",
        "color_rgb",
        "color_hex",
    ]
    with csv_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def aggregate_summary(rows: List[dict]) -> List[dict]:
    sums = defaultdict(float)
    image_count = len({r["image_name"] for r in rows})
    for r in rows:
        sums[r["class_name"]] += float(r["ratio"])

    summary = []
    for cls in list(PALETTE.keys()) + ["__other__"]:
        avg_ratio = (sums[cls] / image_count) if image_count else 0.0
        summary.append(
            {
                "class_name": cls,
                "avg_ratio": avg_ratio,
                "avg_ratio_percent": avg_ratio * 100.0,
                "color_hex": rgb_to_hex(PALETTE[cls]) if cls in PALETTE else "#999999",
            }
        )
    return summary


def build_top3_summary(rows: List[dict]) -> List[dict]:
    grouped: Dict[str, List[dict]] = defaultdict(list)
    for r in rows:
        if r["class_name"] == "__other__":
            continue
        grouped[r["image_name"]].append(r)

    out: List[dict] = []
    for image_name, items in grouped.items():
        sorted_items = sorted(items, key=lambda x: x["ratio_percent"], reverse=True)[:3]
        for rank, it in enumerate(sorted_items, start=1):
            out.append(
                {
                    "image_name": image_name,
                    "rank": rank,
                    "class_name": it["class_name"],
                    "ratio_percent": it["ratio_percent"],
                    "pixel_count": it["pixel_count"],
                    "color_hex": it["color_hex"],
                }
            )
    return out


def write_top3_csv(top3_rows: List[dict], csv_path: Path) -> None:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = ["image_name", "rank", "class_name", "ratio_percent", "pixel_count", "color_hex"]
    with csv_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(top3_rows)


def image_to_data_uri(image_path: Path) -> str:
    suffix = image_path.suffix.lower()
    mime = "image/png"
    if suffix in {".jpg", ".jpeg"}:
        mime = "image/jpeg"
    elif suffix == ".webp":
        mime = "image/webp"
    elif suffix == ".bmp":
        mime = "image/bmp"

    raw = image_path.read_bytes()
    b64 = base64.b64encode(raw).decode("ascii")
    return f"data:{mime};base64,{b64}"


def write_html(
    rows: List[dict],
    summary: List[dict],
    top3_rows: List[dict],
    image_uri_map: Dict[str, str],
    html_path: Path,
) -> None:
    html_path.parent.mkdir(parents=True, exist_ok=True)
    rows_json = json.dumps(rows, ensure_ascii=False)
    summary_json = json.dumps(summary, ensure_ascii=False)
    top3_json = json.dumps(top3_rows, ensure_ascii=False)
    image_uri_map_json = json.dumps(image_uri_map, ensure_ascii=False)
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>Segmentation Color Ratio Analysis</title>
  <script src="https://cdn.jsdelivr.net/npm/plotly.js-dist-min@2.35.2/plotly.min.js"></script>
  <style>
    body {{ font-family: Arial, sans-serif; margin: 20px; color: #1f2937; }}
    h1 {{ margin: 0 0 8px 0; }}
    .meta {{ color: #6b7280; margin-bottom: 16px; }}
    .panel {{ border: 1px solid #e5e7eb; border-radius: 8px; padding: 14px; margin-bottom: 16px; }}
    #tableWrap, #top3TableWrap {{ max-height: 420px; overflow: auto; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
    th, td {{ border-bottom: 1px solid #e5e7eb; padding: 8px; text-align: left; }}
    th {{ position: sticky; top: 0; background: #f8fafc; z-index: 1; }}
    .swatch {{ display: inline-block; width: 12px; height: 12px; border: 1px solid #ccc; vertical-align: middle; margin-right: 6px; }}
    .pair {{ display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }}
    .chart {{ min-height: 360px; }}
    .image-preview {{ width: 100%; max-height: 280px; object-fit: contain; border: 1px solid #e5e7eb; border-radius: 6px; background: #fafafa; }}
    .analysis-grid {{ display: grid; grid-template-columns: 1.1fr 1fr 1fr; gap: 12px; align-items: stretch; }}
    .img-wrap {{ display: flex; flex-direction: column; gap: 8px; }}
    .img-label {{ font-size: 12px; color: #6b7280; }}
    .small-note {{ color: #6b7280; font-size: 12px; margin-top: 6px; }}
    @media (max-width: 1100px) {{ .pair {{ grid-template-columns: 1fr; }} }}
    @media (max-width: 1400px) {{ .analysis-grid {{ grid-template-columns: 1fr; }} }}
  </style>
</head>
<body>
  <h1>Segmentation Color Ratio Analysis</h1>
  <div class="meta">Generated at: {generated_at}</div>

  <div class="panel">
    <h3>Per-image charts (Left: Bar, Right: Pie)</h3>
    <div class="small-note">Each card includes the analyzed source image.</div>
    <div id="perImageCharts"></div>
  </div>

  <div class="panel">
    <div id="overallBar" style="height: 420px;"></div>
  </div>

  <div class="panel">
    <h3>Top 3 dominant classes per image</h3>
    <div id="top3TableWrap">
      <table id="top3Table">
        <thead>
          <tr>
            <th>image_name</th>
            <th>rank</th>
            <th>class_name</th>
            <th>ratio_percent</th>
            <th>pixel_count</th>
            <th>color</th>
          </tr>
        </thead>
        <tbody></tbody>
      </table>
    </div>
  </div>

  <div class="panel">
    <h3>Detailed table</h3>
    <div id="tableWrap">
      <table id="dataTable">
        <thead>
          <tr>
            <th>image_name</th>
            <th>class_name</th>
            <th>pixel_count</th>
            <th>ratio_percent</th>
            <th>color</th>
          </tr>
        </thead>
        <tbody></tbody>
      </table>
    </div>
  </div>

  <script>
    const rows = {rows_json};
    const summary = {summary_json};
    const top3Rows = {top3_json};
    const imageUriMap = {image_uri_map_json};
    const images = [...new Set(rows.map(r => r.image_name))].sort();
    const tbody = document.querySelector("#dataTable tbody");
    const top3Body = document.querySelector("#top3Table tbody");
    const perImageCharts = document.getElementById("perImageCharts");

    function fmtPct(v) {{
      return Number(v).toFixed(2) + "%";
    }}

    function renderDetailTable() {{
      const sorted = [...rows].sort((a, b) => {{
        if (a.image_name === b.image_name) return b.ratio_percent - a.ratio_percent;
        return a.image_name.localeCompare(b.image_name);
      }});
      tbody.innerHTML = sorted.map(r => `
        <tr>
          <td>${{r.image_name}}</td>
          <td><span class="swatch" style="background:${{r.color_hex}}"></span>${{r.class_name}}</td>
          <td>${{r.pixel_count}}</td>
          <td>${{fmtPct(r.ratio_percent)}}</td>
          <td>${{r.color_rgb}}</td>
        </tr>
      `).join("");
    }}

    function renderTop3Table() {{
      const sorted = [...top3Rows].sort((a, b) => {{
        if (a.image_name === b.image_name) return a.rank - b.rank;
        return a.image_name.localeCompare(b.image_name);
      }});
      top3Body.innerHTML = sorted.map(r => `
        <tr>
          <td>${{r.image_name}}</td>
          <td>${{r.rank}}</td>
          <td><span class="swatch" style="background:${{r.color_hex}}"></span>${{r.class_name}}</td>
          <td>${{fmtPct(r.ratio_percent)}}</td>
          <td>${{r.pixel_count}}</td>
          <td>${{r.color_hex}}</td>
        </tr>
      `).join("");
    }}

    function renderPerImagePairs() {{
      perImageCharts.innerHTML = "";
      images.forEach((img, idx) => {{
        const chartRows = rows
          .filter(r => r.image_name === img)
          .sort((a, b) => b.ratio_percent - a.ratio_percent);

        const imageUri = imageUriMap[img] || "";
        const wrap = document.createElement("div");
        wrap.className = "panel";
        wrap.innerHTML = `
          <h4>${{img}}</h4>
          <div class="analysis-grid">
            <div class="img-wrap">
              <div class="img-label">Analyzed image</div>
              <img class="image-preview" src="${{imageUri}}" alt="Analyzed image: ${{img}}" />
            </div>
            <div id="bar_${{idx}}" class="chart"></div>
            <div id="pie_${{idx}}" class="chart"></div>
          </div>
        `;
        perImageCharts.appendChild(wrap);

        Plotly.newPlot(`bar_${{idx}}`, [{{
          x: chartRows.map(r => r.ratio_percent),
          y: chartRows.map(r => r.class_name),
          type: "bar",
          orientation: "h",
          marker: {{ color: chartRows.map(r => r.color_hex) }},
          text: chartRows.map(r => fmtPct(r.ratio_percent)),
          textposition: "outside"
        }}], {{
          title: `${{img}} - Class ratio (bar)`,
          margin: {{ l: 120, r: 20, t: 50, b: 40 }},
          xaxis: {{ title: "Ratio (%)" }},
          yaxis: {{ automargin: true }}
        }}, {{responsive: true}});

        Plotly.newPlot(`pie_${{idx}}`, [{{
          labels: chartRows.map(r => r.class_name),
          values: chartRows.map(r => r.ratio_percent),
          type: "pie",
          marker: {{ colors: chartRows.map(r => r.color_hex) }},
          textinfo: "label+percent"
        }}], {{
          title: `${{img}} - Class ratio (pie)`,
          margin: {{ l: 20, r: 20, t: 50, b: 20 }}
        }}, {{responsive: true}});
      }});
    }}

    function renderOverallChart() {{
      const sorted = [...summary].sort((a, b) => b.avg_ratio_percent - a.avg_ratio_percent);
      Plotly.newPlot("overallBar", [{{
        x: sorted.map(r => r.avg_ratio_percent),
        y: sorted.map(r => r.class_name),
        type: "bar",
        orientation: "h",
        marker: {{ color: sorted.map(r => r.color_hex) }},
        text: sorted.map(r => fmtPct(r.avg_ratio_percent)),
        textposition: "outside"
      }}], {{
        title: "Average class ratio across all images",
        margin: {{ l: 120, r: 20, t: 50, b: 40 }},
        xaxis: {{ title: "Average ratio (%)" }},
        yaxis: {{ automargin: true }}
      }}, {{responsive: true}});
    }}

    renderPerImagePairs();
    renderTop3Table();
    renderDetailTable();
    renderOverallChart();
  </script>
</body>
</html>
"""
    html_path.write_text(html, encoding="utf-8")


def main() -> None:
    if not INPUT_DIR.exists():
        raise FileNotFoundError(f"Input directory not found: {INPUT_DIR}")

    images = list_images(INPUT_DIR)
    if not images:
        raise FileNotFoundError(f"No images found in: {INPUT_DIR}")

    rows = build_rows(images)
    image_uri_map = {p.name: image_to_data_uri(p) for p in images}

    summary = aggregate_summary(rows)
    top3_rows = build_top3_summary(rows)
    write_csv(rows, CSV_PATH)
    write_top3_csv(top3_rows, TOP3_CSV_PATH)
    write_html(rows, summary, top3_rows, image_uri_map, HTML_PATH)

    print(f"Processed images: {len(images)}")
    print(f"CSV saved to: {CSV_PATH}")
    print(f"Top3 CSV saved to: {TOP3_CSV_PATH}")
    print(f"HTML saved to: {HTML_PATH}")


if __name__ == "__main__":
    main()
