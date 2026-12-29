from __future__ import annotations

import json
from pathlib import Path

from ai_end.services.literec_service import RecipeVectorIndex, build_recipe_doc
from ai_end.services.recipe_crawler_service import RecipeCrawlerService
from backend.services.recommendation_agent import RecommendationAgent


def test_recipe_vector_index_search(tmp_path):
    index = RecipeVectorIndex(tmp_path / "recipes.sqlite", dim=64)
    recipes = [
        {"id": 1, "name": "清炒西兰花", "tags": ["低脂", "蔬菜"], "ingredients": [{"name": "西兰花"}]},
        {"id": 2, "name": "番茄牛腩", "tags": ["高蛋白"], "ingredients": [{"name": "牛肉"}, {"name": "番茄"}]},
        {"id": 3, "name": "香蕉奶昔", "tags": ["甜品"], "ingredients": [{"name": "香蕉"}]},
    ]
    assert "西兰花" in build_recipe_doc(recipes[0])
    results = index.search("牛肉 番茄", recipes=recipes, limit=3)
    assert results[0]["recipe_id"] == "2"
    assert all("score" in item for item in results)
    index.close()


def test_themealdb_mapping(monkeypatch):
    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"meals": [{
                "idMeal": "1", "strMeal": "Test Soup", "strArea": "Chinese", "strCategory": "Soup",
                "strInstructions": "Cook it.", "strMealThumb": "https://example.com/a.jpg",
                "strIngredient1": "rice", "strMeasure1": "100g",
            }]}

    monkeypatch.setattr("ai_end.services.recipe_crawler_service.requests.get", lambda *a, **k: Response())
    service = RecipeCrawlerService()
    result = service.crawl_source({"name": "Test", "base_url": "https://example.com/api", "source_type": "themealdb_api"}, keyword="soup")
    assert result["errors"] == []
    recipe = result["recipes"][0]
    assert recipe["name"] == "中式汤"
    assert recipe["external_id"] == "themealdb-1"
    assert recipe["ingredients"][0]["name"] == "米饭"
    assert not any(any(c.isascii() and c.isalpha() for c in str(recipe[key])) for key in ("name", "cuisine"))


def test_jsonld_mapping():
    html = '<script type="application/ld+json">{"@type":"Recipe","name":"番茄炒蛋","recipeIngredient":["番茄 2个","鸡蛋 2个"],"recipeInstructions":["炒熟"]}</script>'
    items = RecipeCrawlerService._extract_jsonld_recipes(html)
    recipe = RecipeCrawlerService._map_jsonld_recipe(items[0], {"name": "测试站"}, "https://example.com/recipe")
    assert recipe["name"] == "番茄炒蛋"
    assert len(recipe["ingredients"]) == 2


def test_localize_english_recipe_to_chinese():
    from ai_end.services.recipe_crawler_service import assert_chinese_recipe, localize_recipe_to_chinese
    recipe = localize_recipe_to_chinese({
        "name": "Leblebi Soup", "cuisine": "Tunisian", "tags": ["Soup"],
        "ingredients": [{"name": "Olive Oil", "amount": "2 tbs"}, {"name": "Onion", "amount": "1 medium"}],
        "steps": ["Heat the oil in a large pot."], "source_provider": "TheMealDB",
    })
    assert_chinese_recipe(recipe)
    assert "汤" in recipe["name"]
    assert all(not any(c.isascii() and c.isalpha() for c in item["name"]) for item in recipe["ingredients"])
    assert all(not any(c.isascii() and c.isalpha() for c in step) for step in recipe["steps"])


class FakeRecipeRepo:
    def __init__(self, recipes):
        self.recipes = recipes
        self.imported = []

    def list_recipes(self, keyword=None, tag=None, scope="all"):
        return list(self.recipes)

    def upsert_crawled_recipe(self, source_id, recipe):
        stored = {**recipe, "id": len(self.recipes) + 1}
        self.recipes.append(stored)
        self.imported.append(stored)
        return stored, True


class FakeSourceRepo:
    def list_sources(self):
        return [{"id": 1, "name": "TheMealDB", "base_url": "https://example.com", "source_type": "themealdb_api", "enabled": True}]


class FakeGateway:
    def is_available(self, kind):
        return False


class FakeCrawler:
    def crawl_source(self, source, keyword=None, limit=5):
        return {"recipes": [{"name": "番茄炒蛋", "source_provider": source["name"], "external_id": "x1", "ingredients": [{"name": "番茄"}]}], "errors": []}


def test_literec_score_reorders_rules_candidates():
    from ai_end.services.ai_service import AIService

    service = AIService.__new__(AIService)
    recipes = [
        {"id": 1, "name": "清蒸鲈鱼", "tags": ["清淡"], "ingredients": [{"name": "鲈鱼"}], "_literec_score": 0.1},
        {"id": 2, "name": "番茄豆腐汤", "tags": ["清淡"], "ingredients": [{"name": "番茄"}, {"name": "豆腐"}], "_literec_score": 0.9},
        {"id": 3, "name": "花生拌面", "tags": ["家常"], "ingredients": [{"name": "花生"}], "_literec_score": 1.0},
    ]
    items = service._recommend_with_rules(
        {
            "recipes": recipes,
            "profile": {"allergies": ["花生"]},
            "rules": [],
            "context": {"recommendation_limit": 4},
        }
    )
    names = [item["name"] for item in items]
    assert names[0] == "番茄豆腐汤"
    assert "花生拌面" not in names
    assert all(not key.startswith("_") for item in items for key in item)


def test_agent_local_and_crawl(tmp_path):
    recipes = [{"id": 1, "name": "番茄炒蛋", "tags": ["家常"], "ingredients": [{"name": "番茄"}]}]
    repo = FakeRecipeRepo(recipes)
    agent = RecommendationAgent(
        recipe_repo=repo, source_repo=FakeSourceRepo(), crawler=FakeCrawler(), gateway=FakeGateway(),
        index=RecipeVectorIndex(tmp_path / "index.sqlite", dim=64),
    )
    local = agent.recommend({"keyword": "番茄", "recipes": recipes})
    assert local["tool"] == "local_search"
    assert local["items"][0]["id"] == 1
    crawled = agent.recommend({"keyword": "牛肉", "force_crawl": True, "recipes": recipes})
    assert crawled["tool"] == "crawl_and_local_search"
    assert len(repo.imported) == 1
    assert any(item["name"] == "番茄炒蛋" for item in crawled["items"])
