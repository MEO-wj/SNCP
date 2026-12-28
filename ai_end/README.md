# AI End

`ai_end` 是仓库里的 AI 能力层，职责不是单独提供 HTTP 服务，而是作为 `backend/` 的内部模块，为识图、营养分析和推荐提供统一入口。

## 目录作用

```text
ai_end/
├── services/
│   ├── ai_service.py            # AI 能力总入口
│   ├── dish_nutrition.py        # 菜品按标准配方换算营养素
│   ├── food_catalog_service.py  # 本地食物库匹配与整理
│   └── yolo_food_service.py     # 自训练 YOLO 菜品检测
├── scripts/                     # 服务内容构建脚本（配方、营养表）
├── skills/
│   ├── recognition_skill.py
│   └── recipe_recommendation_skill.py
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

## 当前职责

- 统一编排 AI 调用顺序
- 管理识图与推荐相关的提示词结构
- 复用本地食物目录做匹配和兜底
- 在模型不可用时，尽量返回可继续使用的降级结果

## 能力入口

当前后端通过 `ai_end.services.ai_service.AIService` 调用以下能力：

- 食物识别 `recognize_foods`
- 食谱草稿抽取 `extract_recipe_draft`
- 营养分析 `analyze_nutrition`
- 食谱推荐 `recommend_recipes`

## 调用优先级

AI 能力不是硬绑定单一模型，当前整体策略是：

1. 如果配置了独立 `AI_*` 远端接口，优先走远端服务
2. 否则优先走智谱
3. 最后退到本地规则或本地目录匹配

这个设计的目标是两件事：

- 尽量复用现成稳定能力
- 即使模型不可用，主流程也不要直接断掉

## 与后端的关系

- 路由入口在 `backend/routes/ai.py`
- 配置统一由 `backend/config.py` 提供
- AI 调用量记录由 `backend/repository/admin_dashboard_repository.py` 落库

也就是说，`ai_end` 自己不管用户、数据库和 HTTP 状态码，它只负责“拿到输入后尽量产出稳定结果”。

## 新人最该先看哪些文件

1. `services/ai_service.py`
2. `services/food_catalog_service.py`
3. `skills/recognition_skill.py`
4. `skills/recipe_recommendation_skill.py`

## 开发注意点

- 改返回结构时，要同步看前端 `SNCP-app/types/ai.ts`
- 改识图规则时，优先复用本地食物目录和现有 skill
- 改推荐逻辑时，注意缓存和 `library_only` 语义
- 任何私有 `_meta_*` 字段都不应该直接暴露给前端

## 相关文档

