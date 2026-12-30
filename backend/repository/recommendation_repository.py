"""推荐功能的增量建表和用户行为记录。负数 ID 对应内置食谱。"""
from backend.db import db_session

SCHEMA_SQL = [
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


def interests(user_id):
    with db_session() as conn, conn.cursor() as cur:
        cur.execute("""
            SELECT array_agg(recipe_id ORDER BY favorited_at DESC) FILTER (WHERE favorited_at IS NOT NULL) AS favorites,
                array_agg(recipe_id ORDER BY last_clicked_at DESC)
                    FILTER (WHERE last_clicked_at > now() - interval '30 days') AS clicks
            FROM recipe_interactions WHERE user_id=%s
        """, (user_id,))
        return {k: v or [] for k, v in cur.fetchone().items()}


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
