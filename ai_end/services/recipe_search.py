"""从公开分类、专题和目录找候选。会员搜索不可用时不提交登录请求。"""

import re
from collections import deque
from itertools import islice

from opencc import OpenCC

from ai_end.services.recipe_crawler_service import SITE

_SIMPLIFIED = OpenCC("hk2s")
_GROUPS = {
    "中式": ("粤菜", "四川菜", "潮州菜", "上海菜", "客家菜"),
    "中式家常菜": ("家常菜",),
}
_GOALS = {
    "高蛋白": "high-protein", "低脂": "low-fat", "低卡": "low-calorie",
    "减脂": "weight-loss", "增肌": "muscle-gain", "快手菜": "quick-meals",
    "健康轻食": "healthy-eating", "便当": "meal-prep", "省钱": "budget-friendly",
}
_CATEGORY = {
    "中餐": "中式", "中国菜": "中式", "川菜": "四川菜", "广东菜": "粤菜", "清淡": "淡",
    "鸡翅": "鸡翼", "鸡腿": "鸡髀", "土豆": "薯仔", "番茄": "蕃茄", "肉": "肉类",
    "西红柿": "蕃茄", "素菜": "素食", "甜点": "甜品", "汤水": "汤", "鸡蛋": "蛋",
    "沙拉": "沙律", "晚饭": "晚餐", "快手": "快手菜", "减肥": "减脂", "低热量": "低卡",
}


def normalize_term(word):
    text = _SIMPLIFIED.convert(word.strip()).casefold()
    for name, alias in (("西红柿", "番茄"), ("蕃茄", "番茄"), ("薯仔", "土豆"),
                        ("鸡翼", "鸡翅"), ("鸡髀", "鸡腿"), ("宫爆", "宫保")):
        text = text.replace(name, alias)
    return text


def _categories(crawler, words, hints):
    names = {}
    for key, name in crawler.categories():
        names.setdefault(normalize_term(name), key)
    selected = []
    for term in words:
        category = _CATEGORY.get(term, term)
        choices = _GROUPS.get(category, (category,))
        selected.extend(names[normalize_term(c)] for c in choices if normalize_term(c) in names)
    if selected:
        return list(dict.fromkeys(selected)), True
    # 具体菜名只能用分类缩小检索范围。即使菜系匹配，仍要核对标题。
    text = " ".join(words)
    choices = list(hints)
    if re.search("宫保|鱼香|麻婆|水煮肉|回锅肉", text):
        choices.append("四川菜")
    choices.extend(sorted((name for name in names if name in text), key=len, reverse=True))
    choices.extend(["家常菜", "主菜"])
    for name in choices:
        key = names.get(normalize_term(_CATEGORY.get(name, name)))
        if key and key not in selected:
            selected.append(key)
    return selected[:4], False


def _pages(crawler, keys, budget):
    # 不同菜系交替取页，避免第一类就占满整个目标。
    queue = deque((key, 1) for key in keys)
    while queue and budget:
        key, page = queue.popleft()
        if crawler.progress:
            crawler.progress("正在联网远程搜索")
        rows, total = crawler.category_page(key, page)
        budget -= 1
        for item in rows:
            if item.get("published", 1) and item.get("status", 1):
                yield str(item.get("id", "")), item.get("title") or ""
        if rows and page * 12 < total:
            queue.append((key, page + 1))


def search_remote(crawler, terms, limit, *, hints=(), exact=False):
    """后台无条件补足库存时才遍历总目录，有具体意图时不混入无关新菜。"""
    if not terms:
        links, errors = crawler.discover()
        if not links and errors:
            raise ValueError("来源目录读取失败")
        for key in islice(sorted(links, key=int, reverse=True), limit):
            yield key, links[key][0], ""
        return
    words = [normalize_term(word) for word in terms]
    seen = set()
    for word in words:
        goal = _GOALS.get(_CATEGORY.get(word, word))
        if goal and not exact:
            for key, title in crawler.goal_recipes(goal):
                if key not in seen:
                    seen.add(key)
                    yield key, f"{SITE}/zh-hk/recipe/{key}", normalize_term(title)
                    if len(seen) >= limit:
                        return
    keys, category_match = _categories(crawler, words, hints)
    # 按菜名检索设独立翻页上限，避免没有结果时持续占用在线队列。
    budget = max(1, (limit + 11) // 12) + len(keys) if category_match else (8 if limit <= 16 else 60)
    for key, title in _pages(crawler, keys, budget):
        if key in seen or not re.fullmatch(r"[0-9]{1,16}", key) or not isinstance(title, str):
            continue
        title = normalize_term(title)
        if (exact or not category_match) and not any(word in title for word in words):
            continue
        seen.add(key)
        yield key, f"{SITE}/zh-hk/recipe/{key}", title
        if len(seen) >= limit:
            return
