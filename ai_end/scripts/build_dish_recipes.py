"""构建 69 类中餐菜品的标准配方表。

输入：
- train/data/uec256_chinese_full/category_zh.json（菜名 -> UEC 类号）
- ai_end/models/yolo_food/label_names_zh.json（旧模型 key，仅精确同名才挂接）
- ai_end/data/dish_recipes/ingredients_nutrition.json（232 项可用食材及其营养）

输出：
- ai_end/data/dish_recipes/recipes.json：69 道菜的标准配方数组
- ai_end/data/dish_recipes/dish_model_map.json：UEC 类号 -> dish_id 映射

配比按中国家庭/食堂常见做法人工整理；USDA SR Legacy 缺失的中餐特有食材
（红薯粉、腐乳、豆瓣酱等）用最接近的既有食材替代，替代关系写入 note。
纯标准库实现，python3 直接运行。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DISH_DIR = PROJECT_ROOT / "ai_end" / "data" / "dish_recipes"
CATEGORY_FILE = PROJECT_ROOT / "train" / "data" / "uec256_chinese_full" / "category_zh.json"
LEGACY_FILE = PROJECT_ROOT / "ai_end" / "models" / "yolo_food" / "label_names_zh.json"
INGREDIENT_FILE = DISH_DIR / "ingredients_nutrition.json"
RECIPES_OUT = DISH_DIR / "recipes.json"
MAP_OUT = DISH_DIR / "dish_model_map.json"

SOURCE = "人工整理，参考常见做法；营养素来自 USDA SR Legacy"
# 份量与配比总和允许的最大偏差比例
TOLERANCE = 0.05
EXPECTED_DISH_COUNT = 69

# 69 道菜配比：前 41 道验证集 mAP50 ≥ 0.6，后 28 道识别置信度较低。(dish_id, 中文名, 一份克数, [(食材id, 克数), ...], 做法/替代说明)
# 克数总和必须等于 serving_g（脚本按 <=5% 校验，这里按整克配平）。
RECIPES = [
    ("stinky_tofu", "臭豆腐", 200, [
        ("tofu-firm", 150), ("soybean-oil", 20), ("chili-powder", 5),
        ("garlic", 5), ("cilantro", 5), ("soy-sauce", 10), ("distilled-vinegar", 5),
    ], "以卤水豆腐坯油炸近似臭豆腐，发酵卤水不计，蘸水按辣椒粉、酱油、醋计。"),
    ("pumpkin_pancake", "南瓜饼", 225, [
        ("pumpkin", 120), ("rice-flour-white", 60), ("sugar", 15),
        ("mung-beans-cooked", 18), ("peanut-oil", 12),
    ], "取豆沙馅南瓜饼为代表；糯米粉以粘米粉替代，豆沙以绿豆沙替代，按少油煎炸计。"),
    ("salt_pepper_shrimp", "椒盐虾", 180, [
        ("shrimp-fried", 150), ("garlic", 8), ("chili-pepper", 4),
        ("scallion", 8), ("salt", 2), ("peanut-oil", 8),
    ], "以裹粉炸虾仁近似整只椒盐虾，椒盐按蒜蓉、辣椒爆炒收尾计。"),
    ("braised_pork_rice", "卤肉饭", 450, [
        ("rice", 220), ("pork-belly-raw", 90), ("egg", 30), ("bok-choy", 40),
        ("onion", 25), ("garlic", 8), ("soy-sauce", 20), ("sugar", 7),
        ("peanut-oil", 5), ("scallion", 5),
    ], "台式卤肉饭；红葱头酥以洋葱近似，配半个卤蛋与烫青菜。"),
    ("chaozhou_oyster_omelet", "蚝烙", 255, [
        ("oyster", 80), ("egg", 90), ("cornstarch", 25), ("scallion", 10),
        ("cilantro", 5), ("fish-sauce", 10), ("peanut-oil", 25), ("soy-sauce", 10),
    ], "潮汕蚝烙；红薯粉以玉米淀粉替代，蘸鱼露，煎制用油偏多。"),
    ("fried_dough_stick", "油条", 125, [
        ("wheat-flour", 100), ("baking-powder", 2), ("salt", 1),
        ("sugar", 5), ("soybean-oil", 17),
    ], "两根油条约125克，吸油量并入计；传统矾碱膨松剂以泡打粉替代。"),
    ("chili_oil_wonton", "红油抄手", 220, [
        ("wonton-wrapper", 60), ("pork-tenderloin", 90), ("scallion", 10),
        ("ginger", 5), ("soy-sauce", 15), ("sesame-oil", 10), ("chili-powder", 5),
        ("sugar", 5), ("garlic", 5), ("cilantro", 5), ("soybean-oil", 10),
    ], "十个装；红油以辣椒粉加熟油近似，调味按酱油、糖、醋、蒜计。"),
    ("kung_pao_chicken", "宫保鸡丁", 260, [
        ("chicken-thigh", 150), ("peanut", 20), ("chili-pepper", 4),
        ("scallion", 15), ("garlic", 8), ("ginger", 5), ("soy-sauce", 15),
        ("sugar", 8), ("distilled-vinegar", 10), ("cornstarch", 5), ("peanut-oil", 20),
    ], "家庭版糊辣荔枝口，鸡腿肉按生重计，干辣椒爆香用油较多。"),
    ("taiwanese_oyster_omelet", "蚵仔煎", 275, [
        ("oyster", 70), ("egg", 100), ("cornstarch", 30), ("bok-choy", 25),
        ("scallion", 5), ("fish-sauce", 5), ("peanut-oil", 20),
        ("hoisin-sauce", 15), ("sugar", 5),
    ], "台湾蚵仔煎；红薯粉以玉米淀粉替代，甜辣酱以海鲜酱加糖近似。"),
    ("xiaolongbao", "小笼包", 230, [
        ("wheat-flour", 80), ("pork-tenderloin", 110), ("ginger", 5),
        ("scallion", 10), ("soy-sauce", 12), ("sesame-oil", 8), ("sugar", 5),
    ], "六只装；皮冻汤汁不计重，按调味肉馅灌汤口径近似。"),
    ("glutinous_oil_rice", "油饭", 340, [
        ("short-grain-rice", 200), ("pork-tenderloin", 55), ("shiitake", 20),
        ("shrimp-moist", 15), ("soy-sauce", 20), ("sesame-oil", 10),
        ("peanut-oil", 10), ("scallion", 10),
    ], "台式糯米油饭；糯米以短粒米近似，干虾米以水煮虾仁近似。"),
    ("lions_head_meatballs", "狮子头", 290, [
        ("pork-belly-raw", 70), ("pork-tenderloin", 80), ("waterchestnut", 25),
        ("egg-raw", 15), ("cornstarch", 8), ("ginger", 5), ("scallion", 8),
        ("napa-cabbage", 60), ("soy-sauce", 12), ("salt", 2), ("sesame-oil", 5),
    ], "清炖狮子头；按肥瘦三七开剁馅，马蹄碎增脆，垫大白菜慢炖。"),
    ("zhajiang_noodles", "炸酱面", 355, [
        ("egg-noodles", 180), ("pork-tenderloin", 60), ("hoisin-sauce", 25),
        ("soy-sauce", 10), ("cucumber", 50), ("scallion", 10),
        ("garlic", 5), ("soybean-oil", 15),
    ], "老北京炸酱面；甜面酱以海鲜酱近似，配黄瓜丝生食。"),
    ("twice_cooked_pork", "回锅肉", 320, [
        ("pork-belly-raw", 150), ("cabbage", 80), ("red-bell-pepper", 30),
        ("scallion", 10), ("miso", 10), ("chili-powder", 2), ("soy-sauce", 10),
        ("sugar", 5), ("ginger", 5), ("garlic", 8), ("peanut-oil", 10),
    ], "郫县豆瓣以味噌加辣椒粉近似发酵豆瓣的咸辣，蒜苗以卷心菜替代。"),
    ("shacha_meat_skewers", "沙茶肉串", 210, [
        ("pork-tenderloin", 160), ("peanut-butter", 12), ("fish-sauce", 10),
        ("chili-powder", 4), ("garlic-powder", 3), ("sugar", 8),
        ("honey", 5), ("soybean-oil", 8),
    ], "沙茶腌料以花生酱、鱼露、辣椒粉、蒜粉近似，炭烤刷薄油。"),
    ("rice_noodle_roll", "肠粉", 170, [
        ("rice-flour-white", 70), ("cornstarch", 10), ("egg-raw", 50),
        ("scallion", 8), ("soy-sauce", 18), ("sugar", 4), ("peanut-oil", 10),
    ], "取鸡蛋肠粉为代表；米浆以粘米粉加淀粉调制，浇豉油汁。"),
    ("beef_rice_bowl", "牛肉盖饭", 400, [
        ("rice", 220), ("beef-round", 90), ("onion", 40), ("soy-sauce", 20),
        ("sugar", 7), ("ginger", 5), ("sesame-oil", 5), ("soybean-oil", 8),
        ("scallion", 5),
    ], "盖饭版洋葱牛肉；肥牛片以牛后腿瘦肉近似，酱汁按酱油、糖计。"),
    ("minced_pork_noodles", "肉燥拌面", 320, [
        ("egg-noodles", 180), ("pork-tenderloin", 70), ("soy-sauce", 20),
        ("garlic", 8), ("onion", 10), ("sugar", 6), ("sesame-oil", 8),
        ("soybean-oil", 10), ("scallion", 8),
    ], "台式肉燥干拌面；油葱酥以洋葱近似，酱汁咸甜口。"),
    ("di_san_xian", "地三鲜", 380, [
        ("potato", 130), ("eggplant", 130), ("red-bell-pepper", 50),
        ("garlic", 10), ("soy-sauce", 15), ("sugar", 7),
        ("cornstarch", 8), ("soybean-oil", 30),
    ], "东北地三鲜；青椒以红甜椒近似，土豆、茄子过油后合烧。"),
    ("yuxiang_eggplant", "鱼香茄子", 300, [
        ("eggplant", 160), ("pork-tenderloin", 40), ("chili-powder", 5),
        ("garlic", 10), ("ginger", 5), ("scallion", 10), ("soy-sauce", 11),
        ("sugar", 11), ("distilled-vinegar", 10), ("cornstarch", 8),
        ("soybean-oil", 30),
    ], "泡椒以辣椒粉替代，鱼香味按糖、醋、酱油、蒜姜调出，茄子吸油多。"),
    ("beef_noodle_soup", "牛肉面", 350, [
        ("egg-noodles", 150), ("beef-round", 100), ("radish", 60),
        ("scallion", 15), ("cilantro", 5), ("salt", 4), ("sesame-oil", 6),
        ("soy-sauce", 10),
    ], "取清炖萝卜牛肉面为代表，汤以水为主不计重，牛肉按生重计。"),
    ("pickled_cabbage_fish", "酸菜鱼", 360, [
        ("tilapia", 180), ("napa-cabbage", 80), ("distilled-vinegar", 15),
        ("chili-pepper", 5), ("chili-powder", 3), ("garlic", 10), ("ginger", 8),
        ("scallion", 12), ("egg-white", 10), ("cornstarch", 10),
        ("soybean-oil", 25), ("salt", 2),
    ], "四川酸菜以醋腌大白菜近似，草鱼以罗非鱼替代，鱼片用蛋清浆制。"),
    ("eight_treasure_rice", "八宝饭", 310, [
        ("short-grain-rice", 180), ("butter", 8), ("sugar", 25),
        ("mung-beans-cooked", 50), ("dates", 15), ("raisins", 10),
        ("walnut", 10), ("peanut", 7), ("pumpkin-seeds", 5),
    ], "糯米以短粒米近似、猪油以黄油替代、蜜枣以椰枣替代、豆沙以绿豆沙替代。"),
    ("hot_pot", "火锅", 500, [
        ("beef-round", 120), ("tofu-soft", 100), ("napa-cabbage", 120),
        ("white-mushroom", 50), ("rice-noodles", 60), ("chili-powder", 8),
        ("soy-sauce", 15), ("sesame-oil", 10), ("garlic", 9), ("scallion", 8),
    ], "取单人清汤涮牛肉锅为单一代表；粉丝以米粉替代，汤底以水为主不计重，蘸料按酱油、麻油计。"),
    ("tianjin_rice", "天津面", 400, [
        ("rice", 220), ("crab", 50), ("egg-raw", 90), ("scallion", 10),
        ("soy-sauce", 15), ("cornstarch", 6), ("sesame-oil", 6), ("salt", 3),
    ], "按日式中华料理天津饭口径：蟹肉滑蛋盖饭，勾芡汁并入计。"),
    ("roast_duck", "烤鸭", 230, [
        ("duck-roasted", 120), ("wheat-flour", 45), ("hoisin-sauce", 15),
        ("scallion", 15), ("cucumber", 30), ("sugar", 5),
    ], "按片皮鸭带饼吃法计；荷叶饼以面粉薄饼近似，甜面酱以海鲜酱替代。"),
    ("three_cup_chicken", "三杯鸡", 230, [
        ("chicken-thigh", 160), ("sesame-oil", 15), ("soy-sauce", 20),
        ("ginger", 10), ("garlic", 10), ("sugar", 6), ("cilantro", 5),
        ("chili-pepper", 4),
    ], "米酒一杯不入营养表故略去，九层塔以香菜替代，麻油姜片爆香。"),
    ("spring_rolls", "春卷", 215, [
        ("wonton-wrapper", 50), ("cabbage", 60), ("carrot", 30),
        ("pork-tenderloin", 40), ("soy-sauce", 10), ("sesame-oil", 5),
        ("scallion", 5), ("soybean-oil", 15),
    ], "取猪肉蔬菜炸春卷为代表；春卷皮以馄饨皮近似，炸制吸油并入。"),
    ("hainanese_chicken_rice_boxed", "海南鸡饭（带饭）", 500, [
        ("rice", 250), ("chicken-thigh", 160), ("cucumber", 40),
        ("ginger", 10), ("scallion", 15), ("sesame-oil", 10), ("soy-sauce", 15),
    ], "便当版海南鸡饭；白斩鸡按带皮鸡腿生重计，姜蓉酱油蘸料并入。"),
    ("mapo_tofu", "麻婆豆腐", 300, [
        ("tofu-soft", 200), ("pork-tenderloin", 40), ("miso", 8),
        ("chili-powder", 3), ("garlic", 8), ("ginger", 5), ("scallion", 10),
        ("cornstarch", 5), ("soybean-oil", 15), ("soy-sauce", 6),
    ], "郫县豆瓣以味噌加辣椒粉近似，花椒麻味不计，按家常版计。"),
    ("braised_beef_noodle_soup", "红烧牛肉面", 410, [
        ("egg-noodles", 150), ("beef-flank-braised", 110), ("tomato", 50),
        ("onion", 30), ("soy-sauce", 20), ("chili-powder", 4), ("garlic", 6),
        ("ginger", 5), ("sesame-oil", 5), ("bok-choy", 30),
    ], "红烧底按番茄、洋葱加发酵豆瓣（味噌类）近似，牛肉按炖熟重计。"),
    ("sweet_sour_spare_ribs", "糖醋排骨", 340, [
        ("pork-loin", 220), ("sugar", 25), ("ketchup", 20),
        ("balsamic-vinegar", 15), ("soy-sauce", 10), ("cornstarch", 15),
        ("peanut-oil", 25), ("garlic", 10),
    ], "肋排以猪排瘦肉替代；糖醋汁按糖、香醋（黑醋）、番茄酱近似。"),
    ("cantonese_fried_noodles", "炒面（粤式）", 330, [
        ("egg-noodles", 180), ("cabbage", 60), ("carrot", 30),
        ("scallion", 15), ("soy-sauce", 15), ("oyster-sauce", 10),
        ("sesame-oil", 5), ("soybean-oil", 15),
    ], "取豉油皇炒面为单一代表；豆芽以卷心菜丝替代，蚝油提鲜。"),
    ("mooncake", "月饼", 160, [
        ("wheat-flour", 60), ("honey", 20), ("peanut-oil", 12),
        ("mung-beans-cooked", 55), ("sugar", 8), ("egg", 5),
    ], "取广式绿豆蓉月饼一枚为单一代表；莲蓉以绿豆沙替代，转化糖浆以蜂蜜近似。"),
    ("rice", "米饭", 200, [
        ("rice", 200),
    ], "一碗普通白米饭，按蒸煮熟重200克计。"),
    ("steamed_pork_bun", "肉包子", 205, [
        ("wheat-flour", 90), ("pork-tenderloin", 60), ("napa-cabbage", 25),
        ("scallion", 8), ("ginger", 4), ("soy-sauce", 8), ("sesame-oil", 5),
        ("sugar", 4), ("salt", 1),
    ], "取猪肉大葱包为代表，两个约205克，发面用糖并入。"),
    ("stir_fried_seasonal_vegetables", "炒时蔬", 200, [
        ("bok-choy", 180), ("garlic", 8), ("soybean-oil", 10), ("salt", 2),
    ], "取蒜蓉炒小白菜为单一代表做法，时令叶菜统一按小白菜计。"),
    ("hot_sour_soup", "酸辣汤", 210, [
        ("tofu-soft", 80), ("egg-raw", 25), ("shiitake", 15),
        ("bamboo-shoots", 20), ("carrot", 15), ("distilled-vinegar", 15),
        ("chili-powder", 3), ("soy-sauce", 10), ("cornstarch", 15),
        ("sesame-oil", 5), ("scallion", 7),
    ], "白胡椒辣味不计，按家常木耳笋丝做法以香菇、竹笋近似。"),
    ("beef_potato_stew", "土豆炖牛肉", 400, [
        ("beef-flank-braised", 120), ("potato", 150), ("carrot", 50),
        ("onion", 40), ("ginger", 5), ("garlic", 5), ("soy-sauce", 15),
        ("sugar", 5), ("peanut-oil", 10),
    ], "家常红烧炖法；牛肉按炖熟重计，土豆、胡萝卜吸汁并入。"),
    ("egg_roll", "蛋卷", 140, [
        ("egg-raw", 120), ("sugar", 10), ("soy-sauce", 5), ("soybean-oil", 5),
    ], "沿用旧模型 egg_roll 口径，按日式厚蛋烧（甜口鸡蛋卷）计。"),
    ("char_siu_rice", "叉烧饭", 355, [
        ("rice", 220), ("pork-shoulder-roasted", 90), ("honey", 10),
        ("hoisin-sauce", 15), ("soy-sauce", 8), ("scallion", 8), ("peanut-oil", 4),
    ], "叉烧以烤猪肩肉近似，叉烧酱以海鲜酱加蜂蜜近似，按一份带饭计。"),

    # 以下 28 道菜验证集 mAP50 低于 0.6，识别置信度较低，配比仍按常见做法整理。
    ("hainanese_chicken_rice", "海南鸡饭", 400, [
        ("rice", 200), ("chicken-thigh-skin-roasted", 150), ("cucumber", 30),
        ("sesame-oil-cooking", 8), ("soy-sauce", 6), ("ginger", 6),
    ], "白切鸡以带皮烤鸡腿近似，鸡饭汤不计；该类识别置信度较低。"),
    ("fried_rice", "炒饭", 320, [
        ("rice", 220), ("egg-raw", 50), ("carrot", 20), ("scallion", 10),
        ("soy-sauce", 8), ("peanut-oil", 12),
    ], "按鸡蛋胡萝卜炒饭计，配料变化大；该类识别置信度较低。"),
    ("fried_noodles", "炒面", 320, [
        ("egg-noodles", 200), ("cabbage", 50), ("carrot", 20), ("onion", 15),
        ("soy-sauce", 12), ("sesame-oil-cooking", 5), ("peanut-oil", 18),
    ], "按素炒面计，荤料另计；该类识别置信度较低。"),
    ("jiaozi", "饺子", 200, [
        ("wheat-flour", 80), ("pork-lean-cooked", 70), ("napa-cabbage", 40),
        ("scallion", 5), ("soy-sauce", 5),
    ], "按猪肉白菜水饺计，约 10 只；该类识别置信度较低。"),
    ("ginger_pork_saute", "姜炒猪肉", 205, [
        ("pork-lean-cooked", 150), ("ginger", 15), ("scallion", 10),
        ("soy-sauce", 12), ("soybean-oil-cooking", 15), ("sugar", 3),
    ], "按姜丝炒瘦肉计；该类识别置信度较低。"),
    ("cabbage_roll", "卷心菜卷", 220, [
        ("cabbage", 80), ("pork-lean-cooked", 90), ("onion", 15), ("egg-raw", 15),
        ("tomato", 15), ("salt", 2),
    ], "按猪肉洋葱白菜卷计；该类识别置信度较低。"),
    ("fried_egg", "煎蛋", 60, [
        ("egg-raw", 55), ("peanut-oil", 5),
    ], "按一只煎蛋计，油量偏少；该类识别置信度较低。"),
    ("pepper_pork_shreds", "青椒肉丝", 220, [
        ("pork-lean-cooked", 120), ("red-bell-pepper", 70), ("garlic", 5),
        ("soy-sauce", 10), ("cornstarch", 5), ("soybean-oil-cooking", 10),
    ], "按青椒炒瘦肉丝计；该类识别置信度较低。"),
    ("braised_pork_belly", "红烧肉", 250, [
        ("pork-belly-raw", 200), ("sugar", 20), ("soy-sauce", 20),
        ("ginger", 5), ("scallion", 5),
    ], "按五花肉红烧计，糖油偏多；该类识别置信度较低。"),
    ("braised_prawns", "油焖大虾", 200, [
        ("shrimp-moist", 170), ("sugar", 10), ("soy-sauce", 8),
        ("ginger", 4), ("scallion", 4), ("peanut-oil", 4),
    ], "按油焖整虾计，虾以水煮虾仁近似；该类识别置信度较低。"),
    ("shumai", "烧卖", 150, [
        ("wheat-flour", 40), ("pork-lean-cooked", 80), ("shrimp-moist", 20),
        ("scallion", 5), ("soy-sauce", 5),
    ], "按猪肉虾仁烧卖计，约 6 只；该类识别置信度较低。"),
    ("chinese_soup", "中式汤", 151, [
        ("napa-cabbage", 60), ("tofu-soft", 50), ("egg-raw", 30),
        ("scallion", 5), ("salt", 3), ("sesame-oil-cooking", 3),
    ], "按白菜豆腐蛋花汤计，汤水不计；该类识别置信度较低。"),
    ("mixed_rice", "什锦饭", 330, [
        ("rice", 200), ("chicken-thigh-roasted", 50), ("carrot", 25),
        ("green-peas", 20), ("corn-kernels", 20), ("soy-sauce", 8), ("peanut-oil", 7),
    ], "按鸡肉什锦炒饭计；该类识别置信度较低。"),
    ("rice_vermicelli", "米粉", 320, [
        ("rice-noodles", 220), ("pork-lean-cooked", 50), ("mung-bean-sprouts", 20),
        ("scallion", 8), ("soy-sauce", 10), ("peanut-oil", 12),
    ], "按瘦肉炒米粉计；该类识别置信度较低。"),
    ("noodle_soup", "汤面", 303, [
        ("egg-noodles", 180), ("napa-cabbage", 50), ("egg-raw", 50),
        ("scallion", 8), ("soy-sauce", 10), ("sesame-oil-cooking", 5),
    ], "按青菜鸡蛋汤面计，汤水不计；该类识别置信度较低。"),
    ("chop_suey", "炒杂烩", 300, [
        ("cabbage", 80), ("carrot", 40), ("red-bell-pepper", 40), ("onion", 30),
        ("chicken-thigh-roasted", 60), ("cornstarch", 8), ("soy-sauce", 10),
        ("soybean-oil-cooking", 15), ("garlic", 5),
    ], "按鸡肉蔬菜杂炒计；该类识别置信度较低。"),
    ("dongpo_pork", "东坡肉", 260, [
        ("pork-belly-raw", 200), ("soy-sauce", 25), ("sugar", 20),
        ("ginger", 8), ("scallion", 7),
    ], "按黄酒炖五花肉计，黄酒未计入；该类识别置信度较低。"),
    ("egg_tart", "蛋挞", 100, [
        ("wheat-flour", 40), ("egg-raw", 30), ("milk", 25), ("sugar", 5),
    ], "按两只葡式蛋挞计，酥皮油量未计；该类识别置信度较低。"),
    ("oyster_sauce_beef", "蚝油牛肉", 250, [
        ("beef-flank-braised", 150), ("red-bell-pepper", 50), ("oyster-sauce", 15),
        ("cornstarch", 8), ("soybean-oil-cooking", 15), ("garlic", 5),
    ], "按青椒蚝油牛肉计；该类识别置信度较低。"),
    ("braised_pork_knuckle", "卤猪脚", 280, [
        ("pork-leg-roasted", 230), ("soy-sauce", 25), ("sugar", 15),
        ("ginger", 5), ("scallion", 5),
    ], "卤水以猪后腿肉近似，卤汁不计；该类识别置信度较低。"),
    ("roast_duck_rice", "烤鸭饭", 380, [
        ("rice", 220), ("duck-roasted", 120), ("scallion", 10),
        ("hoisin-sauce", 15), ("cucumber", 15),
    ], "按一份烤鸭带饭计；该类识别置信度较低。"),
    ("crispy_rice_pork", "锅巴肉", 280, [
        ("rice", 100), ("pork-tenderloin", 100), ("tomato", 30),
        ("sugar", 10), ("soy-sauce", 8), ("cornstarch", 8), ("peanut-oil", 20), ("scallion", 4),
    ], "锅巴以油炸米饭近似，按糖醋肉片盖锅巴计；该类识别置信度较低。"),
    ("wonton_soup", "馄饨汤", 186, [
        ("wonton-wrapper", 60), ("pork-lean-cooked", 80), ("napa-cabbage", 30),
        ("scallion", 6), ("soy-sauce", 6), ("sesame-oil-cooking", 4),
    ], "按猪肉白菜馄饨约 8 只计，汤水不计；该类识别置信度较低。"),
    ("dry_noodles", "干烧面", 320, [
        ("egg-noodles", 220), ("pork-lean-cooked", 50), ("cabbage", 30),
        ("chili-powder", 4), ("soy-sauce", 8), ("peanut-oil", 8),
    ], "按肉末干拌面计；该类识别置信度较低。"),
    ("tangyuan", "汤圆", 150, [
        ("rice-flour-white", 100), ("sugar", 20), ("peanut", 25), ("sesame-seeds-whole", 5),
    ], "按花生汤圆约 8 只计，糯米粉以粘米粉近似，汤水不计；该类识别置信度较低。"),
    ("home_style_tofu", "家常豆腐", 280, [
        ("tofu-firm", 180), ("pork-lean-cooked", 40), ("red-bell-pepper", 25),
        ("soy-sauce", 10), ("soybean-oil-cooking", 15), ("garlic", 5), ("scallion", 5),
    ], "按青椒肉片烧豆腐计；该类识别置信度较低。"),
    ("winter_melon_soup", "冬瓜汤", 251, [
        ("winter-melon", 180), ("pork-lean-cooked", 60), ("scallion", 5),
        ("salt", 3), ("sesame-oil-cooking", 3),
    ], "按冬瓜排骨汤计，汤水不计；该类识别置信度较低。"),
    ("steamed_spare_ribs", "蒸排骨", 220, [
        ("pork-tenderloin", 180), ("black-beans", 10), ("garlic", 8),
        ("soy-sauce", 10), ("cornstarch", 6), ("scallion", 6),
    ], "按豆豉蒸排骨计，排骨以猪里脊近似；该类识别置信度较低。"),
]


def fail(errors: list[str]) -> None:
    """校验失败时逐条打印并退出。"""
    print(f"校验失败，共 {len(errors)} 处：", file=sys.stderr)
    for msg in errors:
        print(f"  - {msg}", file=sys.stderr)
    sys.exit(1)


def main() -> None:
    category: dict[str, str] = json.loads(CATEGORY_FILE.read_text(encoding="utf-8"))
    legacy: dict[str, str] = json.loads(LEGACY_FILE.read_text(encoding="utf-8"))
    ingredient_table: list[dict] = json.loads(INGREDIENT_FILE.read_text(encoding="utf-8"))["ingredients"]

    ingredient_ids = {item["id"] for item in ingredient_table}

    # 类号 -> 中文名 反查表；中文名必须唯一，否则映射不成立
    name_to_class: dict[str, int] = {}
    for class_id, name in category.items():
        if name in name_to_class:
            fail([f"category_zh.json 中文名重复：{name}"])
        name_to_class[name] = int(class_id)

    # 中文名 -> 旧模型 key；仅精确同名才挂接，其余留空
    name_to_legacy = {name: key for key, name in legacy.items()}

    errors: list[str] = []
    seen_dish_ids: set[str] = set()
    seen_names: set[str] = set()
    records: list[dict] = []

    for dish_id, name_zh, serving_g, ingredients, note in RECIPES:
        tag = f"{dish_id}({name_zh})"
        if dish_id in seen_dish_ids:
            errors.append(f"dish_id 重复：{dish_id}")
        seen_dish_ids.add(dish_id)
        if name_zh in seen_names:
            errors.append(f"name_zh 重复：{name_zh}")
        seen_names.add(name_zh)
        if serving_g <= 0:
            errors.append(f"{tag} serving_g 必须为正数")

        used_ids: set[str] = set()
        total = 0
        for ing_id, grams in ingredients:
            if ing_id not in ingredient_ids:
                errors.append(f"{tag} 引用了不存在的食材 id：{ing_id}")
            if ing_id in used_ids:
                errors.append(f"{tag} 食材 id 重复：{ing_id}")
            used_ids.add(ing_id)
            if grams <= 0:
                errors.append(f"{tag} 食材 {ing_id} 克数必须为正数")
            total += grams
        # 油盐调味计入配比，与 serving_g 的偏差不得超过 5%
        if serving_g > 0 and abs(total - serving_g) > serving_g * TOLERANCE:
            errors.append(f"{tag} 克数总和 {total} 与 serving_g {serving_g} 偏差超过 5%")

        if name_zh not in name_to_class:
            errors.append(f"{tag} 在 category_zh.json 中找不到对应类号")
            continue
        records.append({
            "dish_id": dish_id,
            "name_zh": name_zh,
            "model_class_id": name_to_class[name_zh],
            "legacy_label_key": name_to_legacy.get(name_zh),
            "serving_g": serving_g,
            "ingredients": [{"id": ing_id, "grams": grams} for ing_id, grams in ingredients],
            "confidence": "medium",
            "source": SOURCE,
            "note": note,
        })

    # 69 道菜必须覆盖模型的全部类别
    if len(RECIPES) != EXPECTED_DISH_COUNT:
        errors.append(f"配方数量为 {len(RECIPES)}，应为 {EXPECTED_DISH_COUNT}")
    if seen_names != set(category.values()):
        missing = set(category.values()) - seen_names
        extra = seen_names - set(category.values())
        errors.append(f"name_zh 与模型类别不一致；缺失：{sorted(missing)}；多余：{sorted(extra)}")
    if records and len({rec["model_class_id"] for rec in records}) != len(records):
        errors.append("model_class_id 存在重复")

    if errors:
        fail(errors)

    RECIPES_OUT.write_text(
        json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # 键为字符串形式的类号，按类号升序排列便于阅读
    model_map = {str(rec["model_class_id"]): rec["dish_id"]
                 for rec in sorted(records, key=lambda r: r["model_class_id"])}
    MAP_OUT.write_text(
        json.dumps(model_map, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    legacy_count = sum(1 for rec in records if rec["legacy_label_key"])
    print(f"校验通过：{len(records)} 道菜覆盖模型全部类别，"
          f"食材 id 全部存在，克数偏差均在 5% 以内，类号与 category_zh.json 一致。")
    print(f"已生成 {RECIPES_OUT}（挂接旧模型 key {legacy_count} 个）")
    print(f"已生成 {MAP_OUT}")


if __name__ == "__main__":
    main()
