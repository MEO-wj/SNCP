"""菜品营养换算模块。

基于人工整理的菜品配方（recipes.json）与食材营养素数据
（ingredients_nutrition.json），把菜品份量换算为七项营养素。
仅依赖标准库，加载时读入数据，之后全部为纯函数计算。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

# 换算结果包含的七项营养素，顺序与数据文件保持一致。
NUTRIENTS = ('calories', 'protein', 'fat', 'carbs', 'fiber', 'sodium', 'sugar')

_DATA_DIR = Path(__file__).resolve().parents[1] / 'data' / 'dish_recipes'

with (_DATA_DIR / 'recipes.json').open(encoding='utf-8') as _f:
    _RECIPES: list[dict[str, Any]] = json.load(_f)

with (_DATA_DIR / 'ingredients_nutrition.json').open(encoding='utf-8') as _f:
    _NUTRITION_DATA: dict[str, Any] = json.load(_f)

with (_DATA_DIR / 'dish_model_map.json').open(encoding='utf-8') as _f:
    _MODEL_CLASS_TO_DISH: dict[str, str] = json.load(_f)

# 对外保留估算值及缺失项标记，缺失的营养素不进入记餐及推荐。
_INCOMPLETE = {
    item["id"]: {key for key in NUTRIENTS if item["per_100g"].get(key) is None}
    for item in _NUTRITION_DATA["ingredients"]
}
_INGREDIENT_NUTRITION: dict[str, dict[str, float]] = {
    item['id']: {name: float(item['per_100g'].get(name) or 0.0) for name in NUTRIENTS}
    for item in _NUTRITION_DATA['ingredients']
}

# dish_id -> 配方，便于按主键查找。
_RECIPES_BY_ID: dict[str, dict[str, Any]] = {recipe['dish_id']: recipe for recipe in _RECIPES}


def _round_nutrient(name: str, value: float) -> float:
    """营养素统一四舍五入，sodium 以毫克计保留 1 位，其余保留 2 位。"""
    return round(value, 1) if name == 'sodium' else round(value, 2)


def estimate(dish_id: str, grams: float | None = None) -> dict[str, Any]:
    """把一道菜换算为营养素。

    grams 为食用克数，缺省时取配方的 serving_g；未知 dish_id 抛 KeyError。
    返回每百克营养素（per_100g）、总营养素（total，按 grams 缩放）
    以及 total 上下浮动 20% 的区间（range）。
    """
    recipe = _RECIPES_BY_ID.get(dish_id)
    if recipe is None:
        raise KeyError(dish_id)

    serving_g = float(recipe['serving_g'])
    eaten_g = serving_g if grams is None else float(grams)

    # 先按配方累加出一份配方的营养素总量，再推导每百克与实际食用量。
    raw_totals = {name: 0.0 for name in NUTRIENTS}
    for ingredient in recipe['ingredients']:
        per_100g = _INGREDIENT_NUTRITION[ingredient['id']]
        factor = float(ingredient['grams']) / 100.0
        for name in NUTRIENTS:
            raw_totals[name] += per_100g[name] * factor

    scale = eaten_g / serving_g
    return {
        'incomplete': sorted(set().union(*(_INCOMPLETE[i["id"]] for i in recipe["ingredients"]))),
        'dish_id': dish_id,
        'name_zh': recipe['name_zh'],
        'confidence': recipe.get('confidence', 'unknown'),
        'note': recipe.get('note', ''),
        'grams': round(eaten_g, 2),
        'per_100g': {name: _round_nutrient(name, raw_totals[name] * 100.0 / serving_g) for name in NUTRIENTS},
        'total': {name: _round_nutrient(name, raw_totals[name] * scale) for name in NUTRIENTS},
        'range': {
            name: (_round_nutrient(name, raw_totals[name] * scale * 0.8),
                   _round_nutrient(name, raw_totals[name] * scale * 1.2))
            for name in NUTRIENTS
        },
    }


def estimate_by_model_class(model_class_id: int, grams: float | None = None) -> dict[str, Any]:
    """按 YOLO 模型类号换算菜品营养素，未知类号抛 KeyError。"""
    dish_id = _MODEL_CLASS_TO_DISH.get(str(model_class_id))
    if dish_id is None:
        raise KeyError(model_class_id)
    return estimate(dish_id, grams)


def list_dishes() -> list[dict[str, Any]]:
    """列出全部菜品的基本信息，供选择与展示使用。"""
    return [
        {
            'dish_id': recipe['dish_id'],
            'name_zh': recipe['name_zh'],
            'model_class_id': recipe['model_class_id'],
            'serving_g': recipe['serving_g'],
            'confidence': recipe['confidence'],
        }
        for recipe in _RECIPES
    ]


__all__ = [
    'NUTRIENTS',
    'estimate',
    'estimate_by_model_class',
    'list_dishes',
]
