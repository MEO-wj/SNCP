from __future__ import annotations

from typing import Any
from uuid import UUID

from backend.db import db_session


class ProfileRepository:
    def get_profile(self, user_id: UUID) -> dict[str, Any] | None:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT user_id, gender, birth_year, height_cm, weight_kg,
                       chronic_conditions, allergies, taste_preferences,
                       created_at, updated_at
                FROM health_profiles
                WHERE user_id = %s
                """,
                (user_id,),
            )
            row = cur.fetchone()
        return row

    def upsert_profile(self, user_id: UUID, payload: dict[str, Any]) -> dict[str, Any]:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO health_profiles (
                    user_id, gender, birth_year, height_cm, weight_kg,
                    chronic_conditions, allergies, taste_preferences, created_at, updated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, now(), now())
                ON CONFLICT (user_id)
                DO UPDATE SET
                    gender = EXCLUDED.gender,
                    birth_year = EXCLUDED.birth_year,
                    height_cm = EXCLUDED.height_cm,
                    weight_kg = EXCLUDED.weight_kg,
                    chronic_conditions = EXCLUDED.chronic_conditions,
                    allergies = EXCLUDED.allergies,
                    taste_preferences = EXCLUDED.taste_preferences,
                    updated_at = now()
                RETURNING user_id, gender, birth_year, height_cm, weight_kg,
                          chronic_conditions, allergies, taste_preferences, created_at, updated_at,
                          (SELECT avatar_data FROM users WHERE id = health_profiles.user_id) AS avatar_data
                """,
                (
                    user_id,
                    payload.get("gender"),
                    payload.get("birth_year"),
                    payload.get("height_cm"),
                    payload.get("weight_kg"),
                    payload.get("chronic_conditions") or [],
                    payload.get("allergies") or [],
                    payload.get("taste_preferences") or [],
                ),
            )
            row = cur.fetchone()
            conn.commit()
        return row



__all__ = ["ProfileRepository"]
