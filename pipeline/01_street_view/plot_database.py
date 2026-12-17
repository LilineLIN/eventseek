import os
import shutil
import pandas as pd
import re
from datetime import datetime

# ================= 1. 路径与配置 (Path Setup) =================
from pathlib import Path
BASE_DIR = Path(__file__).resolve().parents[2]  # repository root

# 输入文件优先从 data/input/ 读取；回退到外部原始路径
POINTS_CSV = str(BASE_DIR / "data" / "input" / "gsv_points_joined.csv")
PLOTS_CSV = str(BASE_DIR / "data" / "input" / "plots_info.csv")
SOURCE_IMAGE_DIR = str(BASE_DIR / "data" / "external" / "GSV_JALAN")  # Street View images, not included in the repo
OUTPUT_BASE_DIR = str(BASE_DIR / "data" / "input")  # 输出 Excel 到 data/input/

os.makedirs(OUTPUT_BASE_DIR, exist_ok=True)

# ================= 2. 数据处理与统计 (Data Processing) =================
df_pts = pd.read_csv(POINTS_CSV)
df_plots = pd.read_csv(PLOTS_CSV)

# 精准匹配你现在的异构表头
PLOT_FID_IN_POINTS = 'fid_2'  # 点位表 (gsv_points_joined.csv) 里代表 Plot 的编号
PLOT_FID_IN_PLOTS = 'fid'     # 面图层 (plots_info.csv) 里的原始 Plot 编号
PHOTO_COL = 'image_name'      # 你手搓出来的照片文件名列
AREA_COL = 'real_area'        # 新计算的面积列

# 统一 fid / 文件名的字符串格式：
# - 去掉 pandas 读出来的 .0（例如 17.0 -> 17）
# - 去掉首尾空格，避免 os.path.exists 永远匹配不到
df_pts[PLOT_FID_IN_POINTS] = (
    df_pts[PLOT_FID_IN_POINTS]
    .astype(str)
    .str.replace(r"\.0$", "", regex=True)
    .str.strip()
)
df_plots[PLOT_FID_IN_PLOTS] = (
    df_plots[PLOT_FID_IN_PLOTS]
    .astype(str)
    .str.replace(r"\.0$", "", regex=True)
    .str.strip()
)
df_pts[PHOTO_COL] = df_pts[PHOTO_COL].astype(str).str.strip()

# 核心逻辑：按 fid_2 分组，统计每个 plot 抓取了多少张照片 (total)
photo_counts = df_pts.groupby(PLOT_FID_IN_POINTS).size().reset_index(name='total')

# 横向合并：拿着 plots 表的 fid 去匹配 points 表的 fid_2
db = pd.merge(df_plots[[PLOT_FID_IN_PLOTS, AREA_COL]], photo_counts, left_on=PLOT_FID_IN_PLOTS, right_on=PLOT_FID_IN_POINTS, how='left')

# 过滤掉没有照片的 plot，填补空缺，转换数据类型
db['total'] = db['total'].fillna(0).astype(int)
db = db[db['total'] > 0].copy()

# 卸磨杀驴：合并完就把重复的 fid_2 删掉，保持 Database 极致干净
if PLOT_FID_IN_POINTS in db.columns and PLOT_FID_IN_POINTS != PLOT_FID_IN_PLOTS:
    db = db.drop(columns=[PLOT_FID_IN_POINTS])

# ================= 3. 预留空列与写入公式 (Database Generation) =================
db['open'] = ""
db['edge'] = ""
db['clutter'] = ""

# 重新推导了 Excel 的列号位置：
# A: fid, B: real_area, C: total, D: open, E: edge, F: clutter
# 所以计算列在 G (open_ratio) 和 H (clutter_ratio)

excel_output_path = os.path.join(OUTPUT_BASE_DIR, "Plot_Database_Template.xlsx")

try:
    with pd.ExcelWriter(excel_output_path, engine='openpyxl') as writer:
        db.to_excel(writer, index=False, sheet_name='Data')
        worksheet = writer.sheets['Data']
        
        # 遍历每一行，写入动态 ratio 公式 (从第 2 行开始)
        for row_num in range(2, len(db) + 2):
            # 公式 = D(open) / C(total), = F(clutter) / C(total)
            worksheet[f'G{row_num}'] = f'=IF(C{row_num}>0, D{row_num}/C{row_num}, 0)'
            worksheet[f'H{row_num}'] = f'=IF(C{row_num}>0, F{row_num}/C{row_num}, 0)'
            
        # 给公式列加上 Header
        worksheet['G1'] = 'open_ratio'
        worksheet['H1'] = 'clutter_ratio'
except PermissionError:
    # 常见原因：文件已在 Excel 中打开/被占用，或该文件只读
    # 回退到时间戳文件，确保工作流能继续
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    fallback_path = os.path.join(OUTPUT_BASE_DIR, f"Plot_Database_Template_{timestamp}.xlsx")
    print(f"[WARN] 写入默认模板失败（PermissionError），改写入: {fallback_path}")
    with pd.ExcelWriter(fallback_path, engine='openpyxl') as writer:
        db.to_excel(writer, index=False, sheet_name='Data')
        worksheet = writer.sheets['Data']
        
        for row_num in range(2, len(db) + 2):
            worksheet[f'G{row_num}'] = f'=IF(C{row_num}>0, D{row_num}/C{row_num}, 0)'
            worksheet[f'H{row_num}'] = f'=IF(C{row_num}>0, F{row_num}/C{row_num}, 0)'
            
        worksheet['G1'] = 'open_ratio'
        worksheet['H1'] = 'clutter_ratio'
    excel_output_path = fallback_path

print(f"Database 模板已完美生成：{excel_output_path}。请去填数字！")

# ================= 4. 自动化归类照片 (Folder Creation & Copy) =================
print("开始硬核分发照片至各个 plot 的专属文件夹...")
success_count = 0

# 👇 新增：在这里固定你想要存放所有 Plot 文件夹的总路径 (请换成你的真实路径)
target_fixed_path = str(BASE_DIR / "output" / "plot_classify")
os.makedirs(target_fixed_path, exist_ok=True) # 确保这个外层总文件夹存在

for _, row in db.iterrows():
    plot_fid = str(row[PLOT_FID_IN_PLOTS])
    
    # 👇 修改：使用刚才固定的 target_fixed_path 来建专属文件夹
    plot_folder = os.path.join(target_fixed_path, f"Plot_{plot_fid}")
    os.makedirs(plot_folder, exist_ok=True)
    
    # 从原始点位表中，捞出所有属于这个 plot_fid 的照片
    plot_photos = df_pts[df_pts[PLOT_FID_IN_POINTS] == plot_fid][PHOTO_COL].tolist()
    printed_missing = 0
    
    for photo_name in plot_photos:
        photo_name = str(photo_name).strip()
        src_path = os.path.join(SOURCE_IMAGE_DIR, photo_name)
        dst_path = os.path.join(plot_folder, photo_name)
        
        # 物理 Copy
        if os.path.exists(src_path):
            shutil.copy2(src_path, dst_path)
            success_count += 1
        else:
            if printed_missing < 5:
                print(f"[WARN] 找不到源图片文件: {src_path}")
                printed_missing += 1

print(f"Workflow 跑通！共创建 {len(db)} 个独立文件夹，成功 copy {success_count} 张原图。")