"""推荐版本与排序快照。业务记录始终从 PostgreSQL 读取。"""
from psycopg.types.json import Jsonb

from backend.db import db_session


def bump_user_state_version(user_id):
    with db_session() as conn, conn.cursor() as cur:
        cur.execute("UPDATE users SET recommendation_version = recommendation_version + 1 WHERE id=%s", (user_id,))
        conn.commit()


def bump_global_recipe_library_version():
    with db_session() as conn, conn.cursor() as cur:
        cur.execute("UPDATE recipe_library_state SET version=version+1")
        conn.commit()


def read_versions(user_id):
    with db_session() as conn, conn.cursor() as cur:
        cur.execute("""
            SELECT u.recommendation_version, l.version,
                   (SELECT jsonb_agg(ARRAY[d.id::text, d.upstream_model, c.base_url] ORDER BY d.priority, d.id)
                    FROM ai_deployments d JOIN ai_channels c ON c.id=d.channel_id
                    WHERE d.enabled AND c.enabled AND d.capabilities @> ARRAY['embedding']::text[]) AS models
            FROM users u CROSS JOIN recipe_library_state l WHERE u.id=%s
        """, (user_id,))
        return cur.fetchone()


def read_order(user_id, version, offset, limit, client_version):
    # 原因与 ID 对齐存储，避免换一批时传输和反序列化全库说明。
    with db_session() as conn, conn.cursor() as cur:
        cur.execute("""
            WITH ordered AS (
                SELECT recipe_ids, reasons, details, cardinality(recipe_ids) AS total
                FROM recipe_orders WHERE user_id=%s AND version=%s
            ), page AS (
                SELECT *, CASE WHEN details->>'order_version' = %s THEN mod(%s, greatest(total, 1))
                               ELSE 0 END AS pos, least(total, %s) AS size FROM ordered
            )
            SELECT pos, total, details,
                   recipe_ids[pos+1:pos+size] || recipe_ids[1:greatest(0,pos+size-total)] AS ids,
                   reasons[pos+1:pos+size] || reasons[1:greatest(0,pos+size-total)] AS reasons
            FROM page
        """, (user_id, version, client_version, offset, limit))
        row = cur.fetchone()
        if row:
            row["details"]["reasons"] = {str(rid): reason for rid, reason in zip(row["ids"], row["reasons"])}
        return row


def viewed_prefix(user_id, version, order_version, offset):
    with db_session() as conn, conn.cursor() as cur:
        cur.execute("""
            SELECT recipe_ids[1:%s] AS ids FROM recipe_orders
            WHERE user_id=%s AND NOT search AND version=%s AND details->>'order_version'=%s
        """, (offset, user_id, version, order_version))
        row = cur.fetchone()
        return row["ids"] if row else None


def save_order(user_id, version, ids, details, search):
    metadata = dict(details)
    reasons = metadata.pop("reasons")
    with db_session() as conn, conn.cursor() as cur:
        cur.execute("""
            INSERT INTO recipe_orders(user_id, version, recipe_ids, details, search, reasons)
            VALUES (%s,%s,%s,%s,%s,%s)
            ON CONFLICT(user_id,search) DO UPDATE SET version=EXCLUDED.version,
            recipe_ids=EXCLUDED.recipe_ids, details=EXCLUDED.details, reasons=EXCLUDED.reasons, updated_at=now()
        """, (user_id, version, ids, Jsonb(metadata), search, [reasons[str(i)] for i in ids]))
        conn.commit()
