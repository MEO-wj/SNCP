from __future__ import annotations

from typing import Any
from uuid import UUID

from backend.db import db_session


class RecipeSourceRepository:
    def list_sources(self) -> list[dict[str, Any]]:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT id, name, base_url, source_type, enabled, description, created_at, updated_at "
                "FROM recipe_sources ORDER BY enabled DESC, id"
            )
            return [dict(row) for row in cur.fetchall()]

    def get_source(self, source_id: int) -> dict[str, Any] | None:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT id, name, base_url, source_type, enabled, description, created_at, updated_at "
                "FROM recipe_sources WHERE id = %s",
                (source_id,),
            )
            row = cur.fetchone()
            return dict(row) if row else None

    def create_source(self, payload: dict[str, Any], actor_user_id: UUID | None) -> dict[str, Any]:
        name = str(payload.get("name") or "").strip()
        base_url = str(payload.get("base_url") or "").strip().rstrip("/")
        source_type = str(payload.get("source_type") or "html").strip().lower()
        if not name:
            raise ValueError("来源名称不能为空")
        if not base_url.startswith(("http://", "https://")):
            raise ValueError("来源地址必须是 HTTP(S) URL")
        if source_type not in {"themealdb_api", "html"}:
            raise ValueError("source_type 仅支持 themealdb_api 或 html")
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO recipe_sources (name, base_url, source_type, enabled, description, created_by) "
                "VALUES (%s, %s, %s, %s, %s, %s) RETURNING *",
                (name, base_url, source_type, bool(payload.get("enabled", True)),
                 str(payload.get("description") or "").strip(), actor_user_id),
            )
            row = cur.fetchone()
            conn.commit()
            return dict(row)

    def update_source(self, source_id: int, payload: dict[str, Any]) -> dict[str, Any] | None:
        fields: list[str] = []
        values: list[Any] = []
        for key in ("name", "base_url", "source_type", "description"):
            if key in payload:
                value = str(payload.get(key) or "").strip()
                if key == "base_url":
                    value = value.rstrip("/")
                    if not value.startswith(("http://", "https://")):
                        raise ValueError("来源地址必须是 HTTP(S) URL")
                if key == "source_type" and value not in {"themealdb_api", "html"}:
                    raise ValueError("source_type 仅支持 themealdb_api 或 html")
                if key == "name" and not value:
                    raise ValueError("来源名称不能为空")
                fields.append(f"{key} = %s")
                values.append(value)
        if "enabled" in payload:
            fields.append("enabled = %s")
            values.append(bool(payload["enabled"]))
        if not fields:
            return self.get_source(source_id)
        values.append(source_id)
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                f"UPDATE recipe_sources SET {', '.join(fields)}, updated_at = now() WHERE id = %s RETURNING *",
                values,
            )
            row = cur.fetchone()
            conn.commit()
            return dict(row) if row else None

    def delete_source(self, source_id: int) -> bool:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM recipe_sources WHERE id = %s", (source_id,))
            deleted = cur.rowcount > 0
            conn.commit()
            return deleted


__all__ = ["RecipeSourceRepository"]
