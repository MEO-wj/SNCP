"""保留原文作待审依据，营养数据不交给文本模型补写。"""

from __future__ import annotations

import re

from opencc import OpenCC

from ai_end.data.food_catalog import FOOD_CATALOG
from ai_end.services.food_catalog_service import exact_food_id
from ai_end.skills.recipe_localization_skill import build_recipe_localization_messages, build_recipe_summary_messages
from backend.services.recipe_cover_service import compress_recipe_cover

_SIMPLIFIED = OpenCC("hk2s")
_FOODS = {row["id"]: row["nutrition"] for row in FOOD_CATALOG}
_LABELS = {"protein": "蛋白质", "fiber": "膳食纤维", "carbs": "碳水化合物"}

_PLACEHOLDER = re.compile(r"未命名食谱|食材\s*\d+|外部食[材谱]|其他食材|按常规步骤|未知食材|待核实")
_AMOUNT = r"(?:约|約)?(?:[\d./½¼¾]+(?:[-~至][\d.]+)?\s*[^\d]*|适量|適量|少许|少許|一撮)"
_NUTRIENTS = {
    "calories": ("calories", "calories|kcal|千卡|大卡"),
    "proteinContent": ("protein", "g|克"),
    "fatContent": ("fat", "g|克"),
    "carbohydrateContent": ("carbs", "g|克"),
    "fiberContent": ("fiber", "g|克"),
    "sodiumContent": ("sodium", "mg|毫克"),
    "sugarContent": ("sugar", "g|克"),
}


def _strings(value):
    if isinstance(value, str):
        value = re.split("[,，]", value)
    return [x.strip() for x in value if isinstance(x, str) and x.strip()] if isinstance(value, list) else []


def _chinese(value):
    return isinstance(value, str) and re.search(r"[\u4e00-\u9fff]", value) and not _PLACEHOLDER.search(value)


def _ingredient(line: str):
    line = line.strip()
    match = re.fullmatch(rf"(.+?)\s*({_AMOUNT})", line)
    if match:
        return {"name": match[1].strip(), "amount": match[2].strip()}
    # 不猜测“半杯花生”之类前置用量，交给模型按原文拆分。
    if re.match(r"[\d半]|[一二三四五六七八九十]+[勺匙杯克粒个個]", line):
        return {"name": "", "amount": ""}
    return {"name": line, "amount": ""}


def _steps(value):
    if isinstance(value, str):
        return [s.strip() for s in value.splitlines() if s.strip()]
    result = []
    for item in value or []:
        if isinstance(item, dict) and "itemListElement" in item:
            result.extend(_steps(item["itemListElement"]))
        else:
            result.append(item.get("text", "") if isinstance(item, dict) else item)
    return result


def _nutrition(values: dict) -> dict:
    result = {}
    for key, (field, unit) in _NUTRIENTS.items():
        match = re.fullmatch(rf"(\d+(?:\.\d+)?)\s*(?:{unit})", str(values.get(key, "")).strip(), re.I)
        if match:
            result[field] = float(match[1])
    return result


def _simplified(value):
    if isinstance(value, str):
        return _SIMPLIFIED.convert(value)
    if isinstance(value, list):
        return [_simplified(v) for v in value]
    if isinstance(value, dict):
        return {k: _simplified(v) for k, v in value.items()}
    return value


def simplify_recipe_fields(payload: dict) -> dict:
    """审核编辑也走同一套转换，保留来源链接、日期和各类标识。"""
    fields = {"name", "aliases", "cuisine", "food_category", "summary", "tags", "suitable_for",
              "steps", "ingredients", "meal_types", "textures", "flavors", "cooking_methods",
              "allergens", "nutrition_tags", "source_description", "source_yield"}
    return {k: _simplified(v) if k in fields else v for k, v in payload.items()}


def fetch_cover(raw, crawler) -> bytes:
    images = raw.get("image")
    images = images if isinstance(images, list) else [images]
    for image in images[:5]:
        if isinstance(image, dict):
            image = image.get("url") or image.get("contentUrl")
        if not isinstance(image, str) or not image.strip():
            continue
        try:
            return compress_recipe_cover(crawler.cover(image.strip()))
        except (ValueError, OSError):
            continue
    raise ValueError("缺少可下载且能解码的食谱封面")


def _enrich(recipe: dict, gateway) -> None:
    # 总量口径不明时只允许定性描述。原站未提供该项时可参考精确匹配的食材，不回填数值。
    values = recipe["nutrition"]
    foods = [_FOODS.get(item["food_id"], {}) for item in recipe["ingredients"]]
    nutrients = [label for key, label in _LABELS.items()
                 if values.get(key, 0) > 0 or (key not in values and any(food.get(key, 0) > 0 for food in foods))]
    fields = ("name", "cuisine", "food_category", "steps", "tags", "source_description")
    source = {key: recipe[key] for key in fields}
    source["ingredients"] = [i["name"] for i in recipe["ingredients"]]
    source["可用营养素"] = nutrients
    if not gateway.is_available("text"):
        raise ValueError("缺少可用的食谱简介文本模型")
    result = gateway.complete_json(build_recipe_summary_messages(source), pool_kind="text",
                                   max_tokens=700, response_format_type="json_object")
    summary = _simplified(result.get("summary"))
    if not _chinese(summary) or not 10 <= len(summary.strip()) <= 120:
        raise ValueError("模型未生成有效的中文食谱简介")
    mentioned = [label for label in _LABELS.values() if label in summary]
    if ((nutrients and not mentioned) or not set(mentioned).issubset(nutrients)
            or re.search(r"\d|https?://|富含|高蛋白|低脂|低糖|低盐|高纤|治疗|预防|治愈|降血|降糖|"
                         r"补血|补钙|增强免疫|维生素|矿物质|补铁|减肥|抗癌", summary, re.I)):
        raise ValueError("简介含未核实的营养或功效描述，或缺少可用营养信息")
    recipe.update(summary=summary.strip(), nutrition_tags=mentioned)
    for key in ("cooking_methods", "flavors", "textures", "meal_types"):
        labels = _strings(_simplified(result.get(key)))
        recipe[key] = [label for label in labels if _chinese(label) and len(label) <= 12][:5]


def normalize_recipe(raw: dict, external_id: str, url: str, gateway) -> dict:
    # 原文仅留在采集目录。转换业务文本，保留外部编号、链接及日期。
    raw = {k: _simplified(v) if k in {"name", "recipeIngredient", "recipeInstructions", "recipeCuisine",
                                      "recipeCategory", "description", "keywords", "recipeYield"} else v
           for k, v in raw.items()}
    lines = raw.get("recipeIngredient")
    steps = _steps(raw.get("recipeInstructions"))
    if not isinstance(lines, list) or not lines or not steps or not raw.get("name"):
        raise ValueError("缺少菜名、食材或步骤")
    if not all(isinstance(s, str) and s.strip() and not _PLACEHOLDER.search(s) for s in lines + steps):
        raise ValueError("食材或步骤存在空项、占位词")
    ingredients = [_ingredient(line) for line in lines]
    name = str(raw["name"]).strip().removesuffix("食譜").removesuffix("食谱")
    cuisine = "、".join(_strings(raw.get("recipeCuisine")))
    category = "、".join(_strings(raw.get("recipeCategory")))
    if _PLACEHOLDER.search(name):
        raise ValueError("菜名存在占位词")
    if not all(_chinese(x) for x in [name, *steps, *(i["name"] for i in ingredients)]):
        if not gateway.is_available("text"):
            raise ValueError("需要文本模型核对原文")
        localized = _simplified(gateway.complete_json(
            build_recipe_localization_messages({**raw, "recipeInstructions": steps}),
            pool_kind="text", max_tokens=4000, response_format_type="json_object",
        ))
        if localized.get("uncertain") is not False:
            raise ValueError("食材或步骤翻译待核实")
        name = localized["name"]
        cuisine = localized.get("cuisine") or cuisine
        category = localized.get("food_category") or category
        ingredients = localized["ingredients"]
        translated = localized["steps"]
        if len(ingredients) != len(lines) or len(translated) != len(steps):
            raise ValueError("模型增删了食材或步骤")
        for before, after in zip(lines + steps, [i["name"] + i["amount"] for i in ingredients] + translated):
            if re.findall(r"\d+(?:\.\d+)?", before) != re.findall(r"\d+(?:\.\d+)?", after):
                raise ValueError("原文和译文数量不一致")
        steps = translated
    if not all(_chinese(x) for x in [name, *steps, *(i["name"] for i in ingredients)]):
        raise ValueError("中文菜名、材料或步骤待核实")
    items = []
    for item in ingredients:
        label, amount = item["name"].strip(), item["amount"].strip()
        weight = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(?:克|公克|g)", amount, re.I)
        items.append({"name": label, "amount": amount, "food_id": exact_food_id(label),
                      "weight_g": float(weight[1]) if weight else None})
    portions = re.fullmatch(r"(\d+)\s*(?:人份|份|人)?", str(raw.get("recipeYield") or "").strip())
    nutrition = raw.get("nutrition") or {}
    serving = str(nutrition.get("servingSize") or "").strip()
    grams = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(?:克|公克|g)", serving, re.I)
    # 只有明确的单份营养标记才能作为评分依据，recipeYield 仅表示产量。
    basis = "per_serving" if re.fullmatch(r"(?:1|一)\s*(?:份|serving)", serving, re.I) else "unknown"
    if grams and float(grams[1]) > 0:
        basis = "per_serving"
    values = _nutrition(nutrition)
    recipe = {
        "source_description": str(raw.get("description") or "").strip(),
        "source_yield": raw.get("recipeYield"), "source_published_at": raw.get("datePublished"),
        "source_modified_at": raw.get("dateModified"),
        "serving_g": float(grams[1]) if grams else None,
        "external_id": external_id, "source_url": url, "source_provider": "Cook1Cook",
        "name": name, "cuisine": cuisine,
        "food_category": category, "ingredients": items, "steps": steps,
        "tags": _strings(raw.get("keywords")), "suitable_for": [],
        "servings": int(portions[1]) if portions else None, "nutrition_source": url,
        "nutrition_basis": basis, "nutrition": values,
    }
    _enrich(recipe, gateway)
    return recipe
