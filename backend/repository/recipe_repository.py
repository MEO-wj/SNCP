from __future__ import annotations

from typing import Any, Literal

from psycopg.types.json import Jsonb

from backend.data.default_recipes import DEFAULT_RECIPES
from backend.db import db_session

RecipeScope = Literal["all", "server"]


class RecipeRepository:
    def list_recipes(
        self,
        keyword: str | None = None,
        tag: str | None = None,
        scope: RecipeScope = "all",
    ) -> list[dict[str, Any]]:
        server_recipes = self._list_server_db_recipes() if scope in {"all", "server"} else []
        merged = self._merge_server_default_recipes(server_recipes)
        return [recipe for recipe in merged if self._matches_recipe(recipe, keyword=keyword, tag=tag)]

    def create_recipe(self, payload: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        existing_recipe = self._find_existing_recipe(str(payload.get("name") or ""))
        if existing_recipe:
            return existing_recipe, False

        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO recipes (
                    name, cuisine, cover_url, source_url, source_provider, source_site_id, external_id, imported_at,
                    tags, ingredients, steps, nutrition, suitable_for, created_at, updated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now(), now())
                RETURNING id, name, cuisine, cover_url, source_url, source_provider, source_site_id, external_id, imported_at,
                          tags, ingredients, steps, nutrition, suitable_for,
                          created_at, updated_at
                """,
                (
                    payload.get("name"),
                    payload.get("cuisine"),
                    payload.get("cover_url"),
                    payload.get("source_url"),
                    payload.get("source_provider"),
                    payload.get("source_site_id"),
                    payload.get("external_id"),
                    payload.get("imported_at"),
                    payload.get("tags") or [],
                    Jsonb(payload.get("ingredients") or []),
                    Jsonb(payload.get("steps") or []),
                    Jsonb(payload.get("nutrition") or {}),
                    payload.get("suitable_for") or [],
                ),
            )
            row = cur.fetchone()
            conn.commit()
        return self._normalize_recipe_row(row), True

    def update_recipe(self, recipe_id: int, payload: dict[str, Any]) -> dict[str, Any] | None:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                """
                UPDATE recipes
                SET name = %s,
                    cuisine = %s,
                    cover_url = %s,
                    source_url = %s,
                    source_provider = %s,
                    source_site_id = %s,
                    external_id = %s,
                    imported_at = %s,
                    tags = %s,
                    ingredients = %s,
                    steps = %s,
                    nutrition = %s,
                    suitable_for = %s,
                    updated_at = now()
                WHERE id = %s
                RETURNING id, name, cuisine, cover_url, source_url, source_provider, source_site_id, external_id, imported_at,
                          tags, ingredients, steps, nutrition, suitable_for,
                          created_at, updated_at
                """,
                (
                    payload.get("name"),
                    payload.get("cuisine"),
                    payload.get("cover_url"),
                    payload.get("source_url"),
                    payload.get("source_provider"),
                    payload.get("source_site_id"),
                    payload.get("external_id"),
                    payload.get("imported_at"),
                    payload.get("tags") or [],
                    Jsonb(payload.get("ingredients") or []),
                    Jsonb(payload.get("steps") or []),
                    Jsonb(payload.get("nutrition") or {}),
                    payload.get("suitable_for") or [],
                    recipe_id,
                ),
            )
            row = cur.fetchone()
            conn.commit()
        return self._normalize_recipe_row(row) if row else None

    def delete_recipe(self, recipe_id: int) -> bool:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM recipes WHERE id = %s", (recipe_id,))
            deleted = cur.rowcount > 0
            conn.commit()
        return deleted

    def upsert_crawled_recipe(self, source_id: int, payload: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        """写入爬虫结果：同一来源的 external_id 或同名服务器食谱不重复插入。"""
        external_id = payload.get("external_id")
        with db_session() as conn, conn.cursor() as cur:
            existing = None
            if external_id:
                cur.execute(
                    "SELECT id FROM recipes WHERE source_site_id = %s AND external_id = %s",
                    (source_id, external_id),
                )
                existing = cur.fetchone()
            if not existing:
                cur.execute(
                    "SELECT id FROM recipes WHERE lower(name) = lower(%s) LIMIT 1",
                    (str(payload.get("name") or ""),),
                )
                existing = cur.fetchone()
            if existing:
                cur.execute(
                    """
                    UPDATE recipes
                    SET name=%s, cuisine=%s, cover_url=%s, source_url=%s, source_provider=%s,
                        source_site_id=%s, external_id=%s, imported_at=now(), tags=%s,
                        ingredients=%s, steps=%s, nutrition=%s, suitable_for=%s, updated_at=now()
                    WHERE id=%s
                    RETURNING id, name, cuisine, cover_url, source_url, source_provider,
                              source_site_id, external_id, imported_at, tags, ingredients, steps,
                              nutrition, suitable_for, created_at, updated_at
                    """,
                    (
                        payload.get("name"), payload.get("cuisine"), payload.get("cover_url"),
                        payload.get("source_url"), payload.get("source_provider"), source_id,
                        external_id, payload.get("tags") or [], Jsonb(payload.get("ingredients") or []),
                        Jsonb(payload.get("steps") or []), Jsonb(payload.get("nutrition") or {}),
                        payload.get("suitable_for") or [], int(existing["id"]),
                    ),
                )
                row = cur.fetchone()
                conn.commit()
                return self._normalize_recipe_row(row), False
            cur.execute(
                """
                INSERT INTO recipes (
                    name, cuisine, cover_url, source_url, source_provider,
                    source_site_id, external_id, imported_at, tags, ingredients, steps,
                    nutrition, suitable_for, created_at, updated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, now(), %s, %s, %s, %s, %s, now(), now())
                RETURNING id, name, cuisine, cover_url, source_url, source_provider,
                          source_site_id, external_id, imported_at, tags, ingredients, steps,
                          nutrition, suitable_for, created_at, updated_at
                """,
                (
                    payload.get("name"), payload.get("cuisine"), payload.get("cover_url"),
                    payload.get("source_url"), payload.get("source_provider"), source_id,
                    external_id, payload.get("tags") or [], Jsonb(payload.get("ingredients") or []),
                    Jsonb(payload.get("steps") or []), Jsonb(payload.get("nutrition") or {}),
                    payload.get("suitable_for") or [],
                ),
            )
            row = cur.fetchone()
            conn.commit()
            return self._normalize_recipe_row(row), True

    def update_cover_url(self, recipe_id: int, cover_url: str | None) -> None:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                """
                UPDATE recipes
                SET cover_url = %s,
                    updated_at = now()
                WHERE id = %s
                """,
                (cover_url, recipe_id),
            )
            conn.commit()

    def _list_server_db_recipes(self) -> list[dict[str, Any]]:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, name, cuisine, cover_url, source_url, source_provider, source_site_id, external_id, imported_at,
                       tags, ingredients, steps, nutrition, suitable_for,
                       created_at, updated_at
                FROM recipes
                ORDER BY updated_at DESC, id DESC
                """
            )
            rows = cur.fetchall()
        return [self._normalize_recipe_row(row) for row in rows]

    def _find_existing_recipe(self, name: str) -> dict[str, Any] | None:
        normalized_name = self._normalize_name(name)
        if not normalized_name:
            return None

        recipes = self.list_recipes(scope="server")
        for recipe in recipes:
            if self._normalize_name(str(recipe.get("name") or "")) == normalized_name:
                return recipe
        return None

    @staticmethod
    def _merge_server_default_recipes(db_recipes: list[dict[str, Any]]) -> list[dict[str, Any]]:
        existing_names = {
            RecipeRepository._normalize_name(str(recipe.get("name") or ""))
            for recipe in db_recipes
            if recipe.get("name")
        }
        builtin_recipes = [
            RecipeRepository._normalize_recipe_row(recipe)
            for recipe in DEFAULT_RECIPES
            if RecipeRepository._normalize_name(str(recipe.get("name") or "")) not in existing_names
        ]
        return builtin_recipes + db_recipes

    @staticmethod
    def _normalize_recipe_row(row: dict[str, Any] | None) -> dict[str, Any] | None:
        if not row:
            return None
        recipe = dict(row)
        recipe["source"] = "library"
        recipe["library_scope"] = "server"
        return recipe

    @staticmethod
    def _matches_recipe(recipe: dict[str, Any], keyword: str | None = None, tag: str | None = None) -> bool:
        keyword = (keyword or "").strip().lower()
        tag = (tag or "").strip().lower()

        tags = [str(item).strip() for item in (recipe.get("tags") or []) if str(item).strip()]
        suitable_for = [str(item).strip() for item in (recipe.get("suitable_for") or []) if str(item).strip()]
        ingredients = recipe.get("ingredients") or []
        ingredient_names: list[str] = []

        for item in ingredients:
            if isinstance(item, dict):
                name = str(item.get("name") or "").strip()
                if name:
                    ingredient_names.append(name)
            elif item:
                ingredient_names.append(str(item).strip())

        if tag and tag not in {item.lower() for item in tags}:
            return False

        if not keyword:
            return True

        searchable_text = " ".join(
            [
                str(recipe.get("name") or ""),
                str(recipe.get("cuisine") or ""),
                *tags,
                *suitable_for,
                *ingredient_names,
            ]
        ).lower()
        return keyword in searchable_text

    @staticmethod
    def _normalize_name(name: str) -> str:
        return "".join(name.split()).lower()


__all__ = ["RecipeRepository", "RecipeScope"]
