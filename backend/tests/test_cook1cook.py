"""固定本地样本验证站点、发布日、归一化和模型调用契约。"""
from datetime import timedelta
import json
from unittest.mock import Mock

import pytest

from ai_end.services.recipe_crawler_service import RecipeCrawlerService, published_at
from backend.services import cook1cook_tools as tools
from backend.services.cook1cook_recipe import normalize_recipe
from backend.services.recommendation_agent import portion


def test_sitemap_dedup_and_partial_failure(monkeypatch):
    source = RecipeCrawlerService()
    root = "https://cook1cook.com"
    pages = {
        root + "/sitemap.xml": b"""<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
            <sitemap><loc>https://cook1cook.com/sitemaps/recipes-1.xml</loc></sitemap>
            <sitemap><loc>https://cook1cook.com/sitemaps/recipes-2.xml</loc></sitemap></sitemapindex>""",
        root + "/sitemaps/recipes-1.xml": b"""<urlset>
            <url><loc>https://cook1cook.com/en/recipe/12</loc></url>
            <url><loc>https://cook1cook.com/zh-hk/recipe/12</loc></url>
            <url><loc>https://cook1cook.com/recipe/13</loc></url></urlset>""",
        root + "/sitemaps/recipes-2.xml": b"bad",
    }
    with pytest.raises(ValueError):
        source._read("https://other.invalid/recipe/12")
    monkeypatch.setattr(source, "_read", pages.__getitem__)
    links, errors = source.discover()
    assert set(links) == {"12", "13"}
    assert "/zh-hk/" in links["12"][0] and len(errors) == 1
    html = '<script type="application/ld+json">{"@graph":[{"@type":"Recipe","name":"鱼"}]}</script>'
    assert source._extract_jsonld_recipes(html)[0]["name"] == "鱼"


def test_date_cutoff_and_known_portion():
    assert published_at({"datePublished": "2025-04-05T16:00:00Z"}).date().isoformat() == "2025-04-06"
    with pytest.raises(ValueError):
        published_at({"dateModified": "2025-05-01"})
    model = Mock()
    raw = dict(name="番茄炒蛋食譜", description="原始简介", recipeIngredient=["番茄 100克", "鸡蛋 2个"],
               recipeInstructions=[{"text":"番茄切块，炒熟"}], recipeYield="2人份",
               nutrition={"proteinContent":"8 g", "sodiumContent":"1 g", "fatContent":"2.1 克"})
    row = normalize_recipe(raw, "123", "https://cook1cook.com/recipe/123", model)
    assert row["source_description"] == "原始简介"
    assert row["ingredients"][0]["weight_g"] == 100 and row["servings"] == 2
    assert row["nutrition"] == {"protein": 8, "fat": 2.1}
    assert not portion(row)
    raw["nutrition"]["servingSize"] = "1份"
    assert portion(normalize_recipe(raw, "123", "url", model))["protein"] == 8
    model.complete_json.assert_not_called()
    for ingredient in ["外部食材1", "其他食材", ""]:
        with pytest.raises(ValueError):
            normalize_recipe({**raw, "recipeIngredient": [ingredient]}, "123", "url", model)


def test_localization_cannot_invent_amount():
    model = Mock()
    raw = dict(name="Eggs", recipeIngredient=["eggs 2"], recipeInstructions=["boil"])
    model.complete_json.return_value = dict(name="鸡蛋", uncertain=False, ingredients=[dict(name="鸡蛋",amount="3个")],
                                            steps=["煮熟"])
    with pytest.raises(ValueError, match="数量"):
        normalize_recipe(raw, "123", "url", model)


def test_tools_strict_dispatch_and_response(monkeypatch):
    sync = tools.sync
    today = sync.now_hk().date()
    submit = Mock(return_value={"status":"queued","job_id":11})
    monkeypatch.setattr(sync, "submit", submit)
    for args in [{}, {"date":"bad"}, {"date":today.isoformat()}, {"date":(today+timedelta(days=1)).isoformat()}]:
        with pytest.raises(ValueError):
            tools.dispatch("cook1cook_backfill", args)
    with pytest.raises(ValueError):
        tools.dispatch("cook1cook_update_today", {"url":"https://example.org"})
    with pytest.raises(ValueError):
        tools.dispatch("other", {})
    submit.assert_not_called()
    monkeypatch.setattr(sync, "enabled", lambda: False)
    gateway = Mock()
    assert tools.assistant("更新今天",gateway)["status"] == "disabled"
    gateway.complete_json.assert_not_called()
    monkeypatch.setattr(sync, "enabled", lambda: True)
    gateway.complete_json.return_value = {"tool_calls":[]}
    assert tools.assistant("回拉",gateway)["status"] == "clarify"
    submit.assert_not_called()
    yesterday = today - timedelta(days=1)
    call = {"type":"function","id":"c1","function":{"name":"cook1cook_backfill",
            "arguments":json.dumps({"date":yesterday.isoformat()})}}
    gateway.complete_json.return_value = {"tool_calls":[call]}
    with pytest.raises(ValueError, match="日期不一致"):
        tools.assistant("更新今天", gateway)
    submit.assert_not_called()
    gateway.complete_json.side_effect = [{"tool_calls":[call]}, RuntimeError("回传失败")]
    assert tools.assistant("回拉昨天", gateway)["job_id"] == 11
    submit.assert_called_once_with(yesterday)
    ack = gateway.complete_json.call_args.args[0][-2]
    assert ack["tool_call_id"] == "c1" and json.loads(ack["content"])["job_id"] == 11
    tools.dispatch("cook1cook_update_today", {})
    submit.assert_called_with(today)
