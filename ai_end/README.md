# AI End

`ai_end` 是仓库里的 AI 能力层，职责不是单独提供 HTTP 服务，而是作为 `backend/` 的内部模块，为识图、营养分析和推荐提供统一入口。

## 目录作用

```text
ai_end/
├── services/
│   ├── ai_service.py            # AI 能力总入口
│   ├── dish_nutrition.py        # 菜品按标准配方换算营养素
│   ├── food_catalog_service.py  # 本地食物库匹配与整理
│   └── local_dish_recognition.py # 自训练 YOLO 菜品检测
├── scripts/                     # 服务内容构建脚本（配方、营养表）
├── skills/
│   ├── recognition_skill.py
│   └── recipe_localization_skill.py
├── data/
│   ├── food_catalog.py                  # 前端同步的 58 项食物目录
│   └── dish_recipes/                    # 菜品配方与营养换算数据
│       ├── recipes.json                 # 69 类菜品的标准配方
│       ├── ingredients_nutrition.json   # 234 项食材每 100g 营养素（USDA SR Legacy）
│       ├── dish_model_map.json          # 模型类号到菜品的映射
│       ├── sources.json                 # 数据来源与许可证记录
│       └── README.md
├── models/
│   ├── full_uec69.pt                    # 服务使用的 69 类菜品模型权重（不进 git）
│   └── yolo_food/                       # 旧模型类别映射
├── web/                                 # 本地菜品识别测试页
└── README.md
```

训练数据集、基础预训练权重、训练脚本和训练产物统一放在仓库根目录的 `train/`，不混入服务目录。

## 识图与营养换算链路

当前采用“菜品识别加标准配方”方案，不依赖食材分割模型：

1. `services/yolo_food_service.py` 用自训练的 69 类菜品模型（`models/full_uec69.pt`）定位整盘菜。
2. `data/dish_recipes/dish_model_map.json` 把模型类号映射到 `recipes.json` 中的菜品，69 类全部有配方，其中 41 类为高识别率。
3. `services/dish_nutrition.estimate` 按配方克数乘以 `ingredients_nutrition.json` 的每 100g 营养素累加，输出点估计和 ±20% 区间。

食材营养素全部来自 USDA FoodData Central SR Legacy（公有领域），每条带 `fdcId` 可溯源；菜品配比为人工按常见做法整理，`confidence` 标为 `medium`。数据来源调研和换算示例见 `data/dish_recipes/README.md`。

## 调用链路

`services/ai_service.py` 处理识图、食谱草稿和用户主动请求的营养分析。新图先运行本地模型。无结果、低置信度、推理失败或附带提示词时，最多调用一次视觉模型。同图重试直接复核。纯文字优先匹配目录。

`backend/services/recommendation_workflow.py` 统一推荐接口。`recommendation_agent.py` 使用已确认餐次和健康档案计算约束、营养得分及兴趣。`services/literec_service.py` 负责向量检索，排序由 PostgreSQL 保存。普通推荐不调用文本生成。

`services/recipe_crawler_service.py` 仅读取固定来源。入库、校验与任务调度见 `backend/services/cook1cook_service.py`。模型只能协助整理混杂的原文或解析管理员采集指令。

[Agent 实施与迁移](../docs/Agent实施TODO.md) 记录本地验证、配置与迁移方式。
