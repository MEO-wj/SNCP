"""采集候选的私有暂存与人工审批。批准前不创建公共食谱或公开图片文件。"""

from __future__ import annotations

import base64

from psycopg.types.json import Jsonb

from backend.data.default_recipes import DEFAULT_RECIPES
from backend.db import db_session
from backend.repository.recipe_repository import RecipeRepository
from backend.services.cook1cook_recipe import simplify_recipe_fields
from backend.services.recipe_cover_service import save_crawled_cover
from backend.services.recommendation_agent import RecommendationAgent

SCHEMA_SQL = [
    """CREATE TABLE IF NOT EXISTS cook1cook_reviews (
        id BIGSERIAL PRIMARY KEY, source_id BIGINT NOT NULL REFERENCES recipe_sources(id),
        external_id TEXT NOT NULL, digest TEXT NOT NULL, payload JSONB NOT NULL,
        cover BYTEA, status TEXT NOT NULL DEFAULT 'pending', submitted_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        reviewer UUID, reviewed_at TIMESTAMPTZ
    )""",
    """CREATE UNIQUE INDEX IF NOT EXISTS cook1cook_pending_source ON cook1cook_reviews(source_id, external_id)
       WHERE status='pending'""",
    """CREATE UNIQUE INDEX IF NOT EXISTS cook1cook_pending_name ON cook1cook_reviews(lower(payload->>'name'))
       WHERE status='pending'""",
    """CREATE TABLE IF NOT EXISTS cook1cook_job_reviews (
        job_id BIGINT REFERENCES cook1cook_jobs(id) ON DELETE CASCADE,
        review_id BIGINT REFERENCES cook1cook_reviews(id) ON DELETE CASCADE,
        PRIMARY KEY(job_id,review_id)
    )""",
]


def _duplicate(conn, source_id, key, name, review_id=0):
    if any(r["name"].casefold() == name.casefold() for r in DEFAULT_RECIPES):
        return True
    return bool(conn.execute("""
        SELECT 1 FROM recipes WHERE lower(name)=lower(%s)
          AND (source_site_id IS DISTINCT FROM %s OR external_id IS DISTINCT FROM %s)
        UNION ALL SELECT 1 FROM cook1cook_reviews
          WHERE status='pending' AND lower(payload->>'name')=lower(%s) AND id<>%s LIMIT 1
    """, (name, source_id, key, name, review_id)).fetchone())


def stage(conn, source_id, payload, digest, cover):
    key = payload["external_id"]
    if conn.execute("""
        SELECT 1 FROM cook1cook_reviews WHERE source_id=%s AND external_id=%s AND digest=%s AND status='rejected'
    """, (source_id, key, digest)).fetchone():
        return None
    if _duplicate(conn, source_id, key, payload["name"]):
        return None
    row = conn.execute("""
        INSERT INTO cook1cook_reviews(source_id, external_id, digest, payload, cover)
        VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id
    """, (source_id, key, digest, Jsonb(payload), cover)).fetchone()
    return row["id"] if row else None


def preview(row):
    result = dict(row["payload"], review_id=row["id"], submitted_at=row["submitted_at"].isoformat())
    if row["cover"]:
        result["cover_url"] = "data:image/jpeg;base64," + base64.b64encode(row["cover"]).decode("ascii")
    return result


def page(limit, offset):
    # 正式库标签只取待审总数，不读取图片。
    if not 0 <= limit <= 50 or not 0 <= offset < 2**63:
        raise ValueError("分页参数无效")
    with db_session() as conn:
        rows = conn.execute("""
            SELECT * FROM cook1cook_reviews WHERE status='pending'
            ORDER BY id DESC LIMIT %s OFFSET %s
        """, (limit, offset))
        total = conn.execute("SELECT count(*) FROM cook1cook_reviews WHERE status='pending'").fetchone()["count"]
        return {"items": [preview(row) for row in rows], "total": total}


def edit(review_id, data):
    editable = {"name", "cuisine", "ingredients", "steps", "tags", "suitable_for", "summary",
                "aliases", "food_category", "cooking_methods", "flavors", "textures", "allergens",
                "allergens_verified", "meal_types", "nutrition", "nutrition_basis", "nutrition_source",
                "servings", "serving_g"}
    with db_session() as conn, conn.transaction():
        row = conn.execute("""
            SELECT * FROM cook1cook_reviews WHERE id=%s AND status='pending' FOR UPDATE
        """, (review_id,)).fetchone()
        if not row:
            raise ValueError("食谱不存在或已经处理")
        payload = row["payload"]
        payload.update({k: v for k, v in data.items() if k in editable})
        payload = simplify_recipe_fields(payload)
        row["payload"] = payload
        if not payload["ingredients"] or not payload["steps"] or not str(payload.get("summary") or "").strip():
            raise ValueError("待审核食谱必须包含食材、步骤和简介")
        if any(k in data and not isinstance(data[k], str) for k in ("summary", "cuisine", "food_category")):
            raise ValueError("食谱简介、菜系和分类应为文本")
        if _duplicate(conn, row["source_id"], row["external_id"], payload["name"], review_id):
            raise ValueError("已存在同名食谱")
        conn.execute("UPDATE cook1cook_reviews SET payload=%s WHERE id=%s", (Jsonb(payload), review_id))
        return preview(row)


def _index_pending(ids):
    # 先关闭读事务再调用向量模型。提交时重新核对审核内容，避免同时编辑导致向量过期。
    with db_session() as conn:
        rows = conn.execute("""
            SELECT id, payload FROM cook1cook_reviews
            WHERE id=ANY(%s) AND status='pending' AND octet_length(cover)>0
        """, (ids,)).fetchall()
    if len(rows) != len(ids):
        raise ValueError("部分食谱已处理或缺少封面，请刷新后重试")
    originals = {row["id"]: row["payload"] for row in rows}
    docs = [dict(simplify_recipe_fields(payload), id=rid) for rid, payload in originals.items()]
    agent = RecommendationAgent()
    try:
        if agent.reindex(docs) != len(docs):
            raise ValueError("向量数量不完整")
    except Exception as exc:
        raise ValueError("食谱向量构建失败，已保留待审核记录，请检查向量服务和食谱内容") from exc
    finally:
        agent.index.close()
    return originals


def decide(action, ids, reviewer):
    if action not in ("approve", "reject") or not isinstance(ids, list) or not 1 <= len(ids) <= 100:
        raise ValueError("请选择通过或驳回，每次处理 1 至 100 道食谱")
    if any(type(i) is not int or not 0 < i < 2**63 for i in ids) or len(set(ids)) != len(ids):
        raise ValueError("审核编号无效或重复")
    approve = action == "approve"
    indexed = _index_pending(ids) if approve else {}
    repo = RecipeRepository()
    with db_session() as conn, conn.transaction():
        rows = conn.execute("""
            SELECT * FROM cook1cook_reviews WHERE id=ANY(%s) AND status='pending' ORDER BY id FOR UPDATE
        """, (ids,)).fetchall()
        if len(rows) != len(ids):
            raise ValueError("部分食谱已处理，请刷新后重试")
        if approve and any(row["payload"] != indexed[row["id"]] for row in rows):
            raise ValueError("审核期间食谱内容已变更，请刷新后重新确认")
        for row in rows:
            if approve:
                payload = dict(simplify_recipe_fields(row["payload"]), cover_url=save_crawled_cover(row["cover"]))
                stored, _ = repo.approve_crawled_recipe(conn, row["source_id"], payload)
                if not stored:
                    raise ValueError(f"《{payload['name']}》同名或已被人工编辑，请核对后重试")
            conn.execute("""
                UPDATE cook1cook_catalog SET state=%s WHERE external_id=%s AND digest=%s
            """, ("published" if approve else "rejected", row["external_id"], row["digest"]))
        conn.execute("""
            UPDATE cook1cook_reviews SET status=%s, cover=NULL, reviewer=%s, reviewed_at=now() WHERE id=ANY(%s)
        """, ("approved" if approve else "rejected", reviewer, ids))
    return {"count": len(rows)}
