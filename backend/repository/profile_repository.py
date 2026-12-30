from __future__ import annotations

from typing import Any
from uuid import UUID

from psycopg.types.json import Jsonb

from backend.db import db_session


class ProfileRepository:
    def get_profile(self, user_id: UUID) -> dict[str, Any] | None:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT user_id, gender, birth_year, height_cm, weight_kg,
                       chronic_conditions, allergies, blocked_foods, taste_preferences,
                       nutrition_targets, nutrition_limits, targets_updated_at, created_at, updated_at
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
                    chronic_conditions, allergies, blocked_foods, taste_preferences, nutrition_targets, nutrition_limits,
                    targets_updated_at, created_at, updated_at
                ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,now(),now(),now())
                ON CONFLICT (user_id)
                DO UPDATE SET
                    gender = CASE WHEN %s THEN EXCLUDED.gender ELSE health_profiles.gender END,
                    birth_year = CASE WHEN %s THEN EXCLUDED.birth_year ELSE health_profiles.birth_year END,
                    height_cm = CASE WHEN %s THEN EXCLUDED.height_cm ELSE health_profiles.height_cm END,
                    weight_kg = CASE WHEN %s THEN EXCLUDED.weight_kg ELSE health_profiles.weight_kg END,
                    chronic_conditions = CASE WHEN %s THEN EXCLUDED.chronic_conditions ELSE health_profiles.chronic_conditions END,
                    allergies = CASE WHEN %s THEN EXCLUDED.allergies ELSE health_profiles.allergies END,
                    blocked_foods = CASE WHEN %s THEN EXCLUDED.blocked_foods ELSE health_profiles.blocked_foods END,
                    taste_preferences = CASE WHEN %s THEN EXCLUDED.taste_preferences ELSE health_profiles.taste_preferences END,
                    nutrition_targets = CASE WHEN %s THEN EXCLUDED.nutrition_targets ELSE health_profiles.nutrition_targets END,
                    nutrition_limits = CASE WHEN %s THEN EXCLUDED.nutrition_limits ELSE health_profiles.nutrition_limits END,
                    targets_updated_at = CASE WHEN
                        (%s AND EXCLUDED.nutrition_targets IS DISTINCT FROM health_profiles.nutrition_targets)
                        OR (%s AND EXCLUDED.nutrition_limits IS DISTINCT FROM health_profiles.nutrition_limits)
                        THEN now() ELSE health_profiles.targets_updated_at END,
                    updated_at = now()
                RETURNING user_id, gender, birth_year, height_cm, weight_kg,
                          chronic_conditions, allergies, blocked_foods, taste_preferences, nutrition_targets, nutrition_limits, targets_updated_at, created_at, updated_at,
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
                    payload.get("blocked_foods") or [],
                    payload.get("taste_preferences") or [],
                    Jsonb(payload.get("nutrition_targets", {})), Jsonb(payload.get("nutrition_limits", {})),
                    "gender" in payload, "birth_year" in payload, "height_cm" in payload, "weight_kg" in payload,
                    "chronic_conditions" in payload, "allergies" in payload, "blocked_foods" in payload, "taste_preferences" in payload,
                    "nutrition_targets" in payload, "nutrition_limits" in payload,
                    "nutrition_targets" in payload, "nutrition_limits" in payload,
                ),
            )
            row = cur.fetchone()
            conn.commit()
        return row



__all__ = ["ProfileRepository"]
