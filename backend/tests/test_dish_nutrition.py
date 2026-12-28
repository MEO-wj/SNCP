import json
from pathlib import Path

import pytest

from ai_end.services.dish_nutrition import NUTRIENTS, estimate, estimate_by_model_class, list_dishes

# 数据文件与模块共用同一份输入，测试里手工按公式重算期望值做交叉验证。
DATA_DIR = Path(__file__).resolve().parents[2] / 'ai_end' / 'data' / 'dish_recipes'


def _load_recipes():
    return json.loads((DATA_DIR / 'recipes.json').read_text(encoding='utf-8'))


def _load_ingredient_nutrition():
    data = json.loads((DATA_DIR / 'ingredients_nutrition.json').read_text(encoding='utf-8'))
    return {item['id']: item['per_100g'] for item in data['ingredients']}


def _round_nutrient(name, value):
    """复现模块的舍入规则：sodium 保留 1 位，其余保留 2 位。"""
    return round(value, 1) if name == 'sodium' else round(value, 2)


def _raw_totals(recipe):
    """按配方手算一份菜品的营养素总量（未缩放、未四舍五入）。"""
    nutrition = _load_ingredient_nutrition()
    totals = {name: 0.0 for name in NUTRIENTS}
    for ingredient in recipe['ingredients']:
        per_100g = nutrition[ingredient['id']]
        for name in NUTRIENTS:
            totals[name] += (per_100g.get(name) or 0.0) * (ingredient['grams'] / 100)
    return totals


def test_default_serving_matches_manual_calculation():
    recipe = _load_recipes()[0]
    result = estimate(recipe['dish_id'])

    assert result['dish_id'] == recipe['dish_id']
    assert result['name_zh'] == recipe['name_zh']
    assert result['grams'] == recipe['serving_g']
    # protein 按配方手算：sum(grams_i / 100 * per_100g_protein)，再四舍五入 2 位。
    manual_protein = sum(
        (item['grams'] / 100) * (_load_ingredient_nutrition()[item['id']]['protein'] or 0.0)
        for item in recipe['ingredients']
    )
    assert result['total']['protein'] == pytest.approx(manual_protein, abs=0.005)


def test_double_serving_doubles_total():
    recipe = _load_recipes()[0]
    raw = _raw_totals(recipe)
    doubled = estimate(recipe['dish_id'], grams=recipe['serving_g'] * 2)['total']

    for name in NUTRIENTS:
        assert doubled[name] == _round_nutrient(name, raw[name] * 2)


def test_range_is_total_plus_minus_20_percent():
    recipe = _load_recipes()[0]
    result = estimate(recipe['dish_id'])
    raw = _raw_totals(recipe)

    for name in NUTRIENTS:
        low, high = result['range'][name]
        assert low == _round_nutrient(name, raw[name] * 0.8)
        assert high == _round_nutrient(name, raw[name] * 1.2)
        assert result['total'][name] == _round_nutrient(name, raw[name])


def test_unknown_dish_id_raises_key_error():
    with pytest.raises(KeyError):
        estimate('not_a_dish')


def test_estimate_by_model_class_matches_estimate():
    recipe = _load_recipes()[0]

    assert estimate_by_model_class(recipe['model_class_id']) == estimate(recipe['dish_id'])
    assert estimate_by_model_class(str(recipe['model_class_id']), grams=100) == estimate(recipe['dish_id'], grams=100)


def test_unknown_model_class_raises_key_error():
    with pytest.raises(KeyError):
        estimate_by_model_class(9999)


def test_list_dishes_returns_all_69():
    dishes = list_dishes()

    assert len(dishes) == 69
    assert dishes[0]['dish_id'] == _load_recipes()[0]['dish_id']
    assert set(dishes[0]) == {'dish_id', 'name_zh', 'model_class_id', 'serving_g', 'confidence'}
