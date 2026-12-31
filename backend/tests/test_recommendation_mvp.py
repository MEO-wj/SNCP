"""本地模拟向量号池，所有用例都不连接数据库和真实模型。"""

from random import Random
from statistics import median
from time import perf_counter
from unittest.mock import Mock

import pytest

from ai_end.services.literec_service import RecipeVectorIndex, build_recipe_doc
from backend.services.recommendation_agent import (
    RECOMMEND_BATCHES_PER_RANKING,
    RECOMMEND_BATCH_SIZE,
    RECOMMEND_CLICKS_PER_RANKING,
    RecommendationAgent,
    band_quotas,
    match_bands,
    nutrition_state,
    portion,
    stratified_batches,
)


def recipe(i, name, protein=5, sodium=15, **fields):
    return {
        "id": i, "name": name, "ingredients": [{"name": name}], "allergens_verified": True,
        "nutrition": {"protein": protein, "sodium": sodium}, "nutrition_basis": "per_serving",
        "nutrition_source": "测试配方", **fields,
    }


def meal(name="鸡蛋", days=0, weight=100, **values):
    return {
        "days_ago": days, "note": "备注不可外发",
        "items": [{"food_name": name, "weight_g": weight, "nutrition": values}],
    }


@pytest.fixture
def agent(tmp_path):
    gateway = Mock()
    gateway.pool_enabled.return_value = False
    index = RecipeVectorIndex(tmp_path / "recipes.sqlite")
    yield RecommendationAgent(gateway=gateway, index=index)
    index.close()


@pytest.fixture
def deterministic_sampling(monkeypatch):
    """只验证排序或过滤的用例绕过随机抽样，抽样行为由独立用例覆盖。"""
    monkeypatch.setattr(
        "backend.services.recommendation_agent.stratified_batches",
        lambda ids, **kwargs: list(ids),
    )


def test_recipe_vector_index_search(agent):
    recipes = [
        recipe(1, "清炒西兰花"), recipe(2, "番茄牛腩", ingredients=[{"name": "牛肉"}, {"name": "番茄"}]),
        recipe(3, "香蕉奶昔"),
    ]
    results = agent.index.search("牛肉 番茄", recipes=recipes, limit=3)
    assert results[0]["recipe_id"] == "2"
    assert -1 <= results[0]["score"] <= 1
    assert agent.index.search("牛肉", []) == []


def test_document_only_contains_semantic_fields():
    doc = build_recipe_doc(recipe(
        1, "青菜", aliases=["青江菜"], cuisine="家常", food_category="蔬菜",
        ingredients=[{"name": "青菜", "amount": "123克"}, {"name": "蒜", "role": "other"}],
        flavors=["清淡"], cooking_methods=["清炒"], textures=["爽脆"], meal_types=["晚餐"],
        allergens=["花生"], steps=["不可加入向量"],
    ))
    assert doc == "青菜。又名青江菜。家常。蔬菜。主料为青菜。辅料为蒜。做法为清炒。口味清淡。口感爽脆。适合晚餐。"


def test_profile_reuse_and_model_isolation(agent, deterministic_sampling):
    gw = agent.gateway
    gw.pool_enabled.return_value = True
    deployment = {"id": 3, "upstream_model": "v1"}
    gw.repository.get_candidates.return_value = [deployment]

    def encode(texts, deployment_id):
        assert deployment_id == 3
        assert all(all(secret not in t for secret in ("用户姓名", "糖尿病", "备注不可外发", "花生过敏")) for t in texts)
        return {"model": deployment["upstream_model"], "embeddings": [[3.0, 4.0]] * len(texts)}

    gw.embed_texts.side_effect = encode
    payload = {
        "recipes": [recipe(1, "青菜"), recipe(2, "鸡肉")],
        "profile": {"name": "用户姓名", "chronic_conditions": ["糖尿病"], "allergies": ["花生过敏"]},
        "recent_meals": [meal("肉"), meal("失效记录", days=31)],
        "favorites": [1], "clicks": [2],
    }
    result = agent.recommend(payload)
    assert result["recipe_ids"] == [1, 2]
    assert result["matching"]["vector_mode"] == "embedding"
    assert "失效记录" not in str(gw.embed_texts.call_args)
    payload["recipes"][0]["nutrition"]["protein"] = 20
    agent.recommend(payload)
    assert gw.embed_texts.call_count == 1
    payload["recipes"][0]["flavors"] = ["清淡"]
    agent.recommend(payload)
    assert len(gw.embed_texts.call_args.args[0]) == 1
    deployment["upstream_model"] = "v2"
    agent.recommend(payload)
    assert len(gw.embed_texts.call_args.args[0]) == 3
    assert gw.embed_texts.call_count == 3
    gw.complete_json.assert_not_called()


@pytest.mark.parametrize("vectors", [
    [[1.0], [0, 1]], [[0], [0]], [[float("nan")], [1]], [], None,
])
def test_broken_embedding_does_not_mix_spaces_or_trigger_crawl(agent, vectors):
    gw = agent.gateway
    gw.pool_enabled.return_value = True
    gw.repository.get_candidates.return_value = [{"id": 8, "upstream_model": "broken"}]
    gw.embed_texts.return_value = {"model": "broken", "embeddings": vectors}
    data = {"recipes": [recipe(3, "鲈鱼")], "keyword": "鲈鱼", "profile": {"taste_preferences": ["鱼"]}}
    result = agent.recommend(data)
    assert result["recipe_ids"] == [3]
    assert result["degraded"] and not result["shortage"]
    gw.embed_texts.return_value = {"model": "broken", "embeddings": [[1], [1]]}
    assert not agent.recommend(data)["degraded"]


def test_hard_exclusions_and_page_recheck(agent, deterministic_sampling):
    payload = {
        "profile": {"allergies": ["花生"], "chronic_conditions": ["测试禁忌"], "nutrition_limits": {"sodium": 50}},
        "rules": [{"tag": "测试禁忌", "forbidden_foods": ["牛肉"]}],
        "recent_meals": [meal(sodium=20)],
        "recipes": [
            recipe(1, "花生酱"), recipe(2, "炸牛肉"), recipe(3, "清蒸鱼", sodium=31),
            recipe(4, "菜", allergens_verified=False), recipe(5, "白肉", allergens=["花生"]),
            recipe(6, "豆腐", nutrition_basis="unknown"), recipe(7, "南瓜", sodium=30),
            recipe(8, "红薯", ingredients=[]), recipe(9, "外部食材1"), recipe(10, "海带", sodium=None),
        ],
    }
    assert agent.recommend(payload)["recipe_ids"] == [7]
    assert agent.filter_safe_ids(payload, [7, 2, 999]) == [7]
    payload["profile"]["allergies"].append("南瓜")
    assert agent.filter_safe_ids(payload, [7]) == []
    assert agent.recommend(payload)["recipe_ids"] == []
    agent.gateway.embed_texts.assert_not_called()


def test_portion_and_meal_day_coverage():
    profile = {"nutrition_targets": {"protein": 15, "fat": 20}}
    meals = [meal(days=1, protein=30), meal(weight=50, protein=4), meal(protein=5, fat=10)]
    state = nutrition_state(profile, meals)
    assert state["totals"] == {"protein": 7}
    assert state["remaining"] == {"protein": 8}
    assert "fat" in state["incomplete"]
    assert not nutrition_state(profile, [])["remaining"]
    assert not nutrition_state(profile, [meal(weight=0, protein=30)])["remaining"]
    assert portion(recipe(1, "蛋", 6, nutrition_basis="per_100g", serving_g=150))["protein"] == 9
    assert portion(recipe(1, "蛋", 6, nutrition_basis="per_recipe", servings=2))["protein"] == 3
    assert not portion(recipe(1, "蛋", nutrition_basis="per_recipe", servings=0))
    assert not portion(recipe(1, "蛋", nutrition_source=None))


def test_nutrition_wins_against_favorite_and_no_bonus_above_target(agent, deterministic_sampling):
    recipes = [
        recipe(1, "饭", 3), recipe(2, "豆", 15), recipe(3, "肉", 28),
        recipe(4, "牛奶", 12), recipe(5, "鸡蛋", 8), recipe(6, "虾", 30, nutrition_basis="unknown"),
    ]
    data = {"recipes": recipes, "favorites": [1, 2], "clicks": [6]}
    baseline = agent.recommend(data)
    assert not baseline["nutrition"]["remaining"]
    data.update(profile={"nutrition_targets": {"protein": 20}}, recent_meals=[meal(protein=5)])
    result = agent.recommend(data)
    assert result["recipe_ids"][:2] == [2, 3]
    assert result["recipe_ids"][2:] == [4, 5, 1, 6]
    assert "未核实" in result["reasons"]["6"]
    assert not result["shortage"]


def test_search_negation_and_synonyms(agent):
    payload = {
        "recipes": [
            recipe(1, "西红柿炒蛋", aliases=["番茄炒蛋"]), recipe(2, "番茄牛腩"),
            recipe(3, "番茄拌面", flavors=["辣"]), recipe(4, "清蒸鱼"),
        ],
        "keyword": "番茄，不要辣", "profile": {"taste_preferences": ["辣"]},
    }
    result = agent.recommend(payload)
    assert set(result["recipe_ids"]) == {1, 2}
    assert result["shortage_reason"] == "insufficient_matches"
    assert agent.recommend({**payload, "keyword": "海葡萄"})["recipe_ids"] == []
    assert not agent.recommend({**payload, "profile": {}})["shortage"]
    assert 1 not in agent.recommend({**payload, "keyword": "", "similar_recipe_id": 1})["recipe_ids"]


def test_rank_10k_benchmark(agent, capsys, deterministic_sampling):
    rows = [recipe(i, f"测试菜{i}", i % 30) for i in range(10000)]
    payload = {"recipes": rows, "profile": {"nutrition_targets": {"protein": 80}}, "recent_meals": [meal(protein=10)]}
    times = []
    for _ in range(3):
        start = perf_counter()
        ranked = agent.recommend(payload)
        times.append((perf_counter() - start) * 1000)
        assert len(set(ranked["recipe_ids"])) == len(rows)
    assert ranked["recipe_ids"][0] % 30 == 29
    agent.gateway.embed_texts.assert_not_called()
    with capsys.disabled():
        print(f"10k 本地单进程全量排序 冷启动 {times[0]:.1f}ms，预热后中位数 {median(times[1:]):.1f}ms")


def test_top_four_metrics_on_fixed_examples(agent, capsys, deterministic_sampling):
    # 固定标注集用于回归，不把合成样本上的效果当作真实用户指标。
    rows = [recipe(i, name, value) for i, (name, value) in enumerate([
        ("番茄豆腐", 1), ("番茄鸡蛋", 2), ("番茄牛腩", 3), ("番茄汤", 4),
        ("西红柿炒蛋", 10), ("蒸蛋", 13), ("鸡肉", 15), ("鱼", 18),
    ], 1)]
    rows[0]["flavors"] = ["辣"]
    rows[4]["aliases"] = ["番茄炒蛋"]
    base = dict(recipes=rows, favorites=[1, 2, 3, 4], recent_meals=[meal(protein=5)])
    data = dict(base, profile={"nutrition_targets":{"protein":20}})
    results = [agent.recommend(payload)["recipe_ids"][:4] for payload in (base, data)]
    gains = [sum(min(rows[i-1]["nutrition"]["protein"], 15) / 20 for i in ids) / 4 for ids in results]
    # 鸡肉和鱼都能补满剩余 15 克，二者的先后由兴趣决定。
    assert gains[1] >= gains[0] and set(results[1][:2]) == {7, 8}
    assert results[1][2:] == [6, 5]
    queries = [("番茄", {1,2,3,4,5}), ("番茄，不要辣", {2,3,4,5}), ("海葡萄", set())]
    hits = baseline = empty = 0
    for query, expected in queries:
        ids = agent.recommend(dict(data, keyword=query))["recipe_ids"][:4]
        hits += len(set(ids) & expected)
        empty += int(not ids)
        baseline += len({r["id"] for r in rows if query in r["name"]} & expected)
        assert set(ids) <= expected
    assert hits >= baseline and empty == 1
    with capsys.disabled():
        print(f"合成样本 营养前四均值 {gains[1]:.4f} 兴趣基线 {gains[0]:.4f} "
              f"搜索 {hits}/12 字面基线 {baseline}/12 空结果 {empty}/3")


def test_nine_is_not_a_recommendation_limit(agent):
    rows = [recipe(i, f"豆腐菜{i}", allergens_verified=i < 9) for i in range(15)]
    payload = {"recipes": rows}
    expected_len = RECOMMEND_BATCH_SIZE * RECOMMEND_BATCHES_PER_RANKING
    result = agent.recommend(payload)
    assert len(result["recipe_ids"]) == expected_len
    assert result["matched_total"] == 15
    assert result["matching"]["vector_mode"] == "none"
    result = agent.recommend({**payload, "profile": {"allergies": ["花生"], "taste_preferences": ["豆腐"]}})
    assert len(result["recipe_ids"]) == expected_len
    assert result["matched_total"] == 9
    counts = result["matching"]
    assert counts["library_total"] == counts["vector_total"] == 15
    assert counts["eligible_total"] == 9
    assert counts["exclusions"] == {"allergens_unknown": 6}
    result = agent.recommend({**payload, "profile": {"taste_preferences": ["清淡", "不喜欢豆腐"]}})
    assert result["matching"]["vector_total"] == result["matched_total"] == 15
    assert len(result["recipe_ids"]) == expected_len


def test_behavior_centroid_reuses_vectors_and_ranks_related_dishes(agent, deterministic_sampling):
    gw = agent.gateway
    gw.pool_enabled.return_value = True
    gw.repository.get_candidates.return_value = [{"id": 1, "upstream_model": "demo"}]
    gw.embed_texts.side_effect = lambda texts, **kw: {
        "model": "demo", "embeddings": [[1, 0] if "鱼" in t else [0, 1] for t in texts],
    }
    rows = [recipe(1, "烤肉"), recipe(2, "蒸鱼"), recipe(3, "烤鸡"), recipe(4, "鲈鱼")]
    assert agent.reindex(rows) == 4
    gw.embed_texts.reset_mock()
    data = dict(recipes=rows, clicks=[1, 2], click_counts={2: 4}, as_of=28 * 86400)
    assert agent.recommend(data)["recipe_ids"] == [2, 4, 1, 3]
    # 21 天前的四次点击经过衰减后，弱于最近的一次。
    data["click_times"] = {2: 7 * 86400}
    assert agent.recommend(data)["recipe_ids"] == [1, 3, 2, 4]
    data["favorites"] = [4]
    assert agent.recommend(data)["recipe_ids"] == [4, 2, 1, 3]
    gw.embed_texts.assert_not_called()
    gw.complete_json.assert_not_called()


def test_interest_can_bridge_small_nutrition_gap_but_not_large_one(agent, deterministic_sampling):
    gw = agent.gateway
    gw.pool_enabled.return_value = True
    gw.repository.get_candidates.return_value = [{"id": 1, "upstream_model": "demo"}]
    gw.embed_texts.side_effect = lambda texts, **kw: {
        "model": "demo", "embeddings": [[1, 0] if "鱼" in t else [0, 1] for t in texts],
    }
    payload = dict(recipes=[recipe(1, "鸡肉", 15), recipe(2, "蒸鱼", 14), recipe(3, "鱼汤", 2)],
                   profile={"nutrition_targets": {"protein": 20}}, recent_meals=[meal("鱼", protein=5)])
    assert agent.recommend(payload)["recipe_ids"] == [2, 1, 3]
    payload["profile"]["blocked_foods"] = ["鱼"]
    assert agent.recommend(payload)["recipe_ids"] == [1]


def test_match_bands_and_quotas():
    assert (RECOMMEND_BATCH_SIZE, RECOMMEND_BATCHES_PER_RANKING, RECOMMEND_CLICKS_PER_RANKING) == (6, 3, 3)
    high, mid, low = match_bands(range(1, 9))
    assert (high, mid, low) == ([1, 2], [3, 4, 5, 6], [7, 8])
    for size in range(10):
        high, mid, low = match_bands(range(size))
        assert len(high) + len(mid) + len(low) == size
        assert list(high + mid + low) == list(range(size))
    assert match_bands([1]) == ([1], [], [])
    assert match_bands([]) == ([], [], [])
    assert band_quotas(6) == (2, 3, 1)
    assert band_quotas(4) == (1, 2, 1)
    assert band_quotas(5) == (2, 2, 1)
    assert band_quotas(16) == (5, 8, 3)
    assert band_quotas(2) == (1, 1, 0)
    assert band_quotas(1) == (1, 0, 0)
    assert band_quotas(0) == (0, 0, 0)
    for limit in range(3, 33):
        quotas = band_quotas(limit)
        assert sum(quotas) == limit and min(quotas) >= 1


def test_stratified_batches_keeps_bands_and_uniqueness():
    ids = list(range(1, 37))
    result = stratified_batches(ids, rng=Random(7))
    assert len(result) == RECOMMEND_BATCH_SIZE * RECOMMEND_BATCHES_PER_RANKING
    assert len(set(result)) == len(result)
    high, mid, low = map(set, match_bands(ids))
    for start in range(0, len(result), RECOMMEND_BATCH_SIZE):
        batch = result[start:start + RECOMMEND_BATCH_SIZE]
        assert len(set(batch)) == RECOMMEND_BATCH_SIZE
        assert sum(rid in high for rid in batch) == 2
        assert sum(rid in mid for rid in batch) == 3
        assert sum(rid in low for rid in batch) == 1


def test_stratified_batches_small_and_exhausted_pools():
    small = [1, 2, 3]
    result = stratified_batches(small, rng=Random(1))
    assert len(result) == len(small) and sorted(result) == small
    exhausted = stratified_batches(list(range(1, 10)), rng=Random(2))
    assert len(exhausted) == RECOMMEND_BATCH_SIZE * RECOMMEND_BATCHES_PER_RANKING
    for start in range(0, len(exhausted), RECOMMEND_BATCH_SIZE):
        batch = exhausted[start:start + RECOMMEND_BATCH_SIZE]
        assert len(set(batch)) == RECOMMEND_BATCH_SIZE
        assert set(batch) <= set(range(1, 10))


def test_recommend_default_sampling_and_search_order(agent):
    rows = [recipe(i, f"豆腐菜{i}") for i in range(12)]
    payload = {"recipes": rows, "recommendation_limit": 6}
    result = agent.recommend(payload)
    assert result["matched_total"] == 12
    assert len(result["recipe_ids"]) == RECOMMEND_BATCH_SIZE * RECOMMEND_BATCHES_PER_RANKING
    sampling = result["matching"]["sampling"]
    assert sampling["bands"] == {"high": 3, "mid": 6, "low": 3}
    assert sampling["quotas"] == {"high": 2, "mid": 3, "low": 1}
    assert sampling["batches"] == RECOMMEND_BATCHES_PER_RANKING
    assert sampling["batch_size"] == RECOMMEND_BATCH_SIZE
    search_payload = {"recipes": rows, "keyword": "豆腐"}
    first = agent.recommend(search_payload)
    second = agent.recommend(search_payload)
    assert first["recipe_ids"] == second["recipe_ids"] == [row["id"] for row in rows]
    assert first["matched_total"] == 12
    assert first["matching"]["sampling"]["batch_size"] == RECOMMEND_BATCH_SIZE
