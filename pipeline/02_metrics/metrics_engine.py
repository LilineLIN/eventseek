import argparse
from pathlib import Path

import pandas as pd
import geopandas as gpd
import numpy as np


def parse_args():
    parser = argparse.ArgumentParser(description="SLOAP Metrics Engine")
    
    # 默认路径基于脚本位置：src/engine/，数据在 ../../data/
    parser.add_argument("--input-dir", default=str(Path(__file__).resolve().parent.parent.parent / "data" / "input"), help="输入数据所在文件夹")

    parser.add_argument("--gpkg", default="SLOAP_3414_Final.gpkg", help="GPKG 文件名或路径")
    parser.add_argument("--topo-csv", default=str(Path(__file__).resolve().parent.parent.parent / "data" / "processed" / "Fixed_mean_numpoints.csv"), help="地形/路口 CSV 文件名或路径")
    parser.add_argument("--open-csv", default="open_len.csv", help="开敞线长 CSV 文件名或路径")
    parser.add_argument("--shade-csv", default="shade_area.csv", help="遮阴面积 CSV 文件名或路径")
    parser.add_argument("--encl-csv", default="Urban Form & Enclosure_1.csv", help="围合高度 CSV 文件名或路径")
    parser.add_argument("--output-dir", default=str(Path(__file__).resolve().parent.parent.parent / "data" / "processed"), help="输出文件夹路径（不填则使用 input-dir）")
    parser.add_argument("--output-csv", default="Ultimate_SLOAP_Metrics.csv", help="输出 CSV 文件名或路径")
    return parser.parse_args()


def resolve_path(input_dir: Path, raw_path: str) -> Path:
    candidate = Path(raw_path)
    return candidate if candidate.is_absolute() else input_dir / candidate

print("=== 🚀 启动 SLOAP 终极数据结算引擎 ===")
args = parse_args()
input_dir = Path(args.input_dir).resolve()
output_dir = Path(args.output_dir).resolve() if args.output_dir else input_dir
output_path = resolve_path(output_dir, args.output_csv)

# ==========================================
# 1. 几何类基础 (Geometry) - 读取 GPKG
# ==========================================
print("正在读取 GPKG 空间数据...")
gpkg_path = resolve_path(input_dir, args.gpkg)
gdf = gpd.read_file(gpkg_path)

# 确保坐标系是 3414（防御性代码）
if gdf.crs.to_string() != 'EPSG:3414':
    gdf = gdf.to_crs('EPSG:3414')

# 一键结算几何指标
gdf['Area_sqm'] = gdf.geometry.area
gdf['Perim_m'] = gdf.geometry.length
gdf['Compactness'] = (4 * np.pi * gdf['Area_sqm']) / (gdf['Perim_m'] ** 2)

# 剥离空间信息，转换为纯数据表（加速后续计算）
df_base = pd.DataFrame(gdf.drop(columns='geometry'))

# ==========================================
# 2. 读取各种属性 CSV
# ==========================================
print("正在读取 QGIS 导出的属性特征...")
df_topo = pd.read_csv(resolve_path(input_dir, args.topo_csv))    # 包含 _mean (坡度), NUMPOINTS (路口)
df_open = pd.read_csv(resolve_path(input_dir, args.open_csv))    # 包含 open_len (开敞线长)
df_shade = pd.read_csv(resolve_path(input_dir, args.shade_csv))  # 包含 shade_area (遮阴面积)
df_encl = pd.read_csv(resolve_path(input_dir, args.encl_csv))    # 包含 final_height_mean (建筑高度)

# [核心修复区] 修复 QGIS 空间相交产生的“碎块化”数据
# 把同一块地里的多块树荫、多段开敞边界汇总
df_shade = df_shade.groupby('Plot_ID')['shade_area'].sum().reset_index()
df_open = df_open.groupby('Plot_ID')['open_len'].sum().reset_index()

# ==========================================
# 3. 终极表连接 (Merge)
# ==========================================
print("正在执行数据融合 (Table Merging)...")
df = df_base.merge(df_topo, on='Plot_ID', how='left')
df = df.merge(df_open, on='Plot_ID', how='left')
df = df.merge(df_shade, on='Plot_ID', how='left')
df = df.merge(df_encl, on='Plot_ID', how='left')

# 防御性填充 (Fill NA)
# 没路口、没树荫、完全封闭(没开敞线)、周围没楼的，一律填 0
df.fillna({'open_len': 0, 'shade_area': 0, 'final_height_mean': 0, 'NUMPOINTS': 0, '_mean': 0}, inplace=True)

# ==========================================
# 4. 结算高级业务指标 (The Final Ratios)
# ==========================================
print("正在结算 Urban Design 指标...")

# -> 聚集类潜力 (Gather)
# Flatness 平整度：用 1/(1+slope) 翻转逻辑，坡度越小平整度越接近1
df['Flatness'] = 1 / (1 + df['_mean'])
# 假设你的 df_base 里已经带着之前用 aggregate 算的 Gravity_PT，直接用作 Centrality
if 'Gravity_PT' in df.columns:
    df['Centrality'] = df['Gravity_PT']

# -> 流动类潜力 (Flow)
df['Connectivity'] = df['NUMPOINTS']
# 开敞率 = 开敞长度 / 总周长 (clip(upper=1.0) 防止 QGIS 拓扑误差导致结果 > 1)
df['Openness_Ratio'] = (df['open_len'] / df['Perim_m']).clip(upper=1.0)

# -> 停留类潜力 (Linger)
df['Shade_Ratio'] = (df['shade_area'] / df['Area_sqm']).clip(upper=1.0)
df['D_value'] = df['Area_sqm'] ** 0.5
# 围合度 = 周边平均高度 / 场地等效宽度 (加 1e-5 防止小概率的除 0 报错)
df['Enclosure_Ratio'] = df['final_height_mean'] / (df['D_value'] + 1e-5)

# ==========================================
# 5. 过滤清洗与导出
# ==========================================
# 提取最终用于 SOM 的 The Chosen Ones (去除冗余中间件)
final_features = [
    'Plot_ID', 'Area_sqm', 'Compactness', 
    'Connectivity', 'Openness_Ratio', 
    'Shade_Ratio', 'Enclosure_Ratio', 'Flatness'
]
if 'Centrality' in df.columns:
    final_features.append('Centrality')

df_ultimate = df[final_features].copy()

# 检查是否有异常无穷大值
df_ultimate.replace([np.inf, -np.inf], 0, inplace=True)

print("数据预览 (Top 5):")
print(df_ultimate.head())

# 导出终极 CSV
output_path.parent.mkdir(parents=True, exist_ok=True)
df_ultimate.to_csv(output_path, index=False)
print(f"=== ✅ [{output_path}] 导出成功，随时可以送入 SOM ! ===")