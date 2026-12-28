"""外部食谱来源抓取工具：把配置站点的内容归一化为食谱库结构。

MVP 支持两种来源：
- themealdb_api：公开 JSON API，可直接演示抓取链路；
- html：读取页面中的 schema.org Recipe JSON-LD，供后续接入中文食谱网站。
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urljoin

import requests

from backend.services.external_recipe_service import (
    AREA_LABELS,
    CATEGORY_LABELS,
    TAG_LABELS,
    ExternalRecipeService,
)

LATIN_RE = re.compile(r"[A-Za-z]")


def _has_latin(value: str) -> bool:
    return bool(LATIN_RE.search(value or ""))


def _chinese_or(value: str, fallback: str) -> str:
    text = str(value or "").strip()
    if not text or _has_latin(text):
        return fallback
    return text


def _chinese_list(values: list[str], fallback: str | None = None) -> list[str]:
    result: list[str] = []
    for value in values:
        text = str(value or "").strip()
        if text and not _has_latin(text) and text not in result:
            result.append(text)
    if not result and fallback:
        result.append(fallback)
    return result


def localize_recipe_to_chinese(recipe: dict[str, Any], source_name: str | None = None) -> dict[str, Any]:
    """把外部食谱全部转换为中文字段，未知英文内容用中文兜底，不保留英文原文。"""
    translated_ingredients: list[dict[str, str]] = []
    for index, item in enumerate(recipe.get("ingredients") or [], 1):
        if isinstance(item, dict):
            raw_name = str(item.get("name") or "").strip()
            raw_amount = str(item.get("amount") or "").strip()
        else:
            raw_name, raw_amount = str(item or "").strip(), ""
        if not raw_name:
            continue
        name = ExternalRecipeService._translate_ingredient_name(raw_name, index=index)
        name = _chinese_or(name, f"外部食材{index}")
        amount = ExternalRecipeService._translate_amount(raw_amount)
        amount = "" if _has_latin(amount) else amount
        translated_ingredients.append({"name": name, "amount": amount})

    raw_steps = "\n".join(str(step).strip() for step in (recipe.get("steps") or []) if str(step).strip())
    raw_tags = recipe.get("tags") if isinstance(recipe.get("tags"), list) else []
    raw_cuisine = str(recipe.get("cuisine") or "").strip()
    raw_name = str(recipe.get("name") or "").strip()
    if raw_name and not _has_latin(raw_name):
        name = raw_name
    else:
        name = ExternalRecipeService._translate_recipe_name(
            raw_name,
            category=raw_cuisine,
            area=raw_cuisine,
            ingredients=translated_ingredients,
        )
    name = _chinese_or(name, "外部食谱")
    if raw_cuisine and not _has_latin(raw_cuisine):
        cuisine = raw_cuisine
    else:
        cuisine = (
            ExternalRecipeService._translate_label(raw_cuisine, AREA_LABELS)
            or ExternalRecipeService._translate_label(raw_cuisine, CATEGORY_LABELS)
            or "家常"
        )
    cuisine = _chinese_or(cuisine, "家常")
    tags = _chinese_list(
        [
            ExternalRecipeService._translate_label(tag, TAG_LABELS)
            or ExternalRecipeService._translate_label(tag, CATEGORY_LABELS)
            or ExternalRecipeService._translate_label(tag, AREA_LABELS)
            for tag in raw_tags
        ],
        fallback="家常",
    )
    steps = ExternalRecipeService._build_chinese_steps(raw_steps, translated_ingredients)
    steps = [_chinese_or(step, "按常规步骤烹饪。") for step in steps]
    if not steps:
        steps = ["按常规步骤烹饪，注意少油少盐。"]
    provider = source_name or str(recipe.get("source_provider") or "")
    if _has_latin(provider):
        provider = {"TheMealDB": "公共食谱库"}.get(provider.strip(), "外部食谱")
    provider = _chinese_or(provider, "外部食谱")

    return {
        **recipe,
        "name": name,
        "cuisine": cuisine,
        "source_provider": provider,
        "tags": tags[:6],
        "ingredients": translated_ingredients,
        "steps": steps[:12],
        "suitable_for": _chinese_list([str(item) for item in (recipe.get("suitable_for") or [])]),
    }


def assert_chinese_recipe(recipe: dict[str, Any]) -> None:
    """Agent 入库前强制校验：名称、菜系、标签、食材、步骤都不得包含英文字母。"""
    fields = [recipe.get("name"), recipe.get("cuisine"), recipe.get("source_provider")]
    fields.extend(recipe.get("tags") or [])
    fields.extend(recipe.get("suitable_for") or [])
    for item in recipe.get("ingredients") or []:
        if isinstance(item, dict):
            fields.extend([item.get("name"), item.get("amount")])
        else:
            fields.append(item)
    fields.extend(recipe.get("steps") or [])
    bad = [str(value) for value in fields if value and _has_latin(str(value))]
    if bad:
        raise ValueError("食谱必须全部使用中文，检测到英文内容: " + "; ".join(bad[:3]))


class RecipeCrawlerService:
    def __init__(self, timeout: int = 15) -> None:
        self.timeout = timeout

    def crawl_source(self, source: dict[str, Any], keyword: str | None = None, limit: int = 5) -> dict[str, Any]:
        source_type = str(source.get("source_type") or "html").strip().lower()
        base_url = str(source.get("base_url") or "").strip().rstrip("/")
        if not base_url.startswith(("http://", "https://")):
            return {"recipes": [], "errors": ["来源地址必须是 HTTP(S) URL"]}
        if source_type == "themealdb_api":
            result = self._crawl_themealdb(source, base_url, keyword=keyword, limit=limit)
        elif source_type == "html":
            result = self._crawl_html(source, base_url, limit=limit)
        else:
            return {"recipes": [], "errors": [f"不支持的来源类型: {source_type}"]}
        localized = []
        for recipe in result.get("recipes") or []:
            localized.append(localize_recipe_to_chinese(recipe, source.get("name")))
        result["recipes"] = localized
        return result

    def _crawl_themealdb(self, source: dict[str, Any], base_url: str, *, keyword: str | None, limit: int) -> dict[str, Any]:
        recipes: list[dict[str, Any]] = []
        errors: list[str] = []
        try:
            meals: list[dict[str, Any]] = []
            name = str(source.get("name") or "TheMealDB")
            if keyword:
                response = requests.get(f"{base_url}/search.php", params={"s": keyword}, timeout=self.timeout)
                response.raise_for_status()
                meals = response.json().get("meals") or []
            else:
                for _ in range(max(1, min(limit, 8))):
                    response = requests.get(f"{base_url}/random.php", timeout=self.timeout)
                    response.raise_for_status()
                    meals.extend(response.json().get("meals") or [])
            for meal in meals[: max(1, limit)]:
                recipe = self._map_themealdb_meal(meal, source_name=name)
                if recipe:
                    recipes.append(recipe)
        except Exception as exc:
            errors.append(f"TheMealDB 抓取失败: {exc}")
        return {"recipes": recipes, "errors": errors}

    @staticmethod
    def _map_themealdb_meal(meal: dict[str, Any], *, source_name: str) -> dict[str, Any] | None:
        raw_name = str(meal.get("strMeal") or "").strip()
        if not raw_name:
            return None
        ingredients: list[dict[str, str]] = []
        for index in range(1, 21):
            name = str(meal.get(f"strIngredient{index}") or "").strip()
            if name:
                ingredients.append({"name": name, "amount": str(meal.get(f"strMeasure{index}") or "").strip()})
        steps = [
            line.strip()
            for line in str(meal.get("strInstructions") or "").replace("\r", "\n").split("\n")
            if line.strip()
        ]
        tags = [part.strip() for part in str(meal.get("strTags") or "").split(",") if part.strip()]
        return {
            "name": raw_name,
            "cuisine": str(meal.get("strArea") or "").strip() or None,
            "cover_url": str(meal.get("strMealThumb") or "").strip() or None,
            "source_url": str(meal.get("strSource") or meal.get("strYoutube") or "").strip() or None,
            "source_provider": source_name,
            "external_id": f"themealdb-{meal.get('idMeal')}",
            "tags": tags[:6],
            "ingredients": ingredients,
            "steps": steps[:12],
            "nutrition": {},
            "suitable_for": [],
        }

    def _crawl_html(self, source: dict[str, Any], base_url: str, *, limit: int) -> dict[str, Any]:
        recipes: list[dict[str, Any]] = []
        errors: list[str] = []
        try:
            response = requests.get(base_url, headers={"User-Agent": "SNCP-RecipeCrawler/1.0"}, timeout=self.timeout)
            response.raise_for_status()
            for item in self._extract_jsonld_recipes(response.text)[: max(1, limit)]:
                recipe = self._map_jsonld_recipe(item, source, base_url)
                if recipe:
                    recipes.append(recipe)
            if not recipes:
                errors.append("页面中没有可解析的 Recipe JSON-LD")
        except Exception as exc:
            errors.append(f"HTML 抓取失败: {exc}")
        return {"recipes": recipes, "errors": errors}

    @staticmethod
    def _extract_jsonld_recipes(html: str) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        blocks = re.findall(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', html, re.S | re.I)

        def walk(node: Any) -> None:
            if isinstance(node, list):
                for value in node:
                    walk(value)
            elif isinstance(node, dict):
                nodes = node.get("@graph") if "@graph" in node else node
                if isinstance(nodes, list):
                    walk(nodes)
                node_type = node.get("@type")
                types = node_type if isinstance(node_type, list) else [node_type]
                if any(str(value).lower() == "recipe" for value in types if value):
                    results.append(node)

        for block in blocks:
            try:
                walk(json.loads(block.strip()))
            except (ValueError, TypeError):
                continue
        return results

    @staticmethod
    def _map_jsonld_recipe(item: dict[str, Any], source: dict[str, Any], base_url: str) -> dict[str, Any] | None:
        name = str(item.get("name") or "").strip()
        if not name:
            return None
        raw_ingredients = item.get("recipeIngredient") or item.get("ingredients") or []
        if isinstance(raw_ingredients, str):
            raw_ingredients = [raw_ingredients]
        ingredients = [{"name": str(value).strip(), "amount": ""} for value in raw_ingredients if str(value).strip()]
        raw_steps = item.get("recipeInstructions") or []
        steps: list[str] = []
        if isinstance(raw_steps, str):
            steps = [part.strip() for part in raw_steps.split("\n") if part.strip()]
        elif isinstance(raw_steps, list):
            for step in raw_steps:
                if isinstance(step, str) and step.strip():
                    steps.append(step.strip())
                elif isinstance(step, dict) and str(step.get("text") or "").strip():
                    steps.append(str(step["text"]).strip())
        image = item.get("image")
        if isinstance(image, list):
            image = image[0] if image else None
        if isinstance(image, dict):
            image = image.get("url")
        url = item.get("url") or base_url
        return {
            "name": name,
            "cuisine": None,
            "cover_url": str(image).strip() if image else None,
            "source_url": urljoin(base_url, str(url)),
            "source_provider": str(source.get("name") or "外部食谱"),
            "external_id": None,
            "tags": [str(value).strip() for value in (item.get("recipeCategory") or []) if str(value).strip()][:6]
            if isinstance(item.get("recipeCategory"), list)
            else ([str(item["recipeCategory"]).strip()] if item.get("recipeCategory") else []),
            "ingredients": ingredients,
            "steps": steps[:12],
            "nutrition": {},
            "suitable_for": [],
        }


__all__ = ["RecipeCrawlerService", "localize_recipe_to_chinese", "assert_chinese_recipe"]
