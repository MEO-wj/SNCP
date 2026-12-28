"""构建食材级营养成分表：前端食物目录 + USDA SR Legacy 原始 CSV 补充项。

前端 SNCP-app/constants/food-catalog.ts 已收录 186 项 USDA SR Legacy 数据，
本脚本先解析这份单一来源，再用 USDA 官方 SR Legacy CSV 补齐中餐常用食材
（淀粉、醋、干辣椒、部分蔬菜和调味料），每条记录都带 fdc_id 以便溯源。
"""

from __future__ import annotations

import csv
import io
import json
import re
import urllib.request
import zipfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SOURCE = PROJECT_ROOT / "SNCP-app" / "constants" / "food-catalog.ts"
OUTPUT = PROJECT_ROOT / "ai_end" / "data" / "dish_recipes" / "ingredients_nutrition.json"
SR_LEGACY_URL = "https://fdc.nal.usda.gov/fdc-datasets/FoodData_Central_sr_legacy_food_csv_2018-04.zip"
SR_LEGACY_CACHE = Path("/tmp/sr_legacy.zip")

NUTRIENTS = ("calories", "protein", "fat", "carbs", "fiber", "sodium", "sugar")
# USDA nutrient.csv 中的编号：能量、蛋白质、脂肪、碳水、膳食纤维、钠、糖
USDA_NUTRIENT_IDS = {"calories": "1008", "protein": "1003", "fat": "1004", "carbs": "1005",
                      "fiber": "1079", "sodium": "1093", "sugar": "2000"}

# 中餐配方常用但前端目录未收录的食材，按 SR Legacy 的 fdc_id 人工选定熟制或生鲜状态。
SUPPLEMENT = [
    ("cornstarch", "玉米淀粉", "condiment", 169698, "Cornstarch"),
    ("chili-pepper", "红辣椒", "vegetable", 170106, "Peppers, hot chili, red, raw"),
    ("wheat-flour", "小麦粉", "staple", 168894, "Wheat flour, white, all-purpose, enriched, bleached"),
    ("bamboo-shoots", "竹笋", "vegetable", 169211, "Bamboo shoots, cooked, boiled, drained, without salt"),
    ("napa-cabbage", "大白菜", "vegetable", 169337, "Cabbage, chinese (pe-tsai), cooked, boiled, drained, with salt"),
    ("bok-choy-cooked", "小白菜（熟）", "vegetable", 168517, "Cabbage, chinese (pak-choi), cooked, boiled, drained, with salt"),
    ("spinach-raw", "菠菜（生）", "vegetable", 168462, "Spinach, raw"),
    ("lotus-root", "莲藕", "vegetable", 169250, "Lotus root, raw"),
    ("taro", "芋头", "staple", 169308, "Taro, raw"),
    ("waterchestnut", "马蹄", "vegetable", 170066, "Waterchestnuts, chinese, (matai), raw"),
    ("mung-beans-cooked", "熟绿豆", "protein", 174257, "Mung beans, mature seeds, cooked, boiled, without salt"),
    ("scallion", "小葱", "vegetable", 170005, "Onions, spring or scallions (includes tops and bulb), raw"),
    ("chicken-thigh-roasted", "鸡腿肉（烤）", "protein", 172388, "Chicken, broilers or fryers, thigh, meat only, cooked, roasted"),
    ("pork-lean-cooked", "猪瘦肉（熟）", "protein", 167855, "Pork, fresh, composite of trimmed retail cuts (leg, loin, and shoulder), separable lean only, cooked"),
    ("duck-roasted", "烤鸭", "protein", 172409, "Duck, domesticated, meat and skin, cooked, roasted"),
    ("beef-tenderloin-grilled", "牛里脊（烤）", "protein", 170237, "Beef, loin, tenderloin steak, boneless, separable lean and fat, trimmed to 0\" fat, all grades, cooked, grilled"),
    ("cod-raw", "鳕鱼（生）", "protein", 171955, "Fish, cod, Atlantic, raw"),
    ("tilapia-raw", "罗非鱼（生）", "protein", 175176, "Fish, tilapia, raw"),
    ("catfish-cooked", "鲶鱼（熟）", "protein", 173714, "Fish, catfish, channel, wild, cooked, dry heat"),
    ("egg-raw", "鸡蛋（生）", "protein", 171287, "Egg, whole, raw, fresh"),
    ("tofu-raw-firm", "北豆腐（生）", "protein", 172475, "Tofu, raw, firm, prepared with calcium sulfate"),
    ("soybean-oil-cooking", "大豆油（烹调）", "condiment", 171411, "Oil, soybean, salad or cooking"),
    ("peanut-oil-cooking", "花生油（烹调）", "condiment", 171410, "Oil, peanut, salad or cooking"),
    ("sesame-oil-cooking", "芝麻油（烹调）", "condiment", 171016, "Oil, sesame, salad or cooking"),
    ("soy-sauce-shoyu", "酱油（日式）", "condiment", 174277, "Soy sauce made from soy and wheat (shoyu)"),
    ("soy-sauce-tamari", "酱油（无小麦）", "condiment", 174278, "Soy sauce made from soy (tamari)"),
    ("pork-belly-raw", "五花肉（生）", "protein", 167812, "Pork, fresh, belly, raw"),
    ("pork-shoulder-roasted", "猪肩肉（烤）", "protein", 167844, "Pork, fresh, shoulder, whole, separable lean and fat, cooked, roasted"),
    ("pork-leg-roasted", "猪后腿肉（烤）", "protein", 167815, "Pork, fresh, leg (ham), rump half, separable lean and fat, cooked, roasted"),
    ("chicken-breast-roasted", "鸡胸肉（烤）", "protein", 171477, "Chicken, broilers or fryers, breast, meat only, cooked, roasted"),
    ("chicken-thigh-skin-roasted", "鸡腿（带皮烤）", "protein", 173625, "Chicken, broilers or fryers, thigh, meat and skin, cooked, roasted"),
    ("chicken-leg-roasted", "鸡腿肉（烤）", "protein", 172380, "Chicken, broilers or fryers, leg, meat only, cooked, roasted"),
    ("chicken-wing-flour-fried", "鸡翅（裹粉炸）", "protein", 173629, "Chicken, broilers or fryers, wing, meat and skin, cooked, fried, flour"),
    ("duck-meat-roasted", "鸭肉（烤）", "protein", 172411, "Duck, domesticated, meat only, cooked, roasted"),
    ("beef-flank-braised", "牛腩/牛 flank（炖）", "protein", 168610, "Beef, flank, steak, separable lean only, trimmed to 0\" fat, choice, cooked, braised"),
    ("shrimp-fried", "虾仁（炸）", "protein", 171970, "Crustaceans, shrimp, mixed species, cooked, breaded and fried"),
    ("shrimp-moist", "虾仁（水煮）", "protein", 171971, "Crustaceans, shrimp, mixed species, cooked, moist heat (may contain additives to retain moisture)"),
    ("oyster-raw", "生蚝", "protein", 171978, "Mollusks, oyster, eastern, wild, raw"),
    ("mussel-cooked", "贻贝（熟）", "protein", 174217, "Mollusks, mussel, blue, cooked, moist heat"),
    ("squid-raw", "鱿鱼", "protein", 174223, "Mollusks, squid, mixed species, raw"),
    ("sesame-seeds-whole", "芝麻（整粒）", "snack", 170150, "Seeds, sesame seeds, whole, dried"),
    ("chili-powder", "辣椒粉", "condiment", 171319, "Spices, chili powder"),
    ("cayenne", "红椒粉", "condiment", 170932, "Spices, pepper, red or cayenne"),
    ("rice-flour-white", "粘米粉", "staple", 169714, "Rice flour, white, unenriched"),
    ("cornmeal-yellow", "玉米面", "staple", 168039, "Cornmeal, yellow (Navajo)"),
    ("baking-powder", "泡打粉", "condiment", 172804, "Leavening agents, baking powder, double-acting, straight phosphate"),
    ("mung-bean-sprouts", "绿豆芽", "vegetable", 170079, "Beans, mung, mature seeds, sprouted, canned, drained solids"),
    ("winter-melon", "冬瓜", "vegetable", 170475, "Waxgourd, (chinese preserving melon), cooked, boiled, drained, without salt"),
]

ENTRY = re.compile(
    r'food\("(?P<id>[a-z0-9-]+)",\s*"(?P<name>[^"]+)",\s*"(?P<category>[a-z]+)",\s*"[a-z]+",\s*'
    r'"(?P<hint>[^"]*)",\s*(?P<weight>\d+),\s*\{(?P<nutrition>.*?)\},\s*'
    r'usda\((?P<fdc_id>\d+),\s*"(?P<description>(?:[^"\\]|\\.)*)"\)',
    re.S,
)
FIELD = re.compile(r"(calories|protein|fat|carbs|fiber|sodium|sugar):\s*([\d.]+)")


def parse_frontend() -> list[dict]:
    text = SOURCE.read_text(encoding="utf-8")
    items = []
    for match in ENTRY.finditer(text):
        values = {name: float(value) for name, value in FIELD.findall(match["nutrition"])}
        missing = [name for name in NUTRIENTS if name not in values]
        if missing:
            raise ValueError(f"{match['id']} 缺少营养字段 {missing}")
        items.append({
            "id": match["id"], "name_zh": match["name"], "category": match["category"],
            "source": {"provider": "USDA FoodData Central", "dataType": "SR Legacy",
                       "fdcId": int(match["fdc_id"]), "description": match["description"]},
            "per_100g": {name: values[name] for name in NUTRIENTS},
        })
    declared = set(re.findall(r'^\s{2}food\("([a-z0-9-]+)"', text, re.M))
    if {i["id"] for i in items} != declared:
        raise ValueError("前端目录解析数量不符")
    return items


def _load_sr_legacy() -> tuple[dict[str, str], dict[str, dict[str, float]]]:
    if not SR_LEGACY_CACHE.exists():
        request = urllib.request.Request(SR_LEGACY_URL)
        with urllib.request.urlopen(request, timeout=300) as response:
            SR_LEGACY_CACHE.write_bytes(response.read())
    archive = zipfile.ZipFile(SR_LEGACY_CACHE)
    base = "FoodData_Central_sr_legacy_food_csv_2018-04/"

    def read(name: str) -> list[dict[str, str]]:
        with archive.open(base + name) as handle:
            return list(csv.DictReader(io.TextIOWrapper(handle, encoding="utf-8")))

    foods = {row["fdc_id"]: row["description"] for row in read("food.csv")}
    nutrients: dict[str, dict[str, float]] = {}
    wanted = set(USDA_NUTRIENT_IDS.values())
    for row in read("food_nutrient.csv"):
        if row["nutrient_id"] in wanted:
            nutrients.setdefault(row["fdc_id"], {})[row["nutrient_id"]] = float(row["amount"])
    return foods, nutrients


def build_supplement(foods: dict[str, str], nutrients: dict[str, dict[str, float]]) -> list[dict]:
    items = []
    for item_id, name_zh, category, fdc_id, description in SUPPLEMENT:
        fdc_id = str(fdc_id)
        if fdc_id not in foods or not foods[fdc_id].startswith(description.split(",")[0]):
            raise ValueError(f"SR Legacy 中找不到 {description} (fdc_id={fdc_id})")
        per_100g = {}
        for key, nutrient_id in USDA_NUTRIENT_IDS.items():
            # SR Legacy 对部分食材未单独分析糖，记为 null，换算时按 0 处理。
            per_100g[key] = nutrients[fdc_id].get(nutrient_id)
        items.append({
            "id": item_id, "name_zh": name_zh, "category": category,
            "source": {"provider": "USDA FoodData Central", "dataType": "SR Legacy",
                       "fdcId": int(fdc_id), "description": foods[fdc_id]},
            "per_100g": per_100g,
        })
    return items


if __name__ == "__main__":
    foods, nutrients = _load_sr_legacy()
    frontend = parse_frontend()
    supplement = build_supplement(foods, nutrients)
    combined = {item["id"]: item for item in frontend}
    for item in supplement:
        if item["id"] in combined:
            raise ValueError(f"补充项 {item['id']} 与前端目录重复")
        combined[item["id"]] = item
    data = {
        "unit": "每 100 克可食部",
        "nutrients": list(NUTRIENTS),
        "source": "USDA FoodData Central SR Legacy（公有领域）",
        "source_files": [str(SOURCE.relative_to(PROJECT_ROOT)), SR_LEGACY_URL],
        "count": len(combined),
        "ingredients": list(combined.values()),
    }
    OUTPUT.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已写入 {OUTPUT}，前端 {len(frontend)} 项 + 补充 {len(supplement)} 项 = {len(combined)} 项")
