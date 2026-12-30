from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from psycopg.types.json import Jsonb

from backend.db import db_session


class MealRepository:
    def delete_meals(self, user_id: UUID, meal_ids: list[int]) -> bool:
        """只删除当前用户的完整选区，明细由 meal_items 外键级联删除。"""
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                "DELETE FROM meals WHERE user_id = %s AND id = ANY(%s)",
                (user_id, meal_ids),
            )
            if cur.rowcount != len(meal_ids):
                conn.rollback()
                return False
            conn.commit()
            return True

    def trend_items(self, user_id: UUID, start: datetime, stop: datetime) -> list[dict[str, Any]]:
        """只读统计所需的字段，同一餐的多种食物共用一个餐次编号。"""
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT m.id AS meal_id, m.meal_type, m.eaten_at, m.note,
                       i.food_id, i.food_name, i.food_category, i.weight_g, i.source, i.nutrition
                FROM meals m JOIN meal_items i ON i.meal_id = m.id
                WHERE m.user_id = %s AND m.eaten_at >= %s AND m.eaten_at < %s
                ORDER BY m.eaten_at ASC, m.id ASC, i.id ASC
                """,
                (user_id, start, stop),
            )
            return cur.fetchall()

    def create_meal(
        self,
        user_id: UUID,
        meal_type: str,
        eaten_at: datetime,
        client_request_id: str | None,
        note: str | None,
        items: list[dict[str, Any]],
    ) -> tuple[int, bool]:
        with db_session() as conn, conn.cursor() as cur:
            created = True

            if client_request_id:
                cur.execute(
                    """
                    INSERT INTO meals (user_id, meal_type, eaten_at, client_request_id, note)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (user_id, client_request_id) DO NOTHING
                    RETURNING id
                    """,
                    (user_id, meal_type, eaten_at, client_request_id, note),
                )
                inserted = cur.fetchone()
                if inserted:
                    meal_id = inserted["id"]
                else:
                    created = False
                    cur.execute(
                        """
                        SELECT id
                        FROM meals
                        WHERE user_id = %s AND client_request_id = %s
                        """,
                        (user_id, client_request_id),
                    )
                    existing = cur.fetchone()
                    if not existing:
                        raise RuntimeError("failed to resolve existing meal after idempotent insert")
                    meal_id = existing["id"]
            else:
                cur.execute(
                    """
                    INSERT INTO meals (user_id, meal_type, eaten_at, note)
                    VALUES (%s, %s, %s, %s)
                    RETURNING id
                    """,
                    (user_id, meal_type, eaten_at, note),
                )
                meal_id = cur.fetchone()["id"]

            if created:
                for item in items:
                    cur.execute(
                        """
                        INSERT INTO meal_items (
                            meal_id, food_id, food_name, food_category, weight_g, source, nutrition
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            meal_id,
                            item.get("food_id"),
                            item.get("food_name"),
                            item.get("food_category"),
                            item.get("weight_g"),
                            item.get("source"),
                            Jsonb(item.get("nutrition") or {}),
                        ),
                    )
            conn.commit()

        return meal_id, created

    def list_recent_meals(self, user_id: UUID, limit: int = 12) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit or 12), 30))
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, meal_type, eaten_at, client_request_id, note, created_at
                FROM meals
                WHERE user_id = %s
                ORDER BY eaten_at DESC, id DESC
                LIMIT %s
                """,
                (user_id, safe_limit),
            )
            meals = cur.fetchall()
            if not meals:
                return []

            meal_ids = [row["id"] for row in meals]
            cur.execute(
                """
                SELECT id, meal_id, food_id, food_name, food_category, weight_g, source, nutrition, created_at
                FROM meal_items
                WHERE meal_id = ANY(%s)
                ORDER BY id ASC
                """,
                (meal_ids,),
            )
            items = cur.fetchall()

        items_by_meal: dict[int, list[dict[str, Any]]] = {}
        for item in items:
            items_by_meal.setdefault(item["meal_id"], []).append(item)

        return [{**meal, "items": items_by_meal.get(meal["id"], [])} for meal in meals]

__all__ = ["MealRepository"]
