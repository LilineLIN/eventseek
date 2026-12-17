import pandas as pd
from sklearn.preprocessing import MinMaxScaler
from pathlib import Path

# 1. 读入你从 QGIS 导出的最终原始数据
base_dir = Path(__file__).resolve().parent  # src/engine/
data_dir = base_dir.parent.parent / 'data'  # project_root/data/
input_file = data_dir / 'processed' / "Ultimate_SLOAP_Metrics.csv"
df = pd.read_csv(input_file)

# 2. 物理截断与清洗 (The Physical Cleaning)
# 剔除面积小于 20 平米的“幽灵地块”碎片
df_clean = df[df['Area_sqm'] >= 20].copy()

# 把极其夸张的围合度强制压平，保护神经网络的权重不被单一极值带偏
df_clean['Enclosure_Ratio'] = df_clean['Enclosure_Ratio'].clip(upper=5.0)

# 填补交通吸引力 Centrality 的 NaN 坑
# 强烈建议填 0。在空间逻辑上，既然它脱离了路网没算出来，说明它就是个彻底的“交通孤岛”，
# 0 完美契合了 SLOAP（剩余空间）极度缺乏可达性的负面特征。
df_clean['Centrality'] = df_clean['Centrality'].fillna(0)

# 终极防御：顺手把其他万一漏掉的 NaN 也抹平，防止 SOM 报错
df_clean = df_clean.fillna(0)

# 3. 归一化缩放 (Min-Max Scaling)
# 明确指定需要参与 SOM 训练的特征列（绝对不能把 Plot_ID 加进去！）
features = [
    'Area_sqm', 'Compactness', 'Connectivity', 'Openness_Ratio', 
    'Shade_Ratio', 'Enclosure_Ratio', 'Flatness', 'Centrality'
]

# 初始化缩放器，强制把数值变动幅度统一拉平到 0 到 1 之间
scaler = MinMaxScaler()
df_clean[features] = scaler.fit_transform(df_clean[features])

# 4. 导出纯净数据
output_file = data_dir / 'processed' / "SLOAP_Ready_for_SOM.csv"
df_clean.to_csv(output_file, index=False)

print("Data Cleaning Complete.")
print(f"Remaining valid plots: {len(df_clean)}")
print(f"Check Max values (should all be 1.0):\n{df_clean[features].max()}")