from __future__ import annotations

from typing import Any

from backend.db import db_session


class RecipeSourceRepository:
    def list_sources(self) -> list[dict[str, Any]]:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT id, name, base_url, source_type, enabled, description, created_at, updated_at "
                "FROM recipe_sources WHERE source_type='cook1cook' ORDER BY id"
            )
            return [dict(row) for row in cur.fetchall()]

    def set_enabled(self, source_id: int, enabled: bool) -> dict[str, Any] | None:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                """UPDATE recipe_sources SET enabled=%s, updated_at=now()
                   WHERE id=%s AND source_type='cook1cook' RETURNING *""",
                (enabled, source_id),
            )
            row = cur.fetchone()
            conn.commit()
            return row
