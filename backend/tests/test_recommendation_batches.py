"""无数据库验证推荐工作流的分批抽样、换轮与重排时机契约。"""

from __future__ import annotations

import copy
from datetime import date
from unittest.mock import Mock

from flask import Flask
import pytest

from backend.services import recommendation_workflow as workflow


class MemoryOrders:
    """内存版 recipe_orders，模拟 cache_service 的快照读写与分页语义。"""

    def __init__(self):
        self.versions = {"version": 1, "recommendation_version": 0, "models": []}
        # 主键 (user_id, search)：每条业务类型只保留最新快照。
        self.rows = {}
        self.read_versions = Mock(side_effect=self._read_versions)
        self.read_order = Mock(side_effect=self._read_order)
        self.save_order = Mock(side_effect=self._save_order)
        self.viewed_prefix = Mock(side_effect=self._viewed_prefix)

    def _read_versions(self, user_id):
        return dict(self.versions)

    def _save_order(self, user_id, version, ids, details, search):
        metadata = copy.deepcopy(details)
        reasons = metadata.pop("reasons", {}) or {}
        self.rows[(user_id, bool(search))] = {
            "version": version,
            "ids": list(ids),
            "details": metadata,
            "reasons": {str(key): value for key, value in reasons.items()},
            "search": bool(search),
        }

    def _read_order(self, user_id, version, offset, limit, client_version):
        row = None
        for (row_user, _), candidate in self.rows.items():
            if row_user == user_id and candidate["version"] == version:
                row = candidate
                break
        if row is None:
            return None
        ids = row["ids"]
        total = len(ids)
        same_order = row["details"].get("order_version") == client_version
        pos = offset % max(total, 1) if same_order else 0
        size = min(total, limit)
        page_ids = ids[pos:pos + size] + ids[:max(0, pos + size - total)]
        details = copy.deepcopy(row["details"])
        # SQL 仅返回当前页对应的原因映射，避免暴露整轮说明。
        details["reasons"] = {str(rid): row["reasons"].get(str(rid), "") for rid in page_ids}
        return {
            "pos": pos,
            "total": total,
            "details": details,
            "ids": page_ids,
            "reasons": [row["reasons"].get(str(rid), "") for rid in page_ids],
        }

    def _viewed_prefix(self, user_id, version, order_version, offset):
        row = self.rows.get((user_id, False))
        if not row or row["version"] != version:
            return None
        if row["details"].get("order_version") != order_version:
            return None
        return list(row["ids"][:offset])


class BehaviorState:
    """内存版用户交互，按食谱聚合成单行，模拟 recipe_interactions。"""

    def __init__(self):
        self.clock = 1_000_000.0
        self.interactions = {}

    def _row(self, recipe_id):
        return self.interactions.setdefault(
            recipe_id, {"favorited_at": None, "last_clicked_at": None, "click_count": 0},
        )

    def click(self, recipe_id):
        self.clock += 1
        row = self._row(recipe_id)
        row["click_count"] += 1
        row["last_clicked_at"] = self.clock

    def favorite(self, recipe_id, active=True):
        self.clock += 1
        row = self._row(recipe_id)
        row["favorited_at"] = self.clock if active else None

    def _ordered_rows(self):
        def key(item):
            recipe_id, row = item
            favorited = row["favorited_at"]
            return (favorited is None, -(favorited or 0), recipe_id)

        return sorted(self.interactions.items(), key=key)

    def recent_changes(self, user_id, since):
        clicked = sum(
            1 for row in self.interactions.values()
            if row["last_clicked_at"] is not None and row["last_clicked_at"] > since
        )
        favorites = [
            recipe_id for recipe_id, row in self._ordered_rows()
            if row["favorited_at"] is not None
        ]
        return clicked, favorites

    def interests(self, user_id):
        rows = self._ordered_rows()
        clicks = [
            recipe_id for recipe_id, row in rows
            if row["last_clicked_at"] is not None
            and self.clock - row["last_clicked_at"] < 30 * 86400
        ]
        return {
            "as_of": self.clock,
            "search_preferences": [],
            "favorites": [
                recipe_id for recipe_id, row in rows if row["favorited_at"] is not None
            ],
            "clicks": clicks,
            "click_counts": {
                recipe_id: self.interactions[recipe_id]["click_count"] for recipe_id in clicks
            },
            "click_times": {
                recipe_id: self.interactions[recipe_id]["last_clicked_at"] for recipe_id in clicks
            },
        }


class FakeRecipeRepo:
    def __init__(self, recipes):
        self.recipes = recipes

    def list_recipes(self, scope="server"):
        return [dict(recipe) for recipe in self.recipes.values()]

    def by_ids(self, ids):
        return [dict(self.recipes[rid]) for rid in ids if rid in self.recipes]


class FakeAgent:
    """受控推荐代理：默认推荐按轮返回预置生成序列，搜索返回确定性序列。"""

    def __init__(self, default_sequences, search_ids=None):
        self.recipes = {
            rid: {
                "id": rid,
                "name": f"测试菜{rid}",
                "ingredients": [{"name": f"食材{rid}"}],
            }
            for rid in range(1, 61)
        }
        self.recipe_repo = FakeRecipeRepo(self.recipes)
        self.default_sequences = [list(sequence) for sequence in default_sequences]
        self.search_ids = list(search_ids or [])
        self.default_matched_total = len(self.recipes)
        self.recommend_calls = []
        self.search_plan_calls = []
        self.filter_safe_calls = []

    def search_plan(self, keyword, recipes):
        self.search_plan_calls.append((keyword, recipes))
        return {"tool": "exact", "terms": [keyword], "hints": []}

    def recommend(self, payload):
        self.recommend_calls.append(copy.deepcopy(payload))
        search = bool(
            payload.get("keyword") or payload.get("tag") or payload.get("similar_recipe_id")
        )
        if search:
            ids = list(self.search_ids)
            matched_total = len(ids)
            tool = (payload.get("search_plan") or {}).get("tool")
        else:
            if not self.default_sequences:
                raise AssertionError("预置生成序列不足，出现意外重排")
            ids = list(self.default_sequences.pop(0))
            matched_total = self.default_matched_total
            tool = None
        return {
            "recipe_ids": ids,
            "reasons": {str(rid): "测试推荐" for rid in ids},
            "nutrition": {"has_records": False, "totals": {}, "remaining": {}},
            "matched_total": matched_total,
            "matching": {
                "tool": tool,
                "cold_start": False,
                "library_total": len(self.recipes),
                "eligible_total": matched_total,
                "exclusions": {},
                "vector_mode": "local",
                "vector_total": matched_total,
            },
            "shortage": False,
            "degraded": False,
            "shortage_reason": "",
        }

    def filter_safe_ids(self, payload, recipe_ids):
        self.filter_safe_calls.append(list(recipe_ids))
        return [rid for rid in recipe_ids if rid in self.recipes]


class Harness:
    def __init__(self, monkeypatch, default_sequences, search_ids=None):
        self.orders = MemoryOrders()
        self.behavior = BehaviorState()
        self.agent = FakeAgent(default_sequences, search_ids=search_ids)
        self.record_search_interests = Mock()
        self.request_refill = Mock()
        self.request_search = Mock(return_value={"job_id": 1, "status": "queued"})
        monkeypatch.setattr(workflow, "orders", self.orders)
        monkeypatch.setattr(workflow, "interests", self.behavior.interests)
        monkeypatch.setattr(workflow, "recent_changes", self.behavior.recent_changes)
        monkeypatch.setattr(workflow, "record_search_interests", self.record_search_interests)
        monkeypatch.setattr(workflow, "get_request_local_date", lambda *args, **kwargs: date(2026, 1, 1))
        monkeypatch.setattr(workflow, "get_request_timezone_cache_key", lambda *args, **kwargs: "UTC")
        monkeypatch.setattr(workflow.cook1cook_service, "request_refill", self.request_refill)
        monkeypatch.setattr(workflow.cook1cook_service, "request_search", self.request_search)
        self.profiles = Mock()
        self.profiles.get_profile.return_value = {}
        self.rules = Mock()
        self.rules.list_rules.return_value = []
        self.meals = Mock()
        self.meals.trend_items.return_value = []
        self.app = Flask(__name__)
        self.app.testing = True

    def recommend(self, **data):
        data.setdefault("recommendation_limit", 6)
        with self.app.test_request_context("/api/ai/recommend", method="POST", json=data):
            return workflow.recommend_page(
                "user-1", data, self.agent, self.profiles, self.rules, self.meals,
            )


@pytest.fixture
def build_harness(monkeypatch):
    def build(default_sequences, search_ids=None):
        return Harness(monkeypatch, default_sequences, search_ids=search_ids)
    return build


def recipe_ids(result):
    return [row["id"] for row in result["rows"]]


def test_default_limit_six_fields_totals_and_next_offset(build_harness):
    sequence = list(range(1, 19))
    harness = build_harness([sequence])
    result = harness.recommend(offset=0, recommendation_limit=6)

    assert {
        "rows", "total", "offset", "next_offset", "version", "refill", "has_more",
        "shortage_reason", "nutrition", "degraded", "matching", "reused_order",
    } <= set(result)
    assert recipe_ids(result) == sequence[:6]
    assert all(row["recipe_id"] == row["id"] and row["reason"] for row in result["rows"])
    # total 取全部合格候选数，而不是本轮生成序列长度（18）。
    assert result["total"] == 60 and result["total"] != len(sequence)
    assert result["offset"] == 0 and result["next_offset"] == 6
    assert result["has_more"] is True
    assert result["reused_order"] is False and result["refill"] is None
    assert len(harness.agent.recommend_calls) == 1
    assert harness.agent.recommend_calls[0]["recommendation_limit"] == 6
    assert harness.agent.search_plan_calls == []
    harness.request_refill.assert_not_called()
    harness.request_search.assert_not_called()


def test_default_three_batches_reuse_then_round_generates_new_sequence(build_harness):
    first_sequence = list(range(1, 19))
    second_sequence = list(range(19, 37))
    harness = build_harness([first_sequence, second_sequence])

    first = harness.recommend(offset=0)
    assert recipe_ids(first) == first_sequence[:6]
    assert first["offset"] == 0 and first["next_offset"] == 6
    assert first["total"] == 60 and first["reused_order"] is False

    second = harness.recommend(offset=first["next_offset"], version=first["version"])
    assert recipe_ids(second) == first_sequence[6:12]
    assert second["offset"] == 6 and second["next_offset"] == 12
    assert second["reused_order"] is True
    assert second["version"] == first["version"] and second["total"] == 60

    third = harness.recommend(offset=second["next_offset"], version=first["version"])
    assert recipe_ids(third) == first_sequence[12:18]
    assert third["offset"] == 12 and third["next_offset"] == 18
    assert third["reused_order"] is True
    assert third["version"] == first["version"] and third["total"] == 60

    seen = {rid for batch in (first, second, third) for rid in recipe_ids(batch)}
    assert len(seen) == 18
    assert len(harness.agent.recommend_calls) == 1

    # 第 4 批 offset 达到生成序列长度，触发 round 重排并回到新序列首批。
    fourth = harness.recommend(offset=third["next_offset"], version=first["version"])
    assert len(harness.agent.recommend_calls) == 2
    assert fourth["reused_order"] is False
    assert recipe_ids(fourth) == second_sequence[:6]
    assert recipe_ids(fourth) != first_sequence[:6]
    assert fourth["offset"] == 0 and fourth["next_offset"] == 6
    assert fourth["total"] == 60

    # 重排后的新序列可继续复用，不重复调用排序。
    fifth = harness.recommend(offset=fourth["next_offset"], version=fourth["version"])
    assert len(harness.agent.recommend_calls) == 2
    assert fifth["reused_order"] is True
    assert recipe_ids(fifth) == second_sequence[6:12]
    assert fifth["offset"] == 6 and fifth["next_offset"] == 12
    assert fifth["total"] == 60


def test_clicks_rerank_only_after_three_distinct_recipes(build_harness):
    first_sequence = list(range(1, 19))
    second_sequence = list(range(19, 37))
    harness = build_harness([first_sequence, second_sequence])

    first = harness.recommend(offset=0)
    assert recipe_ids(first) == first_sequence[:6]
    harness.behavior.click(10)

    second = harness.recommend(offset=first["next_offset"], version=first["version"])
    assert second["reused_order"] is True
    assert second["version"] == first["version"]
    assert recipe_ids(second) == first_sequence[6:12]
    assert len(harness.agent.recommend_calls) == 1

    # 同一道食谱重复点击不增加不同食谱数，仍按两道不同点击处理。
    harness.behavior.click(11)
    harness.behavior.click(10)
    still_reused = harness.recommend(offset=second["offset"], version=first["version"])
    assert still_reused["reused_order"] is True
    assert still_reused["version"] == first["version"]
    assert recipe_ids(still_reused) == first_sequence[6:12]
    assert len(harness.agent.recommend_calls) == 1

    # 第三道不同食谱触发 clicks 重排，并保留已看前缀避免当前批重复。
    harness.behavior.click(12)
    refreshed = harness.recommend(offset=6, version=first["version"])
    assert len(harness.agent.recommend_calls) == 2
    assert refreshed["reused_order"] is False
    assert refreshed["version"] != first["version"]
    assert refreshed["next_offset"] == refreshed["offset"] + 6
    assert refreshed["total"] == 60
    assert recipe_ids(refreshed) == second_sequence[:6]
    assert set(recipe_ids(refreshed)).isdisjoint(first_sequence[:6])


def test_favorite_changes_rerank_immediately(build_harness):
    first_sequence = list(range(1, 19))
    second_sequence = list(range(19, 37))
    third_sequence = list(range(37, 55))
    harness = build_harness([first_sequence, second_sequence, third_sequence])

    first = harness.recommend(offset=0)
    assert recipe_ids(first) == first_sequence[:6]
    harness.behavior.favorite(58, True)

    # 收藏新增在序列中段立即触发重排，并保留前 6 张已看前缀。
    added = harness.recommend(offset=first["next_offset"], version=first["version"])
    assert len(harness.agent.recommend_calls) == 2
    assert added["reused_order"] is False
    assert added["version"] != first["version"]
    assert added["next_offset"] == added["offset"] + 6
    assert added["total"] == 60
    assert recipe_ids(added) == second_sequence[:6]
    assert set(recipe_ids(added)).isdisjoint(first_sequence[:6])

    # 收藏移除同样立即重排。
    harness.behavior.favorite(58, False)
    removed = harness.recommend(offset=added["next_offset"], version=added["version"])
    assert len(harness.agent.recommend_calls) == 3
    assert removed["reused_order"] is False
    assert removed["version"] != added["version"]
    assert removed["next_offset"] == removed["offset"] + 6
    assert removed["total"] == 60
    assert recipe_ids(removed) == third_sequence[:6]
    previously_seen = set(first_sequence[:6]) | set(second_sequence[:6])
    assert set(recipe_ids(removed)).isdisjoint(previously_seen)


def test_resume_returns_same_batch_without_reranking(build_harness):
    first_sequence = list(range(1, 19))
    second_sequence = list(range(19, 37))
    harness = build_harness([first_sequence, second_sequence])

    first = harness.recommend(offset=0)
    assert recipe_ids(first) == first_sequence[:6]

    # 即使已满足点击和收藏重排条件，resume 仍必须原样返回同一批。
    harness.behavior.click(10)
    harness.behavior.click(11)
    harness.behavior.click(12)
    harness.behavior.favorite(50, True)
    resumed = harness.recommend(offset=0, version=first["version"], resume=True)
    assert resumed["reused_order"] is True
    assert resumed["version"] == first["version"]
    assert resumed["offset"] == 0 and resumed["next_offset"] == 6
    assert resumed["total"] == 60
    assert recipe_ids(resumed) == recipe_ids(first)
    assert len(harness.agent.recommend_calls) == 1

    # resume 不改写快照；下一次正常请求仍按变更触发重排。
    refreshed = harness.recommend(offset=first["next_offset"], version=first["version"])
    assert len(harness.agent.recommend_calls) == 2
    assert refreshed["reused_order"] is False
    assert recipe_ids(refreshed) == second_sequence[:6]
    assert refreshed["version"] != first["version"]


def test_keyword_search_is_deterministic_and_never_stratified(build_harness):
    search_ids = list(range(1, 13))
    harness = build_harness([], search_ids=search_ids)

    first = harness.recommend(keyword="豆腐", offset=0)
    assert len(harness.agent.recommend_calls) == 1
    assert harness.agent.search_plan_calls[0][0] == "豆腐"
    assert harness.agent.recommend_calls[0]["keyword"] == "豆腐"
    assert harness.agent.recommend_calls[0]["recommendation_limit"] == 6
    assert recipe_ids(first) == search_ids[:6]
    assert first["total"] == len(search_ids)
    assert first["offset"] == 0 and first["next_offset"] == 6
    assert first["has_more"] is True and first["reused_order"] is False

    second = harness.recommend(
        keyword="豆腐", offset=first["next_offset"], version=first["version"],
    )
    assert len(harness.agent.recommend_calls) == 1
    assert second["reused_order"] is True
    assert second["version"] == first["version"]
    assert recipe_ids(second) == search_ids[6:12]
    assert second["offset"] == 6 and second["next_offset"] == 0
    assert second["has_more"] is False and second["total"] == len(search_ids)

    # 搜索不受点击/收藏变更影响，重复请求仍返回确定性分页结果。
    harness.behavior.click(10)
    harness.behavior.click(11)
    harness.behavior.click(12)
    harness.behavior.favorite(50, True)
    again = harness.recommend(
        keyword="豆腐", offset=first["offset"], version=first["version"],
    )
    assert len(harness.agent.recommend_calls) == 1
    assert again["reused_order"] is True
    assert recipe_ids(again) == search_ids[:6]
    assert again["total"] == len(search_ids)
