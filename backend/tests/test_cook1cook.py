"""固定本地样本验证站点、发布日、归一化和模型调用契约。"""
from datetime import timedelta
from io import BytesIO
import json
from unittest.mock import MagicMock, Mock

import pytest
from PIL import Image

from ai_end.services.literec_service import build_recipe_doc
from ai_end.services.recipe_crawler_service import RecipeCrawlerService, published_at
from backend.services import cook1cook_tools as tools
from backend.services import recipe_cover_service as covers
from backend.services.cook1cook_recipe import fetch_cover, normalize_recipe
from backend.services.recommendation_agent import portion


def test_sitemap_dedup_and_partial_failure(monkeypatch):
    source = RecipeCrawlerService()
    root = "https://cook1cook.com"
    pages = {
        root + "/sitemap.xml": b"""<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
            <sitemap><loc>https://cook1cook.com/sitemaps/recipes-1.xml</loc></sitemap>
            <sitemap><loc>https://cook1cook.com/sitemaps/recipes-2.xml</loc></sitemap></sitemapindex>""",
        root + "/sitemaps/recipes-1.xml": b"""<urlset>
            <url><loc>https://cook1cook.com/fil/recipe/12</loc></url>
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
    model.complete_json.return_value = {"summary": "番茄与鸡蛋同炒，酸甜可口，可以补充蛋白质。"}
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
    assert model.complete_json.call_count == 2
    assert model.complete_json.call_args.kwargs["pool_kind"] == "text"
    assert row["summary"] in build_recipe_doc(row)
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


def test_hong_kong_recipe_and_generated_summary_are_simplified():
    model = Mock()
    model.complete_json.return_value = dict(summary="蒸鱸魚配薑絲，口感鮮嫩，可補充蛋白質。",
                                            flavors=["鹹鮮"], textures=["鮮嫩"], cooking_methods=["清蒸"])
    raw = dict(name="清蒸鱸魚食譜", recipeCuisine="粵菜", recipeCategory="魚類", keywords="鮮味,清蒸",
               recipeIngredient=["鱸魚 1條", "薑絲 少許"], recipeInstructions=["將魚蒸熟，灑上薑絲。"],
               description="鮮甜美味", nutrition={"proteinContent": "12g"})
    row = normalize_recipe(raw, "7", "https://cook1cook.com/recipe/7", model)
    assert row["name"] == "清蒸鲈鱼" and row["cuisine"] == "粤菜"
    assert row["ingredients"][0]["amount"] == "1条"
    assert row["steps"] == ["将鱼蒸熟，洒上姜丝。"]
    assert row["tags"] == ["鲜味", "清蒸"] and row["flavors"] == ["咸鲜"]
    assert row["nutrition_tags"] == ["蛋白质"] and not portion(row)
    assert "口感鲜嫩，可补充蛋白质" in build_recipe_doc(row)
    assert raw["name"] == "清蒸鱸魚食譜"
    model.complete_json.assert_called_once()


@pytest.mark.parametrize("summary", ["", "新鲜美味值得尝试的菜品。", "可补充蛋白质，每份含有50克。", "可补充蛋白质，还能治疗高血压。"])
def test_invalid_summary_stops_publication(summary):
    model = Mock()
    model.complete_json.return_value = {"summary": summary}
    raw = dict(name="蒸蛋", recipeIngredient=["鸡蛋 2个"], recipeInstructions=["蒸熟"],
               nutrition={"proteinContent": "10g"})
    with pytest.raises(ValueError, match="简介"):
        normalize_recipe(raw, "8", "url", model)


def test_cover_is_verified_compressed_and_reused(monkeypatch, tmp_path):
    monkeypatch.setattr(covers, "UPLOAD_DIR", tmp_path)
    source = BytesIO()
    Image.new("RGBA", (2000, 1000), (255, 0, 0, 80)).save(source, "PNG")
    crawler = Mock()
    crawler.cover.side_effect = [b"<html>404</html>", source.getvalue()]
    data = fetch_cover({"image": ["bad", {"url": "ok"}]}, crawler)
    with Image.open(BytesIO(data)) as image:
        assert image.size == (1200, 600) and image.format == "JPEG"
    assert len(data) <= 512 * 1024
    url = covers.save_crawled_cover(data)
    assert url.startswith(covers.UPLOAD_PATH) and url == covers.save_crawled_cover(data)
    assert [item.read_bytes() for item in tmp_path.iterdir()] == [data]
    assert covers.normalize_recipe_cover_url(url, "http://internal") == url
    for link in [None, [], "http://img.cook1cook.com/a", "https://img.cook1cook.com.evil.invalid/x",
                 "https://img.cook1cook.com@localhost/x"]:
        with pytest.raises(ValueError, match="封面"):
            fetch_cover({"image": link}, RecipeCrawlerService())


def test_cdn_download_uses_https_without_redirects_and_caps_size(monkeypatch):
    url = "https://img.cook1cook.com/jpg/1200x0/q95/upload/cover/sample.jpg"
    response = MagicMock(status_code=302)
    response.__enter__.return_value = response
    get = Mock(return_value=response)
    monkeypatch.setattr("ai_end.services.recipe_crawler_service.requests.get", get)
    with pytest.raises(ValueError, match="HTTP 302"):
        RecipeCrawlerService().cover(url)
    assert get.call_args.kwargs["allow_redirects"] is False
    response.status_code = 200
    response.iter_content.return_value = [b"x" * 65536] * 129
    with pytest.raises(ValueError, match="大小限制"):
        RecipeCrawlerService().cover(url)


def test_model_required_even_for_chinese_and_no_unverified_numbers():
    raw = dict(name="清蒸鲈鱼", recipeIngredient=["鲈鱼 一条"], recipeInstructions=["蒸熟"])
    gw = Mock()
    gw.is_available.return_value = False
    with pytest.raises(ValueError, match="文本模型"):
        normalize_recipe(raw, "2", "url", gw)
    gw.complete_json.assert_not_called()


def test_repair_command_is_registered(monkeypatch):
    from flask import Flask
    from backend.services import cook1cook_service
    monkeypatch.setattr(cook1cook_service.threading.Thread, "start", Mock())
    app = Flask(__name__)
    cook1cook_service.init_app(app)
    result = app.test_cli_runner().invoke(args=["repair-cook1cook", "--help"])
    assert result.exit_code == 0 and "--limit" in result.output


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
    gateway = Mock()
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


def test_public_category_search_filters_names_and_paginates(monkeypatch):
    from ai_end.services.recipe_search import search_remote
    from ai_end.services.recipe_crawler_service import CATEGORIES, CATEGORY_API

    source = RecipeCrawlerService()
    def read(url):
        if url == CATEGORIES:
            return r'{\"id\":\"307\",\"name\":\"四川菜\",\"parentId\":\"27\"}'.encode()
        assert url.startswith(CATEGORY_API + "?ids=307&page=")
        assert url.endswith("&limit=12&sortBy=latest")
        page = 2 if "page=2" in url else 1
        return json.dumps({"total": 13, "recipes": [{"id": "99", "title": "麻辣豆腐"},
            {"id": str(page), "title": "宮保雞丁"}, {"id": "bad", "title": "宮保雞丁"}]}).encode()
    monkeypatch.setattr(source, "_read", read)
    matches = list(search_remote(source, ["宫保鸡丁"], 5, hints=["川菜"], exact=True))
    assert [row[0] for row in matches] == ["1", "2"]
    assert [row[0] for row in search_remote(source, ["中餐"], 5)] == ["99", "1", "2"]
    assert not list(search_remote(source, ["不存在的菜"], 5))


def test_direct_and_semantic_search_plans():
    from backend.services.recommendation_agent import RecommendationAgent
    from backend.services.recipe_intent import preference_terms
    gateway = Mock()
    index = Mock()
    agent = RecommendationAgent(gateway=gateway, index=index)
    rows = [{"name": "番茄炒蛋", "id": 1}, {"name": "鸡蛋饼", "id": 2}]
    plan = agent.search_plan("西红柿炒蛋", rows)
    result = agent.recommend({"recipes": rows, "keyword": "西红柿炒蛋", "search_plan": plan})
    assert result["recipe_ids"] == [1] and result["matching"]["tool"] == "exact"
    gateway.complete_json.assert_not_called()
    index.similarities.assert_not_called()
    gateway.complete_json.return_value = {"tool": "semantic", "terms": ["清淡", "肉类", "https://test", "不相关"]}
    plan = agent.search_plan("想要清淡的，有点肉，不要辣", rows)
    assert preference_terms(plan) == ["清淡", "肉类"]
    assert "https://test" not in plan["terms"]
    assert "不要辣" not in gateway.complete_json.call_args.args[0][-1]["content"]


def test_admin_agent_target_and_quota(monkeypatch):
    gateway = Mock()
    gateway.complete_json.return_value = {"mode": "add", "count": 105, "terms": ["中式"], "exclude": ["甜品"]}
    submit = Mock(return_value={"job_id": 3, "status": "queued"})
    monkeypatch.setattr(tools.sync, "submit_plan", submit)
    instruction = "帮我拉取100多道中餐，不要甜品"
    assert tools.assistant(instruction, gateway)["job_id"] == 3
    submit.assert_called_once_with(instruction, 120, "add", ["中式"], ["甜品"])
    assert tools.assistant("拉取20道食谱", gateway)["status"] == "clarify"
    assert submit.call_count == 1
