import os
import base64
import re
import json
import pandas as pd
import folium
import branca.colormap as cm
try:
    import geopandas as gpd
except ImportError:
    gpd = None

# ================= 1. 配置路径 (Path Config) =================
from pathlib import Path
BASE_DIR = Path(__file__).resolve().parents[2]  # repository root

# 替换成你存放那 36 张图的文件夹绝对路径
IMAGE_FOLDER = str(BASE_DIR / "data" / "external" / "GSV_JALAN")  # Street View images, not included in the repo

# 替换成你包含所有经纬度的原始 metadata.csv 的绝对路径
CSV_PATH = str(BASE_DIR / "data" / "input" / "points_4326_2.csv")

# 生成的交互式地图保存位置（必须是 .html 文件）
OUTPUT_MAP = str(BASE_DIR / "output" / "cluster_map.html")

# 可选：QGIS 筛选得到的地块图层（GPKG）
# 不需要时可设为 None
PLOTS_GPKG_PATH = str(BASE_DIR / "data" / "input" / "final_4.gpkg")
# 若同一个 GPKG 里有多个图层，可填写图层名；否则保持 None 自动读默认图层
PLOTS_LAYER_NAME = None
# plot 属性来源：plots_info.csv + 分类结果 Excel
PLOTS_INFO_CSV = str(BASE_DIR / "data" / "input" / "plots_info.csv")
PLOT_DATABASE_XLSX = str(BASE_DIR / "data" / "input" / "Plot_Database.xlsx")
AREA_UNIT = "m²"

# 可选：研究区边界图层（例如 Study_Boundary_1km.gpkg）
STUDY_BOUNDARY_GPKG_PATH = str(BASE_DIR / "data" / "input" / "Study_Boundary_1km.gpkg")
# 若同一个 GPKG 里有多个图层，可填写图层名；否则保持 None 自动读默认图层
STUDY_BOUNDARY_LAYER_NAME = None

# Bus stop 数据（Gravity Model）
BUSSTOP_GPKG_PATH = str(BASE_DIR / "data" / "input" / "busstop_location.gpkg")
BUSSTOP_LAYER_NAME = None
GRAVITY_CRS_EPSG = 3414
BUSSTOP_BUFFER_M = 400
ACCESSIBILITY_CSV_PATH = str(BASE_DIR / "data" / "processed" / "accessibility_score_by_plot.csv")

# ================= 2. 提取 FID (Data Extraction) =================
# 递归读取 IMAGE_FOLDER 下所有子目录中的图片
image_files = []
for root, _, files in os.walk(IMAGE_FOLDER):
    for f in files:
        image_files.append(os.path.join(root, f))
fids = []
image_by_fid = {}

for img_path in image_files:
    img_name = os.path.basename(img_path)
    if img_name.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
        # 从真实文件名中提取 fid 数字，兼容不同前后缀命名
        match = re.search(r"fid[_-]?(\d+)", img_name, re.IGNORECASE)
        if match:
            fid_str = match.group(1)
            fids.append(fid_str)
            image_by_fid[fid_str] = img_path

print(f"Folder 中找到 {len(fids)} 张有效图片，开始匹配 CSV...")

## ================= 3. 数据过滤与导出 (Data Filtering & Export) =================
df = pd.read_csv(CSV_PATH)

# 根据实际表头修改完成
ID_COLUMN = 'fid'  
LAT_COLUMN = 'Lat'
LON_COLUMN = 'Lon'

# 统一转换成 string 格式防止 int/str 匹配失败
df[ID_COLUMN] = df[ID_COLUMN].astype(str)
filtered_df = df[df[ID_COLUMN].isin(fids)]

print(f"成功在 CSV 中 match 到 {len(filtered_df)} 条地理坐标。")

# 新增：将筛选后的数据单独存为一个新的 CSV 文件（必须是 .csv 文件）
FILTERED_CSV_PATH = str(BASE_DIR / "output" / "filtered_points.csv")

if not filtered_df.empty:
    os.makedirs(os.path.dirname(FILTERED_CSV_PATH), exist_ok=True)
    filtered_df.to_csv(FILTERED_CSV_PATH, index=False, encoding='utf-8-sig')
    print(f"干净的子集 CSV 已成功生成，保存在: {FILTERED_CSV_PATH}")
else:
    print("没有匹配到任何数据，未生成新的 CSV。请检查 fids 是否提取正确。")

# ================= 4. 生成可视化 (Map Visualization) =================
if not filtered_df.empty:
    # 自动计算视角的中心点
    center_lat = filtered_df[LAT_COLUMN].mean()
    center_lon = filtered_df[LON_COLUMN].mean()
    
    # 底图：CartoDB Positron（浅色、干净、无需 API Key）
    # Stadia 的 Stamen Toner 等需注册 API，否则会 401 Invalid Authentication
    m = folium.Map(
        location=[center_lat, center_lon],
        zoom_start=18,
        tiles=None,
    )
    folium.TileLayer("CartoDB positron", name="Layers", control=True, show=True).add_to(m)
    # 固定图层顺序（底图 < plots < potential < bus < gsv < boundary）
    folium.map.CustomPane("plots_pane", z_index=410).add_to(m)
    folium.map.CustomPane("busstop_pane", z_index=900).add_to(m)
    folium.map.CustomPane("points_pane", z_index=950).add_to(m)
    folium.map.CustomPane("boundary_pane", z_index=450).add_to(m)
    points_layer = folium.FeatureGroup(name="GSVs Points", show=True)
    boundary_added = False
    plots_added = False
    gravity_links_by_plot = {}

    # 叠加 QGIS 导出的地块 polygon 图层（可选）
    if PLOTS_GPKG_PATH:
        if gpd is None:
            print("未安装 geopandas，跳过 plots 图层。请先运行: pip install geopandas")
        elif not os.path.exists(PLOTS_GPKG_PATH):
            print(f"plots 文件不存在，跳过图层: {PLOTS_GPKG_PATH}")
        else:
            try:
                if PLOTS_LAYER_NAME:
                    plots_gdf = gpd.read_file(PLOTS_GPKG_PATH, layer=PLOTS_LAYER_NAME)
                else:
                    plots_gdf = gpd.read_file(PLOTS_GPKG_PATH)

                if plots_gdf.crs is None:
                    print("警告: plots 图层无 CRS 信息，默认按 EPSG:4326 处理。")
                    plots_gdf = plots_gdf.set_crs(epsg=4326, allow_override=True)

                # 给 plots 图层补充可点击属性：real_area / open_ratio / clutter_ratio
                if os.path.exists(PLOTS_INFO_CSV) and os.path.exists(PLOT_DATABASE_XLSX):
                    plots_info_df = pd.read_csv(PLOTS_INFO_CSV)
                    db_df = pd.read_excel(PLOT_DATABASE_XLSX, sheet_name="Data")

                    # 模板里 open_ratio / clutter_ratio 可能是公式或空值，做一次数值兜底
                    for col in ["open_ratio", "clutter_ratio", "open", "clutter", "total"]:
                        if col in db_df.columns:
                            db_df[col] = pd.to_numeric(db_df[col], errors="coerce")
                    if "open_ratio" not in db_df.columns and {"open", "total"}.issubset(db_df.columns):
                        db_df["open_ratio"] = db_df["open"] / db_df["total"].replace(0, pd.NA)
                    if "clutter_ratio" not in db_df.columns and {"clutter", "total"}.issubset(db_df.columns):
                        db_df["clutter_ratio"] = db_df["clutter"] / db_df["total"].replace(0, pd.NA)

                    for tmp_df in (plots_info_df, db_df):
                        if "fid" in tmp_df.columns:
                            tmp_df["fid"] = (
                                tmp_df["fid"]
                                .astype(str)
                                .str.replace(r"\.0$", "", regex=True)
                                .str.strip()
                            )

                    # final_4.gpkg 没有 fid：用 real_area + 重复序号 做一一映射恢复 fid
                    if "fid" not in plots_gdf.columns and "real_area" in plots_gdf.columns and "real_area" in plots_info_df.columns:
                        plots_gdf["_real_area_key"] = pd.to_numeric(plots_gdf["real_area"], errors="coerce").round(6)
                        plots_info_df["_real_area_key"] = pd.to_numeric(plots_info_df["real_area"], errors="coerce").round(6)
                        plots_gdf["_dup_idx"] = plots_gdf.groupby("_real_area_key").cumcount()
                        plots_info_df["_dup_idx"] = plots_info_df.groupby("_real_area_key").cumcount()
                        plots_gdf = plots_gdf.merge(
                            plots_info_df[["_real_area_key", "_dup_idx", "fid", "real_area"]],
                            on=["_real_area_key", "_dup_idx"],
                            how="left",
                            suffixes=("", "_from_csv"),
                        )
                        if "real_area_from_csv" in plots_gdf.columns:
                            plots_gdf["real_area"] = plots_gdf["real_area_from_csv"].combine_first(plots_gdf["real_area"])
                            plots_gdf = plots_gdf.drop(columns=["real_area_from_csv"])
                        plots_gdf = plots_gdf.drop(columns=["_real_area_key", "_dup_idx"], errors="ignore")

                    attrs_df = db_df[["fid", "open_ratio", "clutter_ratio"]].copy()
                    if "real_area" in plots_info_df.columns:
                        attrs_df = attrs_df.merge(plots_info_df[["fid", "real_area"]], on="fid", how="left")

                    if "fid" in plots_gdf.columns:
                        plots_gdf["fid"] = (
                            plots_gdf["fid"].astype(str).str.replace(r"\.0$", "", regex=True).str.strip()
                        )
                        plots_gdf = plots_gdf.merge(attrs_df, on="fid", how="left")
                        # merge 后可能出现 real_area_x / real_area_y，统一回 real_area
                        if "real_area" not in plots_gdf.columns:
                            if "real_area_x" in plots_gdf.columns and "real_area_y" in plots_gdf.columns:
                                plots_gdf["real_area"] = plots_gdf["real_area_y"].combine_first(plots_gdf["real_area_x"])
                            elif "real_area_y" in plots_gdf.columns:
                                plots_gdf["real_area"] = plots_gdf["real_area_y"]
                            elif "real_area_x" in plots_gdf.columns:
                                plots_gdf["real_area"] = plots_gdf["real_area_x"]
                        plots_gdf = plots_gdf.drop(columns=["real_area_x", "real_area_y"], errors="ignore")
                        print("已为 plots 图层附加 fid / real_area / open_ratio / clutter_ratio。")
                    else:
                        print("警告: plots 图层仍无 fid，无法绑定 open_ratio / clutter_ratio。")
                else:
                    print("提示: 未找到完整 fid 或属性数据文件，plots 点击弹窗只显示几何，不显示指标。")

                # ---------------- Gravity Model: projected CRS (EPSG:3414) ----------------
                gravity_ok = False
                colormap = None
                bus_gdf_4326 = None
                bus_code_col = "BusStopCode"
                bus_name_col = "Name"

                try:
                    if not os.path.exists(BUSSTOP_GPKG_PATH):
                        raise FileNotFoundError(f"bus stop 文件不存在: {BUSSTOP_GPKG_PATH}")

                    if BUSSTOP_LAYER_NAME:
                        bus_gdf = gpd.read_file(BUSSTOP_GPKG_PATH, layer=BUSSTOP_LAYER_NAME)
                    else:
                        bus_gdf = gpd.read_file(BUSSTOP_GPKG_PATH)

                    if bus_gdf.empty:
                        raise ValueError("bus stop 图层为空，无法进行重力模型计算。")

                    if bus_gdf.crs is None:
                        print("警告: bus stop 图层无 CRS 信息，默认按 EPSG:4326 处理。")
                        bus_gdf = bus_gdf.set_crs(epsg=4326, allow_override=True)

                    plots_proj = plots_gdf.to_crs(epsg=GRAVITY_CRS_EPSG)
                    bus_proj = bus_gdf.to_crs(epsg=GRAVITY_CRS_EPSG)
                    plots_proj["centroid"] = plots_proj.geometry.centroid

                    # 标准化 bus stop 属性列名（容错）
                    bus_cols_lower = {c.lower(): c for c in bus_proj.columns}
                    bus_code_col = bus_cols_lower.get("busstopcode", "BusStopCode")
                    bus_name_col = bus_cols_lower.get("name", "Name")
                    if bus_code_col not in bus_proj.columns:
                        bus_proj[bus_code_col] = bus_proj.index.astype(str)
                    if bus_name_col not in bus_proj.columns:
                        bus_proj[bus_name_col] = "Unknown"

                    access_scores = []
                    valid_bus_indices_all = []
                    for _, row in plots_proj.iterrows():
                        centroid = row["centroid"]
                        dists = bus_proj.geometry.distance(centroid)
                        valid_mask = (dists > 0) & (dists <= BUSSTOP_BUFFER_M)
                        valid_idx = dists[valid_mask].index.tolist()
                        valid_dists = dists[valid_mask]
                        score = float((1.0 / (valid_dists ** 2)).sum()) if len(valid_dists) else 0.0
                        access_scores.append(score)
                        valid_bus_indices_all.append(valid_idx)

                    plots_proj["accessibility_score"] = access_scores
                    plots_proj["plot_uid"] = [f"plot_{i}" for i in range(len(plots_proj))]

                    # 导出每个 plot 的 accessibility_score 到 CSV
                    plot_id_col = "fid" if "fid" in plots_proj.columns else None
                    plot_name_col = next((c for c in ["name", "Name", "plot_name", "PlotName"] if c in plots_proj.columns), None)
                    export_df = pd.DataFrame({
                        "plot_uid": plots_proj["plot_uid"],
                        "accessibility_score": plots_proj["accessibility_score"],
                    })
                    if plot_id_col:
                        export_df["plot_id"] = plots_proj[plot_id_col]
                    if plot_name_col:
                        export_df["plot_name"] = plots_proj[plot_name_col]
                    export_cols = [c for c in ["plot_uid", "plot_id", "plot_name", "accessibility_score"] if c in export_df.columns]
                    export_df = export_df[export_cols]
                    os.makedirs(os.path.dirname(ACCESSIBILITY_CSV_PATH), exist_ok=True)
                    export_df.to_csv(ACCESSIBILITY_CSV_PATH, index=False, encoding="utf-8-sig")
                    print(f"已导出可达性结果 CSV: {ACCESSIBILITY_CSV_PATH}")

                    # 回到经纬度用于 folium
                    plots_gdf = plots_proj.to_crs(epsg=4326)
                    plots_gdf = plots_gdf.drop(columns=["centroid"], errors="ignore")
                    bus_gdf_4326 = bus_proj.to_crs(epsg=4326)

                    # 构建 plot -> 有效 bus stop (<=400m) 动态连线数据
                    for idx, row in plots_gdf.iterrows():
                        plot_uid = row["plot_uid"]
                        centroid_ll = [row.geometry.centroid.y, row.geometry.centroid.x]
                        valid_idx = valid_bus_indices_all[idx]
                        links = []
                        for bidx in valid_idx:
                            b_row = bus_gdf_4326.loc[bidx]
                            links.append({
                                "lat": float(b_row.geometry.y),
                                "lon": float(b_row.geometry.x),
                                "code": str(b_row.get(bus_code_col, "")),
                                "name": str(b_row.get(bus_name_col, "")),
                            })
                        gravity_links_by_plot[plot_uid] = {
                            "centroid": centroid_ll,
                            "stops": links,
                        }

                    # 颜色映射：用分位数掐头去尾，避免极端值绑架全图
                    score_min = float(plots_gdf["accessibility_score"].quantile(0.05)) if len(plots_gdf) else 0.0
                    score_max = float(plots_gdf["accessibility_score"].quantile(0.95)) if len(plots_gdf) else 1.0
                    if score_min == score_max:
                        score_max = float(plots_gdf["accessibility_score"].max()) if len(plots_gdf) else (score_min + 1e-9)
                    if score_max <= score_min:
                        score_max = score_min + 1e-9
                    colormap = cm.LinearColormap(
                        colors=["#ffffcc", "#fd8d3c", "#e31a1c", "#800026"],
                        vmin=score_min,
                        vmax=score_max,
                    )
                    gravity_ok = True
                except Exception as gravity_err:
                    print(f"重力模型计算失败，回退到仅显示 plots: {gravity_err}")
                    plots_gdf = plots_gdf.to_crs(epsg=4326)
                    plots_gdf["plot_uid"] = [f"plot_{i}" for i in range(len(plots_gdf))]
                    plots_gdf["accessibility_score"] = 0.0

                def get_initial_color(feature):
                    score = feature["properties"].get("accessibility_score", 0) or 0
                    if gravity_ok and colormap is not None:
                        return colormap(float(score))
                    return "#F279BC"

                plots_gdf["accessibility_score_4dp"] = (
                    pd.to_numeric(plots_gdf["accessibility_score"], errors="coerce")
                    .fillna(0.0)
                    .map(lambda v: f"{float(v):.4f}")
                )
                tooltip_fields = [
                    f for f in ["fid", "real_area", "open_ratio", "clutter_ratio", "accessibility_score_4dp"]
                    if f in plots_gdf.columns
                ]
                tooltip_alias_lookup = {
                    "fid": "FID",
                    "real_area": "real_area",
                    "open_ratio": "open_ratio",
                    "clutter_ratio": "clutter_ratio",
                    "accessibility_score_4dp": "accessibility_score",
                }
                tooltip_aliases = [tooltip_alias_lookup[f] for f in tooltip_fields]

                plots_json_data = json.loads(plots_gdf.to_json())
                for feature in plots_json_data["features"]:
                    feature["properties"]["_init_color"] = get_initial_color(feature)
                    feature["properties"]["_layer_kind"] = "potential"

                plots_base_data = json.loads(plots_gdf.to_json())
                for feature in plots_base_data["features"]:
                    feature["properties"]["_init_color"] = "#F279BC"
                    feature["properties"]["_layer_kind"] = "base"

                plots_matched_data = json.loads(plots_gdf.to_json())
                for feature in plots_matched_data["features"]:
                    feature["properties"]["_init_color"] = "#BFF205"
                    feature["properties"]["_layer_kind"] = "matched"

                def _unified_plot_style(feature):
                    return {
                        "color": "#F279BC",
                        "weight": 0,
                        "opacity": 0,
                        "stroke": False,
                        "fill": True,
                        "fillColor": feature["properties"].get("_init_color", "#F279BC"),
                        "fillOpacity": 0.8,
                        "className": "plot-feature",
                    }

                base_plots_geojson = folium.GeoJson(
                    plots_base_data,
                    name="Plots (QGIS)",
                    pane="plots_pane",
                    show=True,
                    style_function=_unified_plot_style,
                    tooltip=folium.GeoJsonTooltip(
                        fields=tooltip_fields,
                        aliases=tooltip_aliases,
                        localize=True,
                        sticky=False,
                    ) if tooltip_fields else None,
                )
                base_plots_geojson.add_to(m)

                plots_geojson = folium.GeoJson(
                    plots_json_data,
                    name="Pedestrian traffic potential",
                    pane="plots_pane",
                    show=True,
                    style_function=_unified_plot_style,
                    tooltip=folium.GeoJsonTooltip(
                        fields=tooltip_fields,
                        aliases=tooltip_aliases,
                        localize=True,
                        sticky=False,
                    ) if tooltip_fields else None,
                )
                plots_geojson.add_to(m)

                matched_plots_geojson = folium.GeoJson(
                    plots_matched_data,
                    name="Matched plots",
                    pane="plots_pane",
                    show=True,
                    style_function=lambda _: {
                        "color": "#BFF205",
                        "weight": 0,
                        "opacity": 0,
                        "stroke": False,
                        "fill": True,
                        "fillColor": "#BFF205",
                        "fillOpacity": 0,
                        "className": "plot-feature",
                    },
                    tooltip=folium.GeoJsonTooltip(
                        fields=tooltip_fields,
                        aliases=tooltip_aliases,
                        localize=True,
                        sticky=False,
                    ) if tooltip_fields else None,
                )
                matched_plots_geojson.add_to(m)
                if gravity_ok and colormap is not None:
                    colormap.caption = "Pedestrian traffic potential (Gravity accessibility score)"
                    colormap.add_to(m)

                # bus stop circle markers
                if bus_gdf_4326 is not None:
                    bus_layer = folium.FeatureGroup(name="Bus Stops", show=True)
                    for _, b_row in bus_gdf_4326.iterrows():
                        b_code = str(b_row.get(bus_code_col, ""))
                        b_name = str(b_row.get(bus_name_col, ""))
                        folium.CircleMarker(
                            location=[b_row.geometry.y, b_row.geometry.x],
                            radius=4,
                            stroke=False,
                            weight=1,
                            fill=True,
                            fill_color="#9CD9B6",
                            fill_opacity=1.0,
                            tooltip=f"BusStopCode: {b_code}<br>Name: {b_name}",
                            popup=folium.Popup(f"<b>BusStopCode:</b> {b_code}<br><b>Name:</b> {b_name}", max_width=260),
                            isBusStopMarker=True,
                            pane="busstop_pane",
                        ).add_to(bus_layer)
                    bus_layer.add_to(m)
                plots_added = True
                print(f"已叠加 plots 图层，共 {len(plots_gdf)} 个要素。")
            except Exception as e:
                print(f"读取 plots 图层失败，已跳过: {e}")

    # 叠加研究边界图层（可选）
    if STUDY_BOUNDARY_GPKG_PATH:
        if gpd is None:
            print("未安装 geopandas，跳过 boundary 图层。请先运行: pip install geopandas")
        elif not os.path.exists(STUDY_BOUNDARY_GPKG_PATH):
            print(f"boundary 文件不存在，跳过图层: {STUDY_BOUNDARY_GPKG_PATH}")
        else:
            try:
                if STUDY_BOUNDARY_LAYER_NAME:
                    boundary_gdf = gpd.read_file(STUDY_BOUNDARY_GPKG_PATH, layer=STUDY_BOUNDARY_LAYER_NAME)
                else:
                    boundary_gdf = gpd.read_file(STUDY_BOUNDARY_GPKG_PATH)

                if boundary_gdf.crs is None:
                    print("警告: boundary 图层无 CRS 信息，默认按 EPSG:4326 处理。")
                    boundary_gdf = boundary_gdf.set_crs(epsg=4326, allow_override=True)
                else:
                    boundary_gdf = boundary_gdf.to_crs(epsg=4326)

                boundary_style = {
                    "color": "#000000",
                    "weight": 0.3,
                    "dashArray": "6, 6",
                    "fillOpacity": 0.0,
                    "className": "study-boundary-line",
                }
                folium.GeoJson(
                    boundary_gdf.to_json(),
                    name="Study Boundary (1km)",
                    pane="boundary_pane",
                    style_function=lambda _: boundary_style,
                ).add_to(m)
                boundary_added = True
                print(f"已叠加 boundary 图层，共 {len(boundary_gdf)} 个要素。")
            except Exception as e:
                print(f"读取 boundary 图层失败，已跳过: {e}")
    
    # 遍历你的 filtered dataframe，把坐标全部打上 marker
    for idx, row in filtered_df.iterrows():
        lat = row[LAT_COLUMN]
        lon = row[LON_COLUMN]
        marker_id = row[ID_COLUMN]
        marker_id_str = re.sub(r"\.0$", "", str(marker_id))
        
        # 根据启动时已扫描的图片索引查找，避免固定文件名模板匹配失败
        image_path = image_by_fid.get(marker_id_str)

        if image_path:
            ext = os.path.splitext(image_path)[1].lower()
            mime = "image/png" if ext == ".png" else "image/jpeg"
            with open(image_path, "rb") as f:
                img_base64 = base64.b64encode(f.read()).decode("utf-8")

            # 点击点位时才显示嵌入图片
            popup_html = f"""
            <div style="width:260px">
                <b>FID:</b> {marker_id_str}<br>
                <img src="data:{mime};base64,{img_base64}" style="width:240px;height:auto;margin-top:6px;border-radius:6px;">
            </div>
            """
        else:
            popup_html = f"<b>FID:</b> {marker_id_str}<br><span style='color:#cc0000'>No image found</span>"

        # 统一改为轻量圆点：绿色（与边界线同色）
        folium.CircleMarker(
            location=[lat, lon],
            radius=3,
            color='#F2BE7E',
            fill=True,
            fill_color='#F2BE7E',
            fill_opacity=0.9,
            popup=folium.Popup(popup_html, max_width=220),
            tooltip=f"FID: {marker_id_str}",
            isPointMarker=True,
            pane="points_pane"
        ).add_to(points_layer)

    points_layer.add_to(m)
        
    # 在页面中加入边界线样式调节控件（仅当 boundary 图层存在时）
    if boundary_added:
        control_html = """
        <div id="boundary-style-panel" style="
            position: fixed;
            bottom: 10px;
            right: 10px;
            z-index: 9999;
            background: rgba(0,0,0,0.75);
            color: #fff;
            padding: 10px 12px;
            border-radius: 8px;
            font-family: Arial, sans-serif;
            font-size: 12px;
            width: 220px;">
            <div style="font-weight:700; margin-bottom:8px;">Boundary Style</div>
            <div style="margin-bottom:8px;">
                <label>Stroke Width: <span id="boundary-width-value">0.3</span></label>
                <input id="boundary-width-slider" type="range" min="0.1" max="5" step="0.1" value="0.3" style="width:100%;">
            </div>
            <div>
                <label>Dash Gap: <span id="boundary-dash-value">6</span></label>
                <input id="boundary-dash-slider" type="range" min="1" max="30" step="1" value="6" style="width:100%;">
            </div>
        </div>
        """
        m.get_root().html.add_child(folium.Element(control_html))

        control_js = """
        <script>
        (function () {
            function updateBoundaryStyle() {
                var w = document.getElementById('boundary-width-slider').value;
                var g = document.getElementById('boundary-dash-slider').value;
                document.getElementById('boundary-width-value').innerText = w;
                document.getElementById('boundary-dash-value').innerText = g;
                document.querySelectorAll('.study-boundary-line').forEach(function (el) {
                    el.style.stroke = '#000000';
                    el.style.strokeWidth = w;
                    el.style.strokeDasharray = '6 ' + g;
                });
            }
            var widthSlider = document.getElementById('boundary-width-slider');
            var dashSlider = document.getElementById('boundary-dash-slider');
            if (widthSlider && dashSlider) {
                widthSlider.addEventListener('input', updateBoundaryStyle);
                dashSlider.addEventListener('input', updateBoundaryStyle);
                updateBoundaryStyle();
            }
        })();
        </script>
        """
        m.get_root().html.add_child(folium.Element(control_js))

    # Plot 筛选面板 + 统一交互逻辑
    if plots_added:
        filter_html = f"""
        <div id="plot-filter-panel" style="
            position: fixed;
            top: 220px;
            left: 10px;
            z-index: 9999;
            background: rgba(255,255,255,0.95);
            color: #111;
            padding: 12px;
            border-radius: 8px;
            box-shadow: 0 1px 8px rgba(0,0,0,0.25);
            font-family: Arial, sans-serif;
            font-size: 12px;
            width: 260px;">
            <div style="font-weight:700; margin-bottom:8px;">Plot Filter</div>
            <div style="margin-bottom:8px;">
                <label>open_ratio >= </label>
                <input id="open-min-input" type="number" min="0" max="1" step="0.01" placeholder="0~1" style="width:120px; padding:2px 4px;">
            </div>
            <div style="margin-bottom:8px;">
                <label>clutter_ratio <= </label>
                <input id="clutter-max-input" type="number" min="0" max="1" step="0.01" placeholder="0~1" style="width:120px; padding:2px 4px;">
            </div>
            <div style="margin-bottom:8px;">
                <label>area range</label>
                <div style="display:flex; align-items:center; gap:6px; margin-top:4px;">
                    <input id="area-min" type="number" step="0.01" placeholder="min (no limit)" style="width:110px; padding:2px 4px;">
                    <span>~</span>
                    <input id="area-max" type="number" step="0.01" placeholder="max (no limit)" style="width:110px; padding:2px 4px;">
                </div>
                <div style="margin-top:2px; color:#555;">unit: {AREA_UNIT}</div>
            </div>
            <div style="display:flex; gap:8px; margin-bottom:8px;">
                <button id="apply-filter-btn" style="flex:1; padding:5px 8px; border:1px solid #777; border-radius:4px; background:#f4f4f4; cursor:pointer;">Confirm</button>
                <button id="clear-filter-btn" style="flex:1; padding:5px 8px; border:1px solid #777; border-radius:4px; background:#f4f4f4; cursor:pointer;">Clear</button>
            </div>
            <div style="font-size:11px; color:#444;">Matched plots: <span id="plot-visible-count">All</span></div>
        </div>
        """
        m.get_root().html.add_child(folium.Element(filter_html))

        gravity_links_json = json.dumps(gravity_links_by_plot, ensure_ascii=False) if gravity_links_by_plot else "{}"
        super_js = f"""
        <script>
        (function () {{
            var gravityLinks = {gravity_links_json};
            var mapObj = null;
            var activeLines = null;
            var lockedPlotId = null;
            var lockedPlotLayer = null;
            var isFilterActive = false;

            function resolveMapObj() {{
                var direct = window["{m.get_name()}"];
                if (direct && direct.eachLayer) return direct;
                for (var key in window) {{
                    if (key.startsWith('map_') && window[key] && window[key].eachLayer) {{
                        return window[key];
                    }}
                }}
                return null;
            }}

            function bootstrap(tries) {{
                mapObj = resolveMapObj();
                if (!mapObj) {{
                    if (tries <= 0) return;
                    setTimeout(function() {{ bootstrap(tries - 1); }}, 120);
                    return;
                }}
                if (!activeLines) activeLines = L.layerGroup().addTo(mapObj);
                bindEvents();
                applyPlotFilter();
            }}

            function num(v) {{
                var n = parseFloat(v);
                return Number.isFinite(n) ? n : NaN;
            }}

            function clamp01(v) {{
                if (!Number.isFinite(v)) return NaN;
                return Math.min(1, Math.max(0, v));
            }}

            function checkMatch(p) {{
                var openInput = document.getElementById('open-min-input');
                var clutterInput = document.getElementById('clutter-max-input');
                var areaMinInput = document.getElementById('area-min');
                var areaMaxInput = document.getElementById('area-max');
                if (!openInput || !clutterInput || !areaMinInput || !areaMaxInput) return true;

                var openMinRaw = openInput.value;
                var clutterMaxRaw = clutterInput.value;
                var areaMinRaw = areaMinInput.value;
                var areaMaxRaw = areaMaxInput.value;
                var openMinNum = num(openMinRaw);
                var clutterMaxNum = num(clutterMaxRaw);
                var openMin = Number.isFinite(openMinNum) ? clamp01(openMinNum) : -Infinity;
                var clutterMax = Number.isFinite(clutterMaxNum) ? clamp01(clutterMaxNum) : Infinity;
                var areaMin = areaMinRaw === '' ? -Infinity : Number(areaMinRaw);
                var areaMax = areaMaxRaw === '' ? Infinity : Number(areaMaxRaw);

                if (openMinRaw === '' && clutterMaxRaw === '' && areaMinRaw === '' && areaMaxRaw === '') {{
                    isFilterActive = false;
                    return true;
                }}
                isFilterActive = true;

                if (!Object.prototype.hasOwnProperty.call(p, 'open_ratio') ||
                    !Object.prototype.hasOwnProperty.call(p, 'clutter_ratio') ||
                    !Object.prototype.hasOwnProperty.call(p, 'real_area')) {{
                    return false;
                }}

                var openVal = num(p.open_ratio);
                var clutterVal = num(p.clutter_ratio);
                var areaVal = num(p.real_area);
                return Number.isFinite(openVal) && Number.isFinite(clutterVal) && Number.isFinite(areaVal) &&
                       openVal >= openMin && clutterVal <= clutterMax && areaVal >= areaMin && areaVal <= areaMax;
            }}

            function setLayerState(layer, isHoveredOrClicked) {{
                var p = layer.feature.properties || {{}};
                var match = checkMatch(p);
                var initColor = p._init_color || '#F279BC';
                var layerKind = p._layer_kind || 'potential';
                var baseColor = (layerKind === 'base') ? '#F279BC' : initColor;
                if (isHoveredOrClicked) {{
                    layer.setStyle({{
                        weight: 2,
                        color: '#888888',
                        dashArray: '6,4',
                        stroke: true,
                        fillOpacity: 1.0,
                        fillColor: baseColor
                    }});
                }} else {{
                    if (layerKind === 'matched') {{
                        if (match && isFilterActive) {{
                            layer.setStyle({{
                                weight: 1,
                                color: '#BFF205',
                                stroke: true,
                                fillOpacity: 0.9,
                                fillColor: '#BFF205'
                            }});
                            if (layer.getElement()) layer.getElement().style.pointerEvents = 'auto';
                        }} else {{
                            layer.setStyle({{
                                weight: 0,
                                color: 'transparent',
                                stroke: false,
                                fillOpacity: 0.0,
                                fillColor: '#BFF205'
                            }});
                            if (layer.getElement()) layer.getElement().style.pointerEvents = 'none';
                        }}
                    }} else if (match) {{
                        layer.setStyle({{
                            weight: isFilterActive ? 2 : 0,
                            color: isFilterActive ? '#BFF205' : 'transparent',
                            stroke: isFilterActive,
                            fillOpacity: (layerKind === 'base') ? 1.0 : 0.8,
                            fillColor: baseColor
                        }});
                        if (layer.getElement()) layer.getElement().style.pointerEvents = 'auto';
                    }} else {{
                        layer.setStyle({{
                            weight: 0,
                            stroke: false,
                            fillOpacity: (layerKind === 'base') ? 1.0 : 0.15,
                            fillColor: (layerKind === 'base') ? '#F279BC' : '#888888'
                        }});
                        if (layer.getElement()) layer.getElement().style.pointerEvents = 'auto';
                    }}
                }}
            }}

            function applyPlotFilter() {{
                if (!mapObj) return;
                var visibleCount = 0;
                var matchedById = {{}};
                mapObj.eachLayer(function (layer) {{
                    if (!(layer instanceof L.GeoJSON)) return;
                    layer.eachLayer(function(subLayer) {{
                        if (!(subLayer instanceof L.Path)) return;
                        if (!subLayer.feature || !subLayer.feature.properties || !subLayer.feature.properties.plot_uid) return;
                        var p = subLayer.feature.properties;
                        var match = checkMatch(p);
                        if (match) matchedById[p.plot_uid] = true;
                        if (subLayer !== lockedPlotLayer) setLayerState(subLayer, false);
                    }});
                }});
                visibleCount = Object.keys(matchedById).length;
                var counter = document.getElementById('plot-visible-count');
                if (counter) counter.innerText = isFilterActive ? String(visibleCount) : "All";
            }}

            function drawLines(plotId) {{
                if (!activeLines) return;
                activeLines.clearLayers();
                var item = gravityLinks[plotId];
                if (!item || !item.centroid || !item.stops) return;
                var c = item.centroid;
                item.stops.forEach(function(stop) {{
                    L.polyline([[c[0], c[1]], [stop.lat, stop.lon]], {{
                        color: '#8B0000',
                        weight: 1.2,
                        opacity: 0.85,
                        dashArray: '6,4'
                    }}).addTo(activeLines);
                }});
            }}

            function clearLines() {{
                if (activeLines) activeLines.clearLayers();
            }}

            function bindEvents() {{
                if (!mapObj) return;
                var applyBtn = document.getElementById('apply-filter-btn');
                var clearBtn = document.getElementById('clear-filter-btn');
                if (applyBtn) applyBtn.addEventListener('click', applyPlotFilter);
                if (clearBtn) clearBtn.addEventListener('click', function() {{
                    document.getElementById('open-min-input').value = '';
                    document.getElementById('clutter-max-input').value = '';
                    document.getElementById('area-min').value = '';
                    document.getElementById('area-max').value = '';
                    applyPlotFilter();
                }});

                var boundByPid = {{}};
                mapObj.eachLayer(function(layer) {{
                    if (!(layer instanceof L.GeoJSON)) return;
                    layer.eachLayer(function(plotLayer) {{
                        if (!(plotLayer instanceof L.Path)) return;
                        if (!plotLayer.feature || !plotLayer.feature.properties) return;
                        var pid = plotLayer.feature.properties.plot_uid;
                        if (!pid) return;
                        var kind = plotLayer.feature.properties._layer_kind || 'potential';
                        if (kind !== 'potential') return;
                        if (boundByPid[pid]) return;
                        boundByPid[pid] = true;

                        plotLayer.on('mouseover', function() {{
                            if (lockedPlotId === null) {{
                                drawLines(pid);
                                setLayerState(plotLayer, true);
                            }}
                        }});
                        plotLayer.on('mouseout', function() {{
                            if (lockedPlotId === null) {{
                                clearLines();
                                setLayerState(plotLayer, false);
                            }} else if (lockedPlotId !== pid) {{
                                setLayerState(plotLayer, false);
                            }}
                        }});
                        plotLayer.on('click', function(e) {{
                            L.DomEvent.stopPropagation(e);
                            if (lockedPlotId === pid) {{
                                lockedPlotId = null;
                                setLayerState(lockedPlotLayer, false);
                                lockedPlotLayer = null;
                                clearLines();
                            }} else {{
                                if (lockedPlotLayer) setLayerState(lockedPlotLayer, false);
                                lockedPlotId = pid;
                                lockedPlotLayer = plotLayer;
                                setLayerState(plotLayer, true);
                                drawLines(pid);
                            }}
                        }});
                    }});
                }});

                mapObj.on('click', function() {{
                    if (lockedPlotLayer) setLayerState(lockedPlotLayer, false);
                    lockedPlotId = null;
                    lockedPlotLayer = null;
                    clearLines();
                }});
            }}

            bootstrap(50);
        }})();
        </script>
        """
        m.get_root().html.add_child(folium.Element(super_js))

    # 左下角颜色图例
    legend_html = """
    <div id="map-legend" style="
        position: fixed;
        left: 10px;
        bottom: 10px;
        z-index: 9999;
        background: rgba(255,255,255,0.95);
        border: 1px solid #cfcfcf;
        border-radius: 8px;
        box-shadow: 0 1px 6px rgba(0,0,0,0.2);
        padding: 10px 12px;
        font-family: Arial, sans-serif;
        font-size: 12px;
        color: #222;
        min-width: 190px;">
        <div style="font-weight:700; margin-bottom:8px;">Legend</div>
        <div style="display:flex; align-items:center; margin-bottom:6px;">
            <span style="display:inline-block; width:14px; height:14px; background:#F279BC; margin-right:8px;"></span>
            <span>Plot base / low potential</span>
        </div>
        <div style="display:flex; align-items:center; margin-bottom:6px;">
            <span style="display:inline-block; width:14px; height:4px; background:#BFF205; margin-right:8px;"></span>
            <span>Matched plots border</span>
        </div>
        <div style="display:flex; align-items:center; margin-bottom:6px;">
            <span style="display:inline-block; width:14px; height:14px; background:#9CD9B6; border-radius:50%; margin-right:8px;"></span>
            <span>Bus Stops</span>
        </div>
        <div style="display:flex; align-items:center; margin-bottom:4px;">
            <span style="display:inline-block; width:14px; height:14px; background:#F2BE7E; border-radius:50%; margin-right:8px;"></span>
            <span>GSVs Points</span>
        </div>
        <div style="margin-top:6px; color:#555; font-size:11px;">
            Non-matched plots are dimmed gray.
        </div>
    </div>
    """
    m.get_root().html.add_child(folium.Element(legend_html))

    # 导出文件
    folium.LayerControl(collapsed=False).add_to(m)
    os.makedirs(os.path.dirname(OUTPUT_MAP), exist_ok=True)
    m.save(OUTPUT_MAP)
    print(f"Done! 交互地图已生成，去双击打开: {OUTPUT_MAP}")
else:
    print("Error: 匹配失败。请务必检查 CSV 里的 ID 列名是否写对，或者提取出来的 fid 格式是否一致。")