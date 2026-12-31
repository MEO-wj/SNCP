"""统一的 LiteRec 推荐入口。只返回已通过约束的库内 ID，补库由上游按原因调度。"""

from __future__ import annotations

import logging
import math
import random
import re
from collections import Counter
from typing import Any

from ai_end.data.food_catalog import FOOD_CATALOG
from ai_end.services.food_catalog_service import exact_food_id
from ai_end.services.literec_service import RecipeVectorIndex, build_recipe_doc, terms
from ai_end.services.recipe_search import normalize_term
from backend.repository.recipe_repository import RecipeRepository
from backend.services.food_domain_guard import is_food_text
from backend.services.recipe_intent import is_off_topic, plan_search
from backend.services.ai_gateway_service import AiGatewayService

logger = logging.getLogger(__name__)

NUTRIENTS = {
    "calories": "能量", "protein": "蛋白质", "fat": "脂肪", "carbs": "碳水化合物",
    "fiber": "膳食纤维", "sodium": "钠", "sugar": "糖",
}
_FOOD_NAMES = {row["id"]: row["name"] for row in FOOD_CATALOG}
_NEGATIVE = re.compile(r"(?:不要|不吃|不喜欢|不放|别放|不含|去掉|不加|忌|不(?=辣))([^，、,。;；\s]+)")
_PLACEHOLDER = re.compile(r"未命名食谱|食材\s*\d+|外部食材|其他食材|外部食谱|按常规步骤烹饪|待核实")
# 离线字符重叠和在线语义相似度的分布不同。无关候选不靠排序名次补足。
_LOCAL_CUTOFF = 0.25
_REMOTE_CUTOFF = 0.55
RECOMMEND_BATCH_SIZE = 6
RECOMMEND_BATCHES_PER_RANKING = 3
RECOMMEND_CLICKS_PER_RANKING = 3


def match_bands(ids):
    """按有序候选切分为高、中、低匹配三区间，所有候选不重不漏。"""
    ordered = list(ids)
    n = len(ordered)
    n_high = math.ceil(n * 0.25)
    n_mid_end = math.ceil(n * 0.75)
    return ordered[:n_high], ordered[n_high:n_mid_end], ordered[n_mid_end:]


def band_quotas(limit):
    """按批次大小分配三区间配额，优先保证中段并让小样本仍覆盖高匹配。"""
    if limit <= 0:
        return (0, 0, 0)
    if limit == 1:
        return (1, 0, 0)
    if limit == 2:
        return (1, 1, 0)
    mid = limit // 2
    low = max(1, limit // 5)
    high = limit - mid - low
    return (high, mid, low)


class _BandPool:
    """单区间抽样池：一轮内不放回，耗尽后重排并将上一批已用项后置。"""

    def __init__(self, ids, rng):
        self.ids = list(ids)
        self.rng = rng
        self.pool = []

    def refill(self, blocked):
        items = list(self.ids)
        self.rng.shuffle(items)
        if blocked:
            front = [rid for rid in items if rid not in blocked]
            back = [rid for rid in items if rid in blocked]
            items = front + back
        # 反转后从尾部弹出，优先取未出现在上一批或当前批的候选。
        self.pool = items[::-1]

    def draw(self, count, used, blocked):
        taken = []
        taken_set = set()
        while len(taken) < count:
            current = used | taken_set
            if not self.pool:
                if not self.ids or all(rid in current for rid in self.ids):
                    break
                self.refill(blocked | current)
            if not self.pool:
                break
            rid = self.pool.pop()
            if rid in current:
                continue
            taken.append(rid)
            taken_set.add(rid)
        return taken


def _fill_batch(all_ids, rng, count, used, avoid):
    candidates = [rid for rid in all_ids if rid not in used]
    rng.shuffle(candidates)
    if avoid:
        front = [rid for rid in candidates if rid not in avoid]
        back = [rid for rid in candidates if rid in avoid]
        candidates = front + back
    return candidates[:count]


def stratified_batches(
    ids,
    *,
    batch_size=RECOMMEND_BATCH_SIZE,
    batches=RECOMMEND_BATCHES_PER_RANKING,
    rng=None,
):
    """按匹配区间分层随机不放回抽样，输出展平序列。"""
    ordered = list(ids)
    if not ordered or batch_size <= 0 or batches <= 0:
        return []
    generator = rng or random.Random()
    if len(ordered) < batch_size:
        # 小库不足一批时只返回一个完整随机排列，避免同一批出现重复卡片。
        batch = list(ordered)
        generator.shuffle(batch)
        return batch

    high, mid, low = match_bands(ordered)
    pools = [_BandPool(band, generator) for band in (high, mid, low)]
    quotas = band_quotas(batch_size)
    sampled = []
    previous = set()
    for _ in range(batches):
        selected = []
        used = set()
        for pool, quota in zip(pools, quotas):
            if quota <= 0:
                continue
            picks = pool.draw(quota, used, previous)
            selected.extend(picks)
            used.update(picks)
        if len(selected) < batch_size:
            picks = _fill_batch(ordered, generator, batch_size - len(selected), used, previous)
            selected.extend(picks)
            used.update(picks)
            for pool in pools:
                if pool.pool:
                    pool.pool = [rid for rid in pool.pool if rid not in used]
        generator.shuffle(selected)
        sampled.extend(selected)
        previous = used
    return sampled


def _sampling_meta(ids, limit):
    high, mid, low = match_bands(ids)
    quotas = band_quotas(limit)
    return {
        "bands": {"high": len(high), "mid": len(mid), "low": len(low)},
        "quotas": {"high": quotas[0], "mid": quotas[1], "low": quotas[2]},
        "batches": RECOMMEND_BATCHES_PER_RANKING,
        "batch_size": limit,
    }


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
        return result if math.isfinite(result) and result >= 0 else None
    except (TypeError, ValueError, OverflowError):
        return None


def _nutrients(record: dict) -> dict[str, float]:
    if not isinstance(record, dict):
        return {}
    return {key: v for key in NUTRIENTS if (v := _number(record.get(key))) is not None}


def portion(recipe: dict) -> dict[str, float]:
    """基准和来源均须明确；抓取时出现几人份不能代表数值的计量口径。"""
    if not str(recipe.get("nutrition_source") or "").strip():
        return {}
    basis = recipe.get("nutrition_basis")
    if basis == "per_serving":
        factor = 1
    elif basis == "per_100g" and (grams := _number(recipe.get("serving_g"))):
        factor = grams / 100
    elif basis == "per_recipe" and (count := _number(recipe.get("servings"))):
        factor = 1 / count
    else:
        return {}
    return {k: value * factor for k, value in _nutrients(recipe.get("nutrition")).items()}


def nutrition_state(profile: dict, meals: list[dict]) -> dict:
    """同日已确认记录逐项校验。任意一项缺失时，该营养素的合计不可作为完整数据。"""
    targets = _nutrients(profile.get("nutrition_targets"))
    limits = _nutrients(profile.get("nutrition_limits"))
    today = [item for meal in meals if meal.get("days_ago") == 0 for item in meal.get("items") or []]
    totals = {key: 0.0 for key in NUTRIENTS}
    for item in today:
        grams = _number(item.get("weight_g"))
        values = _nutrients(item.get("nutrition"))
        for key in list(totals):
            if not grams or key not in values:
                del totals[key]
            else:
                totals[key] += values[key] * grams / 100

    remaining = {
        key: max(goal - totals[key], 0.0)
        for key, goal in targets.items()
        if today and goal > 0 and key in totals
    }
    return {
        "totals": totals if today else {},
        "incomplete": sorted(NUTRIENTS.keys() - totals.keys()) if today else sorted(NUTRIENTS),
        "remaining": remaining, "targets": targets, "limits": limits,
        "has_records": bool(today),
    }


def _clean(value: str) -> str:
    return "".join(value.casefold().split())


def _ingredient_names(recipe: dict) -> list[str]:
    return [
        str(item.get("name") or "").strip() if isinstance(item, dict) else str(item or "").strip()
        for item in recipe.get("ingredients") or []
    ]


def _indexable(recipe: dict) -> bool:
    if not recipe.get("name") or recipe.get("enabled") is False or recipe.get("source") == "external":
        return False
    fields = [recipe["name"], *_ingredient_names(recipe), *terms(recipe.get("steps"))]
    return not _PLACEHOLDER.search(" ".join(fields))


def excluded_phrases(keyword):
    return "，".join(match[0] for match in _NEGATIVE.finditer(keyword))


def _exclusions(payload: dict, profile: dict) -> set[str]:
    conditions = set(terms(profile.get("chronic_conditions")))
    excluded = [food.removesuffix("过敏") for food in terms(profile.get("allergies"))]
    excluded.extend(terms(profile.get("blocked_foods")))
    for rule in payload.get("rules") or []:
        if rule.get("tag") in conditions:
            excluded.extend(terms(rule.get("forbidden_foods")))
    excluded.extend(_NEGATIVE.findall(str(payload.get("keyword") or "")))
    for text in terms(profile.get("taste_preferences")):
        excluded.extend(m[1] for m in _NEGATIVE.finditer(text) if not m[0].startswith("不喜欢"))
    return {term for word in excluded if (term := _clean(word))}


def _eligible(payload: dict, recipes: dict[int, dict], state: dict, exclusions: Counter | None = None) -> dict[int, dict]:
    """排序和分页复核共享硬过滤，不依赖向量、模型或搜索结果分值。"""
    profile = payload.get("profile") or {}
    blocked = _exclusions(payload, profile)
    blocked_ids = {fid for name in blocked if (fid := exact_food_id(name))}
    allergies = terms(profile.get("allergies"))
    tag = str(payload.get("tag") or "").strip()
    candidates = {}
    if exclusions is None:
        exclusions = Counter()
    for rid, recipe in recipes.items():
        if not recipe.get("name") or recipe.get("enabled") is False or recipe.get("source") == "external":
            exclusions["unavailable"] += 1
            continue
        if tag and tag not in terms(recipe.get("tags")) + terms(recipe.get("suitable_for")):
            exclusions["tag"] += 1
            continue
        names = _ingredient_names(recipe)
        if blocked and (not names or not all(names)):
            exclusions["ingredients_unknown"] += 1
            continue
        if allergies and recipe.get("allergens_verified") is not True:
            exclusions["allergens_unknown"] += 1
            continue
        fields = [recipe["name"], *names, *terms(recipe.get("steps"))]
        if _PLACEHOLDER.search(" ".join(fields)):
            exclusions["placeholder"] += 1
            continue
        if blocked:
            if blocked_ids and any(
                isinstance(item, dict) and (item.get("food_id") in blocked_ids or
                    exact_food_id(str(item.get("name") or "")) in blocked_ids)
                for item in recipe.get("ingredients") or []
            ):
                exclusions["blocked"] += 1
                continue
            for key in ("aliases", "allergens", "tags", "flavors", "food_category", "cooking_methods"):
                fields.extend(terms(recipe.get(key)))
            text = _clean("|".join(fields))
            if any(term in text for term in blocked):
                exclusions["blocked"] += 1
                continue
        values = portion(recipe)
        if any(
            key not in values or (state["has_records"] and key not in state["totals"])
            or values[key] + state["totals"].get(key, 0.0) > limit + 1e-9
            for key, limit in state["limits"].items()
        ):
            exclusions["nutrition_limit"] += 1
            continue
        candidates[rid] = values
    return candidates


def _behavior_weights(payload: dict, recipes: dict[int, dict]) -> dict[int, float]:
    """点击按最近一次访问时间衰减，累计次数封顶。收藏持续有效。"""
    weights = Counter()
    counts = payload.get("click_counts") or {}
    times = payload.get("click_times") or {}
    now = payload.get("as_of", 0)
    for rid in payload.get("clicks") or []:
        if rid in recipes:
            age = max(0, now - times.get(rid, now)) / 86400
            frequency = 1 + math.log2(min(4, max(1, counts.get(rid, 1))))
            weights[rid] = frequency * 2 ** (-age / 7)
    for rid in payload.get("favorites") or []:
        if rid in recipes:
            weights[rid] += 4
    return dict(weights)


def _interest(payload: dict, recipes: dict[int, dict], meals: list[dict]) -> tuple[str, Counter]:
    """单餐同一特征只统计一次。只取食物与偏好字段，不使用备注、慢病或身份。"""
    profile = payload.get("profile") or {}
    prefs = [v for v in terms(profile.get("taste_preferences")) if not _NEGATIVE.search(v)]
    prefs.extend(terms(payload.get("search_preferences")))
    frequencies: Counter = Counter()
    ingredients: Counter = Counter()
    categories: Counter = Counter()
    methods: Counter = Counter()
    repeats: Counter = Counter()
    by_name = {r.get("name"): r for r in recipes.values()} if meals else {}
    for meal in meals:
        days = meal.get("days_ago")
        if days is None or not 0 <= days < 30:
            continue
        items = meal.get("items") or []
        names = {_FOOD_NAMES.get(item.get("food_id"), item["food_name"]) for item in items if item.get("food_name")}
        categories.update(sorted({item["food_category"] for item in items if item.get("food_category")}))
        frequencies.update(sorted(names))
        dishes = [by_name[n] for n in names if n in by_name]
        methods.update(sorted({m for dish in dishes for m in terms(dish.get("cooking_methods"))}))
        ingredients.update(sorted({food for dish in dishes for food in _ingredient_names(dish) if food}))
        if days < 7:
            repeats.update(names)

    fields = [
        ("偏好", prefs), ("常吃", [n for n, _ in frequencies.most_common(8)]),
        ("常见食材", [n for n, _ in ingredients.most_common(6)]),
        ("常见类别", [n for n, _ in categories.most_common(4)]),
        ("做法为", [m for m, _ in methods.most_common(4)]),
    ]
    text = "".join(label + "、".join(values) + "。" for label, values in fields if values)
    return text, repeats


def _nutrition_rank(state: dict, values: dict) -> tuple[float, str]:
    gains = {
        key: min(values[key], remaining) / state["targets"][key]
        for key, remaining in state["remaining"].items() if remaining and key in values and values[key] > 0
    }
    missing = [NUTRIENTS[k] for k, v in state["remaining"].items() if v > 0 and k not in values]
    reason = "可补充" + "、".join(NUTRIENTS[k] for k in gains) if gains else ""
    if missing:
        reason += ("；" if reason else "") + "、".join(missing) + "含量未核实"
    return round(sum(gains.values()), 10), reason


class RecommendationAgent:
    def __init__(
        self,
        *,
        recipe_repo: RecipeRepository | None = None,
        gateway: AiGatewayService | None = None,
        index: RecipeVectorIndex | None = None,
    ) -> None:
        self.recipe_repo = recipe_repo or RecipeRepository()
        self.gateway = gateway or AiGatewayService()
        self.index = index or RecipeVectorIndex()

    def _encoder(self):
        # 固定同一部署，避免号池加权随机挑选不同模型导致同维异义。
        if not self.gateway.pool_enabled():
            return None, ""
        candidates = self.gateway.repository.get_candidates("embedding")
        if not candidates:
            return None, ""
        deployment = candidates[0]
        model = str(deployment["upstream_model"])
        deployment_id = int(deployment["id"])

        def embed(texts: list[str]) -> list[list[float]]:
            result = self.gateway.embed_texts(texts, deployment_id=deployment_id)
            if result.get("model") != model:
                raise ValueError("向量服务返回的模型与配置不一致")
            return result["embeddings"]

        return embed, f"{deployment_id}/{deployment.get('base_url', '')}/{model}"

    def reindex(self, recipes: list[dict]) -> int:
        embed, model = self._encoder()
        valid = [row for row in recipes if _indexable(row)]
        return self.index.sync(valid, embed, model=model)

    @staticmethod
    def filter_safe_ids(payload: dict, recipe_ids: list[int]) -> list[int]:
        state = nutrition_state(payload.get("profile") or {}, payload.get("recent_meals") or [])
        live = {r["id"]: r for r in payload.get("recipes") or []}
        safe = _eligible(payload, live, state)
        return [rid for rid in recipe_ids if rid in safe]

    def search_plan(self, keyword, recipes):
        positive = _NEGATIVE.sub(" ", keyword).strip(" ，,。；;")
        return plan_search(positive, recipes, self.gateway) if positive else {}

    def recommend(self, payload: dict[str, Any]) -> dict[str, Any]:
        raw_limit = payload.get("recommendation_limit", RECOMMEND_BATCH_SIZE)
        try:
            limit = int(raw_limit)
        except (TypeError, ValueError):
            limit = RECOMMEND_BATCH_SIZE
        if limit < 1:
            limit = RECOMMEND_BATCH_SIZE
        rows = payload.get("recipes")
        if rows is None:
            rows = self.recipe_repo.list_recipes(scope="server")
        recipes = {r["id"]: r for r in rows if r.get("id") is not None and r.get("name")}
        profile = payload.get("profile") or {}
        meals = payload.get("recent_meals") or []
        state = nutrition_state(profile, meals)

        raw = str(payload.get("keyword") or "").strip()
        keyword = _NEGATIVE.sub(" ", raw).strip(" ，,。；;")
        plan = payload.get("search_plan") or {}
        if is_off_topic(plan) or (raw and not plan and not is_food_text(raw)):
            return {
                "recipe_ids": [], "reasons": {}, "nutrition": state, "matched_total": 0,
                "matching": {"tool": "off_topic", "cold_start": False, "library_total": len(recipes),
                             "eligible_total": 0, "exclusions": {}, "vector_mode": "none",
                             "vector_total": 0, "sampling": _sampling_meta([], limit)},
                "shortage": False, "degraded": False, "shortage_reason": "",
            }
        exclusions = Counter()
        interest, repeats = _interest(payload, recipes, meals)
        exact = plan.get("tool") == "exact"
        if plan.get("terms"):
            keyword = " ".join(plan["terms"])
        similar_id = payload.get("similar_recipe_id")
        reference = build_recipe_doc(recipes[similar_id]) if similar_id in recipes else ""
        query = keyword or reference or interest
        search = bool(raw or payload.get("tag") or similar_id is not None)
        weights = {} if search else _behavior_weights(payload, recipes)
        docs = {rid: build_recipe_doc(row) for rid, row in recipes.items()
                if _indexable(row)} if not exact and (query or weights) else {}
        scores, degraded, cutoff = {}, False, _LOCAL_CUTOFF
        vector_mode = "none"
        if docs:
            try:
                embed, model = self._encoder()
                cutoff = _REMOTE_CUTOFF if embed else _LOCAL_CUTOFF
                scores = self.index.similarities(query, docs, embed, model=model, weights=weights)
                vector_mode = "embedding" if embed else "local"
            except Exception:
                # 故障时仍执行词面匹配、营养排序和硬过滤，不以故障为由启动采集。
                degraded = True
                vector_mode = "failed"
                logger.warning("向量检索不可用，保留本地规则与关键词匹配")

        # 默认推荐不设相似度门槛。全库打分后单独检查用户的硬性限制。
        eligible = _eligible(payload, recipes, state, exclusions)
        if similar_id is not None:
            eligible.pop(similar_id, None)
            if similar_id not in recipes:
                eligible.clear()
        dislikes = [_clean(m[1]) for text in terms(profile.get("taste_preferences"))
                    for m in _NEGATIVE.finditer(text) if m[0].startswith("不喜欢")]
        ranked = []
        reasons = {}
        keywords = [_clean(t) for t in re.split(r"[，、,。;；\s]+", keyword) if t]
        cold_start = not (search or meals or interest or dislikes or weights)
        gains = {rid: _nutrition_rank(state, values) for rid, values in eligible.items()} if not cold_start else {}
        best_gain = max((gain for gain, _ in gains.values()), default=0)
        for rid in eligible:
            if cold_start:
                reasons[str(rid)] = "默认推荐"
                continue
            recipe = recipes[rid]
            similarity = scores.get(rid, 0.0)
            if exact:
                names = [recipe["name"], *terms(recipe.get("aliases"))]
                titles = [normalize_term(name) for name in names]
                ingredients = [normalize_term(name) for name in _ingredient_names(recipe)]
                if any(word in titles for word in keywords):
                    similarity = 3
                elif any(word in name for name in titles for word in keywords):
                    similarity = 2
                elif any(word in item for item in ingredients for word in keywords):
                    similarity = 1
                else:
                    continue
            elif keyword:
                searchable = _clean(docs[rid] + "、".join(terms(recipe.get("tags"))))
                literal = all(token in searchable for token in keywords)
                if plan and keywords:
                    matches = sum(word in searchable for word in keywords)
                    similarity += matches / len(keywords)
                if not literal and (similarity < cutoff or (cutoff == _LOCAL_CUTOFF and len(keyword) < 2)):
                    continue
                if literal:
                    similarity += 1
            elif reference and similarity < cutoff:
                continue
            elif not search:
                # 余弦相似度映射到 [0,1]，少量直接行为分保留同一道菜的偏好。
                similarity = (1 + similarity) / 2
                if weights:
                    similarity = 0.9 * similarity + 0.1 * min(1, weights.get(rid, 0) / 4)
                if dislikes:
                    description = _clean(docs.get(rid) or build_recipe_doc(recipe))
                    if any(word and word in description for word in dislikes):
                        similarity = 0
            nutrition, reason = gains[rid]
            reasons[str(rid)] = reason or (
                "符合本次检索" if search else "参考饮食偏好" if scores or rid in weights else "食谱库候选"
            )
            # 搜索保留独立意图。缺少可靠营养分时仅按兴趣排序。
            score = similarity if plan or not search else nutrition
            if not search and best_gain:
                score = 0.7 * nutrition / best_gain + 0.3 * similarity
            ranked.append((-score, -nutrition, -similarity, repeats[recipe["name"]], rid))

        # 仓库已按内置食谱配置顺序和数据库更新时间合并，冷启动保留该顺序。
        ordered = list(eligible) if cold_start else [row[-1] for row in sorted(ranked)]
        matched_total = len(ordered)
        sampling = _sampling_meta(ordered, limit)
        if search:
            # 搜索保持完整确定性排序，分页和补库依赖稳定顺序。
            ids = ordered
        else:
            ids = stratified_batches(
                ordered, batch_size=limit, batches=RECOMMEND_BATCHES_PER_RANKING,
            )
        shortage = bool(profile) and not degraded and matched_total < 4 and (similar_id is None or bool(reference))
        if plan.get("terms"):
            shortage = not degraded and matched_total < 4
        return {
            "recipe_ids": ids, "reasons": reasons, "nutrition": state, "matched_total": matched_total,
            "matching": {"tool": plan.get("tool"), "cold_start": cold_start, "library_total": len(recipes), "eligible_total": len(eligible),
                         "exclusions": dict(exclusions), "vector_mode": vector_mode,
                         "vector_total": len(scores), "sampling": sampling},
            "shortage": shortage, "degraded": degraded,
            "shortage_reason": ("insufficient_matches" if ids else "no_match") if shortage else "",
        }
