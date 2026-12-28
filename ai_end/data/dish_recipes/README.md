# 菜品标准配方库（第一阶段）

本目录保存菜品到食材配比的映射数据。每个菜品一份标准配方，食材名称链接到 `ai_end/data/food_catalog.py` 的食物目录或 USDA FoodData Central，用于把识别出的菜品换算为营养素。

## 数据来源

- 食材营养素：USDA FoodData Central（SR Legacy，公有领域），项目已在前端食物目录中使用同一来源。
- 菜品配方：先由人工按常见做法整理食材及占比，后续再接入 RecipeNLG 等公开食谱数据扩充。
- 菜品范围：覆盖 `train/runs/full_uec69` 当前模型全部 69 类中餐菜品。其中 41 类验证集 mAP50 ≥ 0.6，配比可直接使用；另 28 类识别置信度较低，配比 `note` 已注明，估算结果应结合识别置信度解读。

## 文件说明

- `recipes.json`：菜品配方表，结构见下方。
- `README.md`：本说明。

```json
{
  "dish_id": "kung_pao_chicken",
  "name_zh": "宫保鸡丁",
  "serving_g": 200,
  "ingredients": [
    {"catalog_id": "chicken-breast", "grams": 120},
    {"name": "peanut", "grams": 20, "usda_fdc_id": 172430}
  ],
  "confidence": "medium",
  "source": "人工整理，参考常见做法"
}
```

`confidence` 取 `high`（权威食谱表）、`medium`（人工按常见做法整理）、`low`（推测）。

## 数据来源调研（2026-12-26 实测）

以下结论均来自当天经本机代理（`curl -x http://127.0.0.1:7897`）的实际访问结果，明细记录见 `sources.json`。

### USDA FoodData Central（SR Legacy / Foundation Foods）

美国农业部的食材级营养数据库，提供每 100g 能量与各营养素含量，数据为美国联邦政府作品、属公有领域，页面未附单独许可证文件。批量下载实测可用：`https://fdc.nal.usda.gov/download-datasets/` 列出全量 CSV（如 `FoodData_Central_csv_2026-10-29.zip`）与 SR Legacy 归档（`sr28abxl.zip`），二者均实测返回 zip 文件头，可程序化下载。食物体系以美国市场为主，中餐特有食材（如腐乳、淀粉类半成品）覆盖不全。定位：本项目食材营养素换算的唯一权威基准，`recipes.json` 中每个食材尽量挂 `usda_fdc_id`。

### FAO/INFOODS 食物成分表目录

联合国粮农组织维护的各国食物成分表目录，只做索引不直接分发数据，多数条目跳转各国官方机构。旧路径 `fao.org/infoods/infoods/tables-and-databases/en/` 已 404，现入口为 `https://www.fao.org/food-composition/tables-and-databases/en`。目录收录中国相关条目 11 条，含「(China, 2019) China Food Composition Table - standard edition 6, volume 2」，详情页明确标注 Print-only（印刷版）。定位：用于查找某国官方成分表的入口，不是数据源本身。

### 中国食物成分表（标准版第 6 版）

中国疾控中心营养与健康所编制、北京大学医学出版社出版的印刷版图书，FAO 条目确认 Print-only，无官方开放电子数据，官方购书入口 `https://nlc.chinanutri.cn/fq/`（实测可访问）。GitHub 等社区存在第三方转录项目，但未经验证、无授权声明，不可作为权威来源。定位：人工整理中餐配方时对照食材名与份量习惯的参考资料，不接入自动换算。

### Recipes5k（巴塞罗那大学 CVUB）

面向食物图像识别的菜品-食材标注集，Kaggle 有镜像 `terry9a9/recipes5k`（约 165MB），官方页 `ub.edu/cvub/recipes5k/` 当天 301 后超时。annotations 只给菜品类对应的食材名称列表，无克数。对 661 条类目（去重后 402 个基础菜名）做中餐关键词匹配：仅命中 15 个基础菜名（约 3.7%），其中 9 个是日式 Gyoza、1 个是墨西哥 Fried Rice Nachos，真正中式的只有酸辣汤一族 6 个；kung pao、chow mein、wonton、spring roll、tofu、fried noodle 等核心中餐词全部 0 命中，与本项目 YOLO 模型的中餐类别完全不重叠。数据未附明确开源许可证，仅作背景参考，不作配比来源。

### RecipeNLG（Glorf/recipenlg）

波兹南理工发布的 223 万条英文食谱（Recipe1M+ 同源 + 自行爬取），食材为自由文本加计量文字（如 1/2 cup），无标准克数。注意：`LykosNik/recipeNLG` 仓库不存在（GitHub 404），实际仓库为 `github.com/Glorf/recipenlg`，其 LICENSE 文件缺失（master/main 均无），官方数据站 `recipenlg.cs.put.poznan.pl` 当天超时。来源为英文食谱网站爬取，推断中餐覆盖极低（未做全量实测统计）。定位：仅在未来需要菜品做法文本参考时使用，不作权威营养配比来源。

### 结论

不存在覆盖中餐的权威菜品级营养配比库：权威数据源（USDA、各国成分表）只到食材粒度，菜品粒度数据源（Recipes5k、RecipeNLG）以欧美菜为主、无克数或无许可证。因此 `recipes.json` 的菜品配比必须人工整理，逐条标注 `confidence`，食材营养素统一经 USDA 数据换算，中餐特有食材优先对照《中国食物成分表》第 6 版人工录入。

## 换算示例

菜品营养换算模块位于 `ai_end/services/dish_nutrition.py`，模块加载时读入本目录的三个 JSON 文件（recipes.json、ingredients_nutrition.json、dish_model_map.json），之后全部为纯函数计算。下面的示例在仓库根目录 `SNCP/` 下运行：

```python
# 在仓库根目录 SNCP/ 下运行
import sys
sys.path.insert(0, '.')

from ai_end.services.dish_nutrition import estimate

r = estimate('kung_pao_chicken')
print(r)
```

实际输出（真实运行结果，未手写数字）：

```text
{'dish_id': 'kung_pao_chicken', 'name_zh': '宫保鸡丁', 'grams': 260.0, 'per_100g': {'calories': 246.45, 'protein': 17.13, 'fat': 16.29, 'carbs': 8.27, 'fiber': 0.99, 'sodium': 381.4, 'sugar': 3.73}, 'total': {'calories': 640.78, 'protein': 44.54, 'fat': 42.36, 'carbs': 21.51, 'fiber': 2.58, 'sodium': 991.6, 'sugar': 9.71}, 'range': {'calories': (512.62, 768.94), 'protein': (35.63, 53.45), 'fat': (33.89, 50.83), 'carbs': (17.21, 25.81), 'fiber': (2.07, 3.1), 'sodium': (793.3, 1189.9), 'sugar': (7.77, 11.65)}}
```

说明：`total` 按配方食材累加（`grams_i / 100 × per_100g`）并按食用克数缩放，缺省克数取 `serving_g`；`range` 为 `total` ± 20% 的区间；数值统一四舍五入，sodium 保留 1 位，其余保留 2 位。另有 `estimate_by_model_class(model_class_id, grams)` 按 YOLO 类号换算，`list_dishes()` 列出全部 69 道菜的基本信息。单元测试见 `backend/tests/test_dish_nutrition.py`。
