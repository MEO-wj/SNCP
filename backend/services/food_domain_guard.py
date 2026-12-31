"""饮食领域边界：只保留与食谱、食材、营养和餐次相关的词。"""

from __future__ import annotations

import re
from functools import lru_cache

from ai_end.data.food_catalog import FOOD_CATALOG
from ai_end.services.recipe_search import _CATEGORY, _GOALS, normalize_term

# 补充目录和偏好之外的常见饮食通用词，避免只认具体菜名。
_GENERIC_TERMS = (
    "食谱", "菜谱", "配方", "食材", "料理", "美食", "菜肴", "菜品", "饭菜",
    "餐饮", "饮食", "营养", "热量", "卡路里", "蛋白质", "蛋白", "脂肪", "碳水",
    "碳水化合物", "膳食纤维", "纤维", "维生素", "矿物质", "低脂", "低盐", "低糖",
    "低卡", "高蛋白", "减脂", "增肌", "早餐", "午餐", "晚餐", "夜宵", "宵夜",
    "加餐", "正餐", "点心", "小吃", "甜品", "甜点", "零食", "饮料", "饮品", "食物",
    "食品", "主食", "副食", "荤菜", "素菜", "蔬菜", "水果", "肉类", "海鲜", "水产",
    "蛋类", "豆制品", "乳制品", "坚果", "米饭", "饭", "粥", "面", "面条", "面粉",
    "汤", "羹", "菜", "肉", "鱼", "虾", "蟹", "鸡", "鸭", "鹅", "牛", "羊", "猪",
    "蛋", "奶", "豆腐", "豆", "茶", "酒", "咖啡", "果汁", "沙拉",
    "三明治", "汉堡", "披萨", "寿司", "中式", "中餐", "西式", "西餐", "日式", "韩式",
    "粤菜", "川菜", "湘菜", "徽菜", "鲁菜", "苏菜", "浙菜", "闽菜", "家常菜", "快手菜",
    "下饭菜", "凉菜", "热菜", "小炒", "炖菜", "蒸菜", "炒菜", "烤肉", "火锅", "烧烤",
    "烘焙", "清淡", "香辣", "麻辣", "酸甜", "酸辣", "微辣", "重辣", "辛辣", "辣椒",
    "咸鲜", "口味", "烹饪", "下厨", "做饭", "煮", "炒", "蒸", "炸", "烤", "炖", "焖",
    "拌", "腌", "煎", "油", "盐", "糖", "醋", "酱", "葱", "姜", "蒜", "辣",
    "饼", "糕", "想吃", "吃点", "喝点", "饿", "饱", "减肥",
)

# 单字词在常见非饮食复合词中会误判，匹配前先剔除这些片段。
_NON_FOOD_COMPOUNDS = (
    "方面", "里面", "外面", "上面", "下面", "前面", "后面", "见面", "面试", "面子",
    "面临", "表面", "画面", "页面", "全面", "对面", "平面", "侧面", "局面", "体面",
    "层面", "界面", "版面", "面具", "面料", "面容", "面貌", "迎面", "扑面",
    "如果", "效果", "结果", "成果", "后果", "果然", "果断", "因果",
    "加油", "石油", "油画", "油价", "油田", "油轮", "油漆",
    "厘米", "毫米", "千米", "微米", "纳米", "笨蛋", "脸蛋", "捣蛋", "坏蛋",
    "肉麻", "菜鸟", "鸡肋", "吹牛", "牛气", "牛市", "牛皮", "摸鱼", "傻瓜",
    "股票", "股市", "酒店", "饭圈", "香港", "糖尿病", "爆炸", "炸裂", "炒作",
    "炒股", "炒股票", "炒房", "蒸发", "煎熬", "画饼", "饱和",
)

_NON_FOOD_MARKERS = (
    "诗", "天气", "笑话", "电影", "音乐", "新闻", "股票", "代码", "编程", "游戏",
    "旅游", "小说", "作文", "故事", "唱歌", "跳舞",
)
_CJK = re.compile(r"[\u4e00-\u9fff]")
_ASCII_WORD = re.compile(r"[a-z0-9][a-z0-9\- ]*")


def _normalized_terms(values):
    result = set()
    for value in values:
        if isinstance(value, str):
            normalized = normalize_term(value)
            if normalized:
                result.add(normalized)
    return result


def _split_vocab(terms):
    multi, single, ascii_terms = set(), set(), set()
    for term in terms:
        if _CJK.search(term):
            if len(term) == 1:
                single.add(term)
            else:
                multi.add(term)
        elif _ASCII_WORD.fullmatch(term):
            ascii_terms.add(term)
    return frozenset(multi), frozenset(single), tuple(sorted(ascii_terms, key=len, reverse=True))


@lru_cache(maxsize=1)
def _base_vocab():
    # 延迟读取 recipe_intent._PREFERENCES，避免与该模块互相导入。
    from backend.services.recipe_intent import _PREFERENCES

    values = []
    for row in FOOD_CATALOG:
        values.append(row.get("name"))
        values.extend(row.get("aliases") or ())
    for mapping in (_CATEGORY, _GOALS):
        for key, value in mapping.items():
            values.extend((key, value))
    values.extend(_PREFERENCES)
    values.extend(_GENERIC_TERMS)
    return _split_vocab(_normalized_terms(values))


@lru_cache(maxsize=1)
def _non_food_compounds():
    return tuple(sorted(_normalized_terms(_NON_FOOD_COMPOUNDS), key=len, reverse=True))


def _strip_compounds(text):
    for word in _non_food_compounds():
        if word in text:
            text = text.replace(word, " ")
    return text


def _ascii_present(term, text):
    return re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", text) is not None


def _matches(normalized, extra_multi, extra_single, extra_ascii):
    multi, single, ascii_terms = _base_vocab()
    for term in (*extra_multi, *multi):
        if term in normalized:
            return True
    for term in (*extra_ascii, *ascii_terms):
        if _ascii_present(term, normalized):
            return True
    stripped = _strip_compounds(normalized)
    for term in (*extra_single, *single):
        if term in stripped:
            return True
    return False


def _extra_vocab(extra_names):
    return _split_vocab(_normalized_terms(extra_names or ()))


def is_food_text(text, extra_names=()):
    """判断文本是否包含饮食领域信号；混合闲聊只要夹带饮食词也返回真。"""
    if not isinstance(text, str):
        return False
    normalized = normalize_term(text)
    if not normalized:
        return False
    return _matches(normalized, *_extra_vocab(extra_names))


def filter_food_terms(terms, extra_names=()):
    """逐词过滤越域词并归一化，保持输入顺序去重；extra_names 作为可选白名单。"""
    if not isinstance(terms, (list, tuple)):
        return []
    extra = _extra_vocab(extra_names)
    kept = []
    for term in terms:
        if not isinstance(term, str):
            continue
        normalized = normalize_term(term)
        if not normalized:
            continue
        if any(marker in normalized for marker in _NON_FOOD_MARKERS):
            continue
        if _matches(normalized, *extra):
            kept.append(normalized)
    return list(dict.fromkeys(kept))
