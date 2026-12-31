from __future__ import annotations

from typing import Any, Literal

from psycopg import sql
from psycopg.types.json import Jsonb

from backend.data.default_recipes import DEFAULT_RECIPES
from backend.db import db_session
from backend.services.recipe_cover_service import UPLOAD_PATH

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

    def by_ids(self, ids: list[int]) -> list[dict]:
        if not ids:
            return []
        with db_session() as conn, conn.cursor() as cur:
            cur.execute("SELECT * FROM recipes WHERE id=ANY(%s)", (ids,))
            found = {row["id"]: self._normalize_recipe_row(row) for row in cur.fetchall()}
        for row in DEFAULT_RECIPES:
            if row["id"] in ids:
                found[row["id"]] = self._normalize_recipe_row(row)
        return [found[i] for i in ids if i in found]

    def create_recipe(self, payload: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        existing = self._find_existing_recipe(str(payload.get("name") or ""))
        if existing:
            return existing, False
        with db_session() as conn, conn.cursor() as cur:
            row = self._write(cur, payload)
            conn.commit()
            return row, True

    def update_recipe(self, recipe_id: int, payload: dict[str, Any]) -> dict[str, Any] | None:
        with db_session() as conn, conn.cursor() as cur:
            row = self._write(cur, payload, recipe_id)
            conn.commit()
            return row

    def _write(self, cur, payload, recipe_id=None, source_id=None):
        # 白名单限制可写列，编辑时只更新请求中的字段，避免清空已核实数据。
        columns = ("name", "cuisine", "cover_url", "source_url", "source_provider", "tags",
                   "ingredients", "steps", "nutrition", "suitable_for")
        values = {k: payload[k] for k in columns if k in payload}
        for key in ("ingredients", "steps", "nutrition"):
            if key in values:
                values[key] = Jsonb(values[key])
        fields = ("summary", "aliases", "food_category", "cooking_methods", "flavors", "textures",
                  "meal_types", "allergens", "serving_g", "servings", "nutrition_basis",
                  "nutrition_source", "allergens_verified", "nutrition_tags", "source_published_at",
                  "source_modified_at", "source_yield", "source_description")
        features = Jsonb({k: payload[k] for k in fields if k in payload})
        if source_id is not None:
            values.update(source_site_id=source_id, external_id=payload["external_id"])
        if recipe_id is None:
            values["features"] = features
            query = sql.SQL("INSERT INTO recipes ({}) VALUES ({}) RETURNING *").format(
                sql.SQL(",").join(map(sql.Identifier, values)),
                sql.SQL(",").join(sql.Placeholder() for _ in values))
            cur.execute(query, list(values.values()))
        else:
            assignments = [sql.SQL("{}=%s").format(sql.Identifier(key)) for key in values]
            assignments.extend([sql.SQL("features=features || %s"), sql.SQL("updated_at=now()"),
                                sql.SQL("manually_edited=%s")])
            query = sql.SQL("UPDATE recipes SET {} WHERE id=%s RETURNING *").format(sql.SQL(",").join(assignments))
            cur.execute(query, [*values.values(), features, source_id is None, recipe_id])
        return self._normalize_recipe_row(cur.fetchone())

    def approve_crawled_recipe(self, conn, source_id: int, payload: dict[str, Any]) -> tuple[dict | None, bool]:
        """与审批状态共用事务，避免批量审批时部分发布或并发覆盖人工修改。"""
        external_id = str(payload.get("external_id") or "").strip()
        if not external_id or not payload.get("name"):
            return None, False
        if not (payload.get("cover_url") or "").startswith(UPLOAD_PATH) or not (payload.get("summary") or "").strip():
            raise ValueError("采集食谱缺少本地封面或简介")
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"{source_id}/{external_id}",))
            cur.execute("SELECT * FROM recipes WHERE source_site_id=%s AND external_id=%s FOR UPDATE",
                        (source_id, external_id))
            existing = cur.fetchone()
            if existing and existing["manually_edited"]:
                return None, False
            recipe_id = existing["id"] if existing else None
            cur.execute("SELECT 1 FROM recipes WHERE lower(name)=lower(%s) AND id<>%s LIMIT 1",
                        (payload["name"], recipe_id or 0))
            if cur.fetchone() or any(r["name"] == payload["name"] for r in DEFAULT_RECIPES):
                return None, False
            row = self._write(cur, payload, recipe_id, source_id)
            cur.execute("UPDATE recipes SET imported_at=now() WHERE id=%s", (row["id"],))
            cur.execute("UPDATE recipe_library_state SET version=version+1")
            return row, not existing

    def delete_recipe(self, recipe_id: int) -> bool:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM recipes WHERE id=%s", (recipe_id,))
            deleted = cur.rowcount > 0
            if deleted:
                cur.execute("DELETE FROM recipe_interactions WHERE recipe_id=%s", (recipe_id,))
            conn.commit()
            return deleted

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
                SELECT features, id, name, cuisine, cover_url, source_url, source_provider, source_site_id, external_id, imported_at,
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
        recipe = {**(recipe.pop("features", {}) or {}), **recipe}
        # 旧采集数据修复前不把第三方图片地址下发给客户端，后台仍可查看原记录。
        if recipe.get("source_provider") == "Cook1Cook" and not (recipe.get("cover_url") or "").startswith("/static/"):
            recipe["cover_url"] = None
            recipe["enabled"] = False
        recipe.pop("manually_edited", None)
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
