"""推荐功能的增量建表和用户行为记录。负数 ID 对应内置食谱。"""
from backend.db import db_session

SCHEMA_SQL = [
    """CREATE TABLE IF NOT EXISTS recipe_search_interests (
        user_id UUID REFERENCES users(id) ON DELETE CASCADE, term TEXT NOT NULL,
        hits INTEGER NOT NULL DEFAULT 1, last_seen TIMESTAMPTZ NOT NULL DEFAULT now(),
        PRIMARY KEY(user_id,term))""",
    "ALTER TABLE meal_items ADD COLUMN IF NOT EXISTS food_id TEXT",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS recommendation_version BIGINT NOT NULL DEFAULT 0",
    "ALTER TABLE recipes ADD COLUMN IF NOT EXISTS features JSONB NOT NULL DEFAULT '{}'",
    "ALTER TABLE recipes ADD COLUMN IF NOT EXISTS manually_edited BOOLEAN NOT NULL DEFAULT false",
    "ALTER TABLE health_profiles ADD COLUMN IF NOT EXISTS blocked_foods TEXT[] NOT NULL DEFAULT '{}'",
    "ALTER TABLE health_profiles ADD COLUMN IF NOT EXISTS nutrition_targets JSONB NOT NULL DEFAULT '{}'",
    "ALTER TABLE health_profiles ADD COLUMN IF NOT EXISTS nutrition_limits JSONB NOT NULL DEFAULT '{}'",
    "ALTER TABLE health_profiles ADD COLUMN IF NOT EXISTS targets_updated_at TIMESTAMPTZ",
    """CREATE TABLE IF NOT EXISTS recipe_library_state (
        singleton BOOLEAN PRIMARY KEY DEFAULT true CHECK(singleton), version BIGINT NOT NULL DEFAULT 1)""",
    "INSERT INTO recipe_library_state DEFAULT VALUES ON CONFLICT DO NOTHING",
    """CREATE TABLE IF NOT EXISTS recipe_orders (
        user_id UUID REFERENCES users(id) ON DELETE CASCADE, version TEXT NOT NULL,
        search BOOLEAN NOT NULL, PRIMARY KEY(user_id,search),
        recipe_ids BIGINT[] NOT NULL, details JSONB NOT NULL, updated_at TIMESTAMPTZ NOT NULL DEFAULT now())""",
    "ALTER TABLE recipe_orders ADD COLUMN IF NOT EXISTS reasons TEXT[] NOT NULL DEFAULT '{}'",
    """CREATE TABLE IF NOT EXISTS recipe_interactions (
        user_id UUID REFERENCES users(id) ON DELETE CASCADE, recipe_id BIGINT NOT NULL,
        favorited_at TIMESTAMPTZ, last_clicked_at TIMESTAMPTZ, click_count INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY(user_id, recipe_id))""",
    "CREATE INDEX IF NOT EXISTS interactions_favorite_idx ON recipe_interactions(user_id, favorited_at DESC) WHERE favorited_at IS NOT NULL",
]


def favorite_ids(user_id):
    with db_session() as conn, conn.cursor() as cur:
        cur.execute("""
            SELECT recipe_id FROM recipe_interactions WHERE user_id=%s AND favorited_at IS NOT NULL
            ORDER BY favorited_at DESC, recipe_id
        """, (user_id,))
        return [row["recipe_id"] for row in cur.fetchall()]


def record_search_interests(user_id, words):
    """同词短时间重复提交只算一次。变更时仅使此用户的普通推荐快照失效。"""
    if not words:
        return
    with db_session() as conn, conn.transaction():
        written = conn.execute("""
            INSERT INTO recipe_search_interests(user_id,term) SELECT %s, unnest(%s::text[])
            ON CONFLICT(user_id,term) DO UPDATE SET last_seen=now(),
                hits=CASE WHEN recipe_search_interests.last_seen < now() - interval '30 days'
                          THEN 1 ELSE recipe_search_interests.hits+1 END
            WHERE recipe_search_interests.last_seen < now() - interval '30 minutes'
        """, (user_id, words)).rowcount
        if written:
            conn.execute("DELETE FROM recipe_orders WHERE user_id=%s AND NOT search", (user_id,))


def interests(user_id):
    with db_session() as conn, conn.cursor() as cur:
        cur.execute("""
            SELECT recipe_id, favorited_at, click_count,
                   extract(epoch FROM last_clicked_at)::float8 AS clicked
            FROM recipe_interactions WHERE user_id=%s
              AND (favorited_at IS NOT NULL OR last_clicked_at > now() - interval '30 days')
            ORDER BY favorited_at DESC NULLS LAST, recipe_id
        """, (user_id,))
        rows = cur.fetchall()
        cur.execute("""
            SELECT term FROM recipe_search_interests WHERE user_id=%s
            AND (last_seen > now() - interval '1 day' OR (hits >= 3 AND last_seen > now() - interval '30 days'))
            ORDER BY hits DESC,last_seen DESC,term LIMIT 6
        """, (user_id,))
        preferences = [r["term"] for r in cur.fetchall()]
        cur.execute("SELECT extract(epoch FROM now())::float8 AS as_of")
        now = cur.fetchone()["as_of"]
    clicks = [r for r in rows if r["clicked"] and now - r["clicked"] < 30 * 86400]
    return dict(as_of=now, search_preferences=preferences, favorites=[r["recipe_id"] for r in rows if r["favorited_at"]],
                clicks=[r["recipe_id"] for r in clicks],
                click_counts={r["recipe_id"]: r["click_count"] for r in clicks},
                click_times={r["recipe_id"]: r["clicked"] for r in clicks})


def recent_changes(user_id, since):
    # 每个用户与食谱只有一行。换批只检查变化量，不读取全部历史行为。
    with db_session() as conn, conn.cursor() as cur:
        cur.execute("""
            SELECT count(*) FILTER (WHERE last_clicked_at > to_timestamp(%s)) AS clicked,
                   array_agg(recipe_id ORDER BY favorited_at DESC, recipe_id)
                       FILTER (WHERE favorited_at IS NOT NULL) AS favorites
            FROM recipe_interactions WHERE user_id=%s
        """, (since, user_id))
        row = cur.fetchone()
        return row["clicked"], row["favorites"] or []


def interact(user_id, recipe_id, action):
    with db_session() as conn, conn.cursor() as cur:
        if action == "click":
            cur.execute("""
                INSERT INTO recipe_interactions(user_id,recipe_id,click_count,last_clicked_at)
                VALUES (%s,%s,1,now()) ON CONFLICT(user_id,recipe_id) DO UPDATE SET
                click_count=recipe_interactions.click_count+1, last_clicked_at=now()
                WHERE recipe_interactions.last_clicked_at IS NULL
                OR recipe_interactions.last_clicked_at < now() - interval '30 seconds'
            """, (user_id, recipe_id))
        elif action == "favorite":
            cur.execute("""
                INSERT INTO recipe_interactions(user_id,recipe_id,favorited_at) VALUES (%s,%s,now())
                ON CONFLICT(user_id,recipe_id) DO UPDATE SET favorited_at=now()
                WHERE recipe_interactions.favorited_at IS NULL
            """, (user_id, recipe_id))
        elif action == "remove":
            cur.execute("UPDATE recipe_interactions SET favorited_at=NULL WHERE user_id=%s AND recipe_id=%s",
                        (user_id, recipe_id))
        cur.execute("SELECT favorited_at IS NOT NULL AS favorite FROM recipe_interactions WHERE user_id=%s AND recipe_id=%s",
                    (user_id, recipe_id))
        row = cur.fetchone()
        conn.commit()
        return bool(row and row["favorite"])
