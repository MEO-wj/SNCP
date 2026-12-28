"""食谱推荐 Agent：两个原子工具——本地向量检索、外部来源抓取。"""

from __future__ import annotations

from typing import Any

from ai_end.services.literec_service import RecipeVectorIndex, build_recipe_doc
from ai_end.services.recipe_crawler_service import RecipeCrawlerService, assert_chinese_recipe, localize_recipe_to_chinese
from ai_end.skills.recipe_localization_skill import build_recipe_localization_messages
from backend.repository.recipe_repository import RecipeRepository
from backend.repository.recipe_source_repository import RecipeSourceRepository
from backend.services.ai_gateway_service import AiGatewayService


class RecommendationAgent:
    def __init__(
        self,
        *,
        recipe_repo: RecipeRepository | None = None,
        source_repo: RecipeSourceRepository | None = None,
        crawler: RecipeCrawlerService | None = None,
        gateway: AiGatewayService | None = None,
        index: RecipeVectorIndex | None = None,
    ) -> None:
        self.recipe_repo = recipe_repo or RecipeRepository()
        self.source_repo = source_repo or RecipeSourceRepository()
        self.crawler = crawler or RecipeCrawlerService()
        self.gateway = gateway or AiGatewayService()
        self.index = index or RecipeVectorIndex()

    def _embed_fn(self):
        if not self.gateway.is_available("embedding"):
            return None
        gateway = self.gateway

        def embed(texts: list[str]) -> list[list[float]]:
            return gateway.embed_texts(texts)["embeddings"]

        return embed

    @staticmethod
    def _build_query(payload: dict[str, Any]) -> str:
        keyword = str(payload.get("keyword") or payload.get("query") or "").strip()
        if keyword:
            return keyword
        parts: list[str] = []
        for key in ("profile",):
            value = payload.get(key)
            if isinstance(value, dict):
                parts.extend(str(item) for item in value.values() if isinstance(item, (str, int, float)) and str(item).strip())
        rules = payload.get("rules") or []
        for rule in rules:
            if isinstance(rule, dict):
                parts.extend(str(item) for item in (rule.get("tips") or []) if str(item).strip())
        return " ".join(parts) or "营养均衡 家常食谱"

    def _local_tool(self, query: str, recipes: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
        embed_fn = self._embed_fn()
        self.index.sync(recipes, embed_fn)
        ranked = self.index.search(query, embed_fn=embed_fn, limit=limit)
        by_id = {str(recipe.get("id")): recipe for recipe in recipes if recipe.get("id") is not None}
        items: list[dict[str, Any]] = []
        for entry in ranked:
            recipe = by_id.get(str(entry["recipe_id"]))
            if not recipe:
                continue
            items.append(
                {
                    **recipe,
                    "score": entry["score"],
                    "recommendation_reason": "根据本地 LiteRec 向量检索匹配",
                    "tool_source": "local_search",
                }
            )
        return items

    def _localize_recipe(self, recipe: dict[str, Any], source: dict[str, Any]) -> dict[str, Any]:
        """中文化约束：优先让文本模型翻译，再用本地规则兜底并强制校验无英文。"""
        candidate = dict(recipe)
        if self.gateway.is_available("text"):
            try:
                translated = self.gateway.complete_json(
                    build_recipe_localization_messages(candidate),
                    pool_kind="text",
                    max_tokens=1200,
                    response_format_type="json_object",
                )
                for key in ("name", "cuisine", "tags", "ingredients", "steps", "suitable_for"):
                    if key in translated and translated[key] not in (None, "", []):
                        candidate[key] = translated[key]
            except Exception:
                pass
        localized = localize_recipe_to_chinese(candidate, source.get("name"))
        assert_chinese_recipe(localized)
        return localized

    def crawl_sources(self, source_ids: list[int] | None = None, keyword: str | None = None, limit: int = 5) -> dict[str, Any]:
        """抓取指定来源（或全部启用来源）并写入 recipes 表。"""
        sources = self.source_repo.list_sources()
        if source_ids:
            wanted = {int(item) for item in source_ids}
            sources = [source for source in sources if int(source["id"]) in wanted]
        else:
            sources = [source for source in sources if source.get("enabled")]
        imported: list[dict[str, Any]] = []
        errors: list[str] = []
        for source in sources:
            result = self.crawler.crawl_source(source, keyword=keyword, limit=limit)
            errors.extend(result.get("errors") or [])
            for recipe in result.get("recipes") or []:
                try:
                    # Agent 入库约束：统一转换为中文并校验，不允许英文字段进入食谱库。
                    localized = self._localize_recipe(recipe, source)
                except Exception as exc:
                    errors.append(f"{source.get('name')} 食谱中文转换校验失败: {exc}")
                    continue
                stored, created = self.recipe_repo.upsert_crawled_recipe(int(source["id"]), localized)
                if stored:
                    imported.append({"recipe_id": stored.get("id"), "name": stored.get("name"), "created": created})
        return {"imported": imported, "errors": errors, "sources": [source["name"] for source in sources]}

    def crawl_and_recommend(self, payload: dict[str, Any], recipes: list[dict[str, Any]], query: str, limit: int) -> dict[str, Any]:
        crawl_result = self.crawl_sources(
            source_ids=payload.get("source_ids") if isinstance(payload.get("source_ids"), list) else None,
            keyword=str(payload.get("keyword") or "").strip() or None,
            limit=max(1, min(int(payload.get("crawl_limit") or 5), 10)),
        )
        # 抓取后重新读取服务器食谱，保证新导入的结果立即进入检索。
        refreshed = self.recipe_repo.list_recipes(scope="server")
        merged = {str(item.get("id")): item for item in [*recipes, *refreshed] if item.get("id") is not None}
        items = self._local_tool(query, list(merged.values()), limit)
        return {
            "items": items,
            "provider": "agent",
            "tool": "crawl_and_local_search",
            "trace": {
                "local_search": {"query": query, "limit": limit},
                "crawl_recipes": crawl_result,
            },
            "message": "本地结果不足，已调用外部来源抓取并重新检索。",
        }

    def recommend(self, payload: dict[str, Any]) -> dict[str, Any]:
        recipes = payload.get("recipes") if isinstance(payload.get("recipes"), list) else []
        if not recipes:
            recipes = self.recipe_repo.list_recipes(scope="server")
        limit = max(1, min(int(payload.get("recommendation_limit") or 8), 16))
        query = self._build_query(payload)
        local_items = self._local_tool(query, recipes, limit)
        keyword = str(payload.get("keyword") or "").strip()
        force_crawl = bool(payload.get("force_crawl") or payload.get("prefer_external"))
        enabled_sources = [source for source in self.source_repo.list_sources() if source.get("enabled")]
        should_crawl = force_crawl or (bool(keyword) and len(local_items) == 0 and bool(enabled_sources))
        if should_crawl:
            return self.crawl_and_recommend(payload, recipes, query, limit)
        return {
            "items": local_items,
            "provider": "agent",
            "tool": "local_search",
            "trace": {"local_search": {"query": query, "limit": limit, "results": len(local_items)}},
            "message": "已使用本地 LiteRec 向量检索完成推荐。",
        }


__all__ = ["RecommendationAgent"]
