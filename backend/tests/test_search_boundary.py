"""饮食领域边界：两条自然语言检索链路都不得把无关闲聊当成食谱需求。"""

from __future__ import annotations

from datetime import date
from unittest.mock import Mock

from backend.services import cook1cook_tools as tools
from backend.services.recommendation_agent import RecommendationAgent
from backend.services.recipe_intent import plan_search


def _recipe(rid, name):
    return {
        "id": rid, "name": name, "ingredients": [{"name": "鸡蛋"}],
        "nutrition": {"protein": 5}, "nutrition_basis": "per_serving",
        "nutrition_source": "测试配方", "allergens_verified": True,
    }


def _agent(tmp_path):
    gateway = Mock()
    gateway.pool_enabled.return_value = False
    index = Mock()
    agent = RecommendationAgent(gateway=gateway, index=index)
    return agent, gateway


def test_off_topic_query_returns_no_recipes_without_model_calls(tmp_path):
    agent, gateway = _agent(tmp_path)
    recipes = [_recipe(1, "番茄炒蛋"), _recipe(2, "清炒西兰花")]
    plan = plan_search("今天天气怎么样，帮我写首诗", recipes, gateway)
    assert plan["tool"] == "off_topic" and plan["terms"] == []
    result = agent.recommend({"recipes": recipes, "keyword": "今天天气怎么样", "search_plan": plan})
    assert result["recipe_ids"] == []
    assert result["shortage"] is False
    assert result["matching"]["tool"] == "off_topic"
    gateway.complete_json.assert_not_called()
    gateway.embed_texts.assert_not_called()


def test_chatter_mixed_with_food_keeps_only_food_terms(tmp_path):
    agent, gateway = _agent(tmp_path)
    recipes = [_recipe(1, "番茄炒蛋")]
    plan = plan_search("今天好累啊，随便来点清淡的，顺便写首诗", recipes, gateway)
    assert plan["tool"] == "semantic"
    assert plan["terms"] == ["清淡"]
    assert "诗" not in " ".join(plan["terms"])


def test_model_output_off_domain_terms_are_dropped(tmp_path):
    agent, gateway = _agent(tmp_path)
    gateway.pool_enabled.return_value = True
    gateway.is_available.return_value = True
    gateway.complete_json.return_value = {
        "tool": "semantic", "terms": ["清淡", "写诗", "天气", "https://test"], "hints": ["川菜", "电影"],
    }
    plan = agent.search_plan("想要清淡的，随便聊聊天气", [_recipe(1, "番茄炒蛋")])
    assert plan["terms"] == ["清淡"]
    assert plan["hints"] == ["川菜"]


def test_local_fallback_rejects_chatter_as_exact_term(tmp_path):
    agent, gateway = _agent(tmp_path)
    recipes = [_recipe(1, "番茄炒蛋")]
    plan = plan_search("帮我写一首诗", recipes, gateway)
    assert plan["tool"] == "off_topic"
    plan = plan_search("番茄炒蛋", recipes, gateway)
    assert plan == {"tool": "exact", "terms": ["番茄炒蛋"], "hints": []}


def test_off_topic_search_page_does_not_enqueue_crawl(monkeypatch, tmp_path):
    from flask import Flask

    from backend.services import recommendation_workflow as workflow

    agent, gateway = _agent(tmp_path)
    recipes = [_recipe(1, "番茄炒蛋"), _recipe(2, "清炒西兰花")]
    agent.recipe_repo = Mock()
    agent.recipe_repo.list_recipes.return_value = recipes
    agent.recipe_repo.by_ids.return_value = []

    orders = Mock()
    orders.read_versions.return_value = {"version": "v1"}
    orders.read_order.return_value = None
    monkeypatch.setattr(workflow, "orders", orders)
    monkeypatch.setattr(workflow, "get_request_local_date", lambda *args, **kwargs: date(2026, 1, 1))
    monkeypatch.setattr(workflow, "get_request_timezone_cache_key", lambda *args, **kwargs: "utc")
    monkeypatch.setattr(workflow, "_meals", lambda *args, **kwargs: [])
    record = Mock()
    monkeypatch.setattr(workflow, "record_search_interests", record)
    request_search = Mock()
    monkeypatch.setattr(workflow.cook1cook_service, "request_search", request_search)
    request_refill = Mock()
    monkeypatch.setattr(workflow.cook1cook_service, "request_refill", request_refill)

    profiles = Mock()
    profiles.get_profile.return_value = {}
    rules = Mock()
    rules.list_rules.return_value = []

    with Flask(__name__).test_request_context("/api/ai/recommend"):
        result = workflow.recommend_page(
            "user-1", {"keyword": "今天天气怎么样"}, agent, profiles, rules, Mock(),
        )
    assert result["rows"] == [] and result["total"] == 0
    assert result["refill"] is None
    assert result["matching"]["tool"] == "off_topic"
    request_search.assert_not_called()
    request_refill.assert_not_called()
    record.assert_called_once_with("user-1", [])
    gateway.complete_json.assert_not_called()


def test_admin_agent_ignores_off_topic_instruction(monkeypatch):
    gateway = Mock()
    gateway.complete_json.return_value = {"mode": "add", "count": 100, "terms": ["新闻"], "exclude": []}
    submit = Mock(return_value={"job_id": 1, "status": "queued"})
    monkeypatch.setattr(tools.sync, "submit_plan", submit)
    result = tools.assistant("帮我拉取100条新闻", gateway)
    assert result["status"] == "clarify" and submit.call_count == 0


def test_admin_agent_filters_off_domain_terms(monkeypatch):
    gateway = Mock()
    gateway.complete_json.return_value = {
        "mode": "add", "count": 100, "terms": ["中式", "写诗", "电影"], "exclude": ["甜品", "笑话"],
    }
    submit = Mock(return_value={"job_id": 2, "status": "queued"})
    monkeypatch.setattr(tools.sync, "submit_plan", submit)
    result = tools.assistant("帮我拉取100道中餐，不要甜品", gateway)
    assert result["job_id"] == 2
    assert submit.call_args.args[3] == ["中式"]
    assert submit.call_args.args[4] == ["甜品"]


def test_admin_agent_date_branch_ignores_off_topic(monkeypatch):
    gateway = Mock()
    gateway.complete_json.return_value = {"tool_calls": []}
    submit = Mock(return_value={"job_id": 3, "status": "queued"})
    monkeypatch.setattr(tools.sync, "submit", submit)
    result = tools.assistant("2024-05-01 帮我写一首诗", gateway)
    assert result["status"] == "clarify" and submit.call_count == 0
