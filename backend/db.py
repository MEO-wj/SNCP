from __future__ import annotations

import contextlib

import psycopg
from psycopg.rows import dict_row

from backend.config import Config


cfg = Config()


def get_connection() -> psycopg.Connection:
    if not cfg.database_url:
        raise RuntimeError("DATABASE_URL 未配置，无法连接数据库")
    return psycopg.connect(cfg.database_url, row_factory=dict_row, connect_timeout=5)


@contextlib.contextmanager
def db_session():
    conn = get_connection()
    try:
        yield conn
    finally:
        conn.close()

def init_db() -> None:
    statements = [
        """
        CREATE TABLE IF NOT EXISTS users (
            id UUID PRIMARY KEY,
            phone TEXT NOT NULL UNIQUE,
            display_name TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            password_algo TEXT NOT NULL,
            password_cost INT NOT NULL,
            roles TEXT[] NOT NULL DEFAULT '{}',
            avatar_data TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            last_login_at TIMESTAMPTZ,
            last_seen_at TIMESTAMPTZ
        );
        """,
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS avatar_data TEXT;",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS last_seen_at TIMESTAMPTZ;",
        """
        CREATE TABLE IF NOT EXISTS sessions (
            id UUID PRIMARY KEY,
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            refresh_token_sha TEXT NOT NULL UNIQUE,
            expires_at TIMESTAMPTZ NOT NULL,
            user_agent TEXT,
            ip TEXT,
            revoked_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """,
        "CREATE INDEX IF NOT EXISTS sessions_user_id_idx ON sessions(user_id);",
        """
        CREATE TABLE IF NOT EXISTS health_profiles (
            user_id UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            gender TEXT,
            birth_year INT,
            height_cm NUMERIC,
            weight_kg NUMERIC,
            chronic_conditions TEXT[] NOT NULL DEFAULT '{}',
            allergies TEXT[] NOT NULL DEFAULT '{}',
            taste_preferences TEXT[] NOT NULL DEFAULT '{}',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """,
        "DROP TABLE IF EXISTS nutrition_goals;",
        """
        CREATE TABLE IF NOT EXISTS meals (
            id BIGSERIAL PRIMARY KEY,
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            meal_type TEXT NOT NULL,
            eaten_at TIMESTAMPTZ NOT NULL,
            client_request_id TEXT,
            note TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """,
        "CREATE INDEX IF NOT EXISTS meals_user_time_idx ON meals(user_id, eaten_at DESC);",
        "ALTER TABLE meals ADD COLUMN IF NOT EXISTS client_request_id TEXT;",
        "CREATE UNIQUE INDEX IF NOT EXISTS meals_user_client_request_idx ON meals(user_id, client_request_id);",
        """
        CREATE TABLE IF NOT EXISTS meal_items (
            id BIGSERIAL PRIMARY KEY,
            meal_id BIGINT NOT NULL REFERENCES meals(id) ON DELETE CASCADE,
            food_name TEXT NOT NULL,
            food_category TEXT,
            weight_g NUMERIC,
            source TEXT,
            nutrition JSONB NOT NULL DEFAULT '{}'::jsonb,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """,
        "CREATE INDEX IF NOT EXISTS meal_items_meal_idx ON meal_items(meal_id);",
        """
        CREATE TABLE IF NOT EXISTS recipes (
            id BIGSERIAL PRIMARY KEY,
            name TEXT NOT NULL,
            cuisine TEXT,
            cover_url TEXT,
            source_url TEXT,
            source_provider TEXT,
            source_site_id BIGINT,
            external_id TEXT,
            imported_at TIMESTAMPTZ,
            tags TEXT[] NOT NULL DEFAULT '{}',
            ingredients JSONB NOT NULL DEFAULT '[]'::jsonb,
            steps JSONB NOT NULL DEFAULT '[]'::jsonb,
            nutrition JSONB NOT NULL DEFAULT '{}'::jsonb,
            suitable_for TEXT[] NOT NULL DEFAULT '{}',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """,
        "ALTER TABLE recipes ADD COLUMN IF NOT EXISTS cover_url TEXT;",
        "ALTER TABLE recipes ADD COLUMN IF NOT EXISTS source_url TEXT;",
        "ALTER TABLE recipes ADD COLUMN IF NOT EXISTS source_provider TEXT;",
        "ALTER TABLE recipes ADD COLUMN IF NOT EXISTS source_site_id BIGINT;",
        "ALTER TABLE recipes ADD COLUMN IF NOT EXISTS external_id TEXT;",
        "ALTER TABLE recipes ADD COLUMN IF NOT EXISTS imported_at TIMESTAMPTZ;",
        "CREATE INDEX IF NOT EXISTS recipes_name_idx ON recipes(name);",
        "ALTER TABLE recipes DROP COLUMN IF EXISTS user_id;",
        "DROP INDEX IF EXISTS recipes_user_idx;",
        "CREATE INDEX IF NOT EXISTS recipes_source_site_idx ON recipes(source_site_id);",
        "CREATE UNIQUE INDEX IF NOT EXISTS recipes_source_external_uidx ON recipes(source_site_id, external_id) WHERE source_site_id IS NOT NULL AND external_id IS NOT NULL;",
        """
        CREATE TABLE IF NOT EXISTS recipe_sources (
            id BIGSERIAL PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            base_url TEXT NOT NULL,
            source_type TEXT NOT NULL DEFAULT 'html',
            enabled BOOLEAN NOT NULL DEFAULT true,
            description TEXT NOT NULL DEFAULT '',
            created_by UUID REFERENCES users(id) ON DELETE SET NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CHECK (source_type IN ('themealdb_api', 'html'))
        );
        """,
        "ALTER TABLE recipe_sources DROP CONSTRAINT IF EXISTS recipe_sources_source_type_check",
        """ALTER TABLE recipe_sources ADD CONSTRAINT recipe_sources_source_type_check
           CHECK (source_type IN ('themealdb_api','html','cook1cook'))""",
        """INSERT INTO recipe_sources (name, base_url, source_type, enabled, description)
           VALUES ('Cook1Cook','https://cook1cook.com','cook1cook',false,'煮一煮，手动采集可直接使用，开关只控制自动补库')
           ON CONFLICT (name) DO UPDATE SET source_type='cook1cook',base_url=EXCLUDED.base_url,enabled=false
           WHERE recipe_sources.source_type <> 'cook1cook'""",
        """
        CREATE TABLE IF NOT EXISTS health_rules (
            id BIGSERIAL PRIMARY KEY,
            tag TEXT NOT NULL UNIQUE,
            forbidden_foods TEXT[] NOT NULL DEFAULT '{}',
            tips TEXT[] NOT NULL DEFAULT '{}',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS reminders (
            id BIGSERIAL PRIMARY KEY,
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            reminder_type TEXT NOT NULL,
            time_of_day TEXT NOT NULL,
            repeat_days INT[] NOT NULL DEFAULT '{}',
            enabled BOOLEAN NOT NULL DEFAULT true,
            note TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """,
        "CREATE INDEX IF NOT EXISTS reminders_user_idx ON reminders(user_id);",
        """
        CREATE TABLE IF NOT EXISTS ai_usage_logs (
            id BIGSERIAL PRIMARY KEY,
            user_id UUID REFERENCES users(id) ON DELETE SET NULL,
            endpoint TEXT NOT NULL,
            provider TEXT NOT NULL,
            model_name TEXT NOT NULL,
            model_kind TEXT NOT NULL,
            prompt_tokens INT NOT NULL DEFAULT 0,
            completion_tokens INT NOT NULL DEFAULT 0,
            total_tokens INT NOT NULL DEFAULT 0,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """,
        "CREATE INDEX IF NOT EXISTS ai_usage_logs_user_idx ON ai_usage_logs(user_id, created_at DESC);",
        "CREATE INDEX IF NOT EXISTS ai_usage_logs_kind_idx ON ai_usage_logs(model_kind, created_at DESC);",
        "ALTER TABLE ai_usage_logs ALTER COLUMN user_id DROP NOT NULL;",
        "ALTER TABLE ai_usage_logs ADD COLUMN IF NOT EXISTS channel_id BIGINT;",
        "ALTER TABLE ai_usage_logs ADD COLUMN IF NOT EXISTS deployment_id BIGINT;",
        "ALTER TABLE ai_usage_logs ADD COLUMN IF NOT EXISTS latency_ms INT;",
        "ALTER TABLE ai_usage_logs ADD COLUMN IF NOT EXISTS success BOOLEAN NOT NULL DEFAULT true;",
        "ALTER TABLE ai_usage_logs ADD COLUMN IF NOT EXISTS error_code TEXT;",
        "ALTER TABLE ai_usage_logs ADD COLUMN IF NOT EXISTS request_id TEXT;",
        "CREATE INDEX IF NOT EXISTS ai_usage_logs_channel_idx ON ai_usage_logs(channel_id, created_at DESC);",
        """
        CREATE TABLE IF NOT EXISTS ai_channels (
            id BIGSERIAL PRIMARY KEY,
            name TEXT NOT NULL,
            provider_type TEXT NOT NULL,
            base_url TEXT NOT NULL,
            credential_ciphertext BYTEA,
            credential_nonce BYTEA,
            credential_fingerprint TEXT,
            credential_last4 TEXT,
            enabled BOOLEAN NOT NULL DEFAULT true,
            status TEXT NOT NULL DEFAULT 'untested',
            last_error TEXT,
            last_tested_at TIMESTAMPTZ,
            created_by UUID REFERENCES users(id) ON DELETE SET NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CHECK (provider_type IN ('zhipu', 'minimax', 'deepseek', 'qwen', 'kimi', 'hunyuan', 'bytedance', 'baidu', 'siliconflow', 'openai', 'openai_compatible')),
            CHECK (status IN ('untested', 'healthy', 'degraded', 'disabled'))
        );
        """,
        # 旧库统一渠道迁移：渠道不再区分号池类型，先清理旧约束与旧列，再按名称建立唯一索引。
        "ALTER TABLE ai_channels DROP CONSTRAINT IF EXISTS ai_channels_name_pool_kind_key;",
        "ALTER TABLE ai_channels DROP CONSTRAINT IF EXISTS ai_channels_name_key;",
        "DROP INDEX IF EXISTS ai_channels_name_pool_kind_key;",
        "ALTER TABLE ai_channels DROP CONSTRAINT IF EXISTS ai_channels_pool_kind_check;",
        "ALTER TABLE ai_channels DROP COLUMN IF EXISTS pool_kind;",
        "CREATE UNIQUE INDEX IF NOT EXISTS ai_channels_name_uidx ON ai_channels(name);",
        # 扩展常见模型供应商时同步放宽旧库的 provider_type 约束。
        "ALTER TABLE ai_channels DROP CONSTRAINT IF EXISTS ai_channels_provider_type_check;",
        """
        ALTER TABLE ai_channels
        ADD CONSTRAINT ai_channels_provider_type_check CHECK (
            provider_type IN (
                'zhipu', 'minimax', 'deepseek', 'qwen', 'kimi', 'hunyuan',
                'bytedance', 'baidu', 'siliconflow', 'openai', 'openai_compatible'
            )
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS ai_deployments (
            id BIGSERIAL PRIMARY KEY,
            channel_id BIGINT NOT NULL REFERENCES ai_channels(id) ON DELETE CASCADE,
            upstream_model TEXT NOT NULL,
            display_name TEXT NOT NULL,
            capabilities TEXT[] NOT NULL DEFAULT ARRAY['text']::text[],
            enabled BOOLEAN NOT NULL DEFAULT true,
            priority INT NOT NULL DEFAULT 100,
            weight INT NOT NULL DEFAULT 100,
            timeout_seconds INT NOT NULL DEFAULT 60,
            max_retries INT NOT NULL DEFAULT 1,
            cooldown_seconds INT NOT NULL DEFAULT 60,
            monthly_token_quota BIGINT,
            cooldown_until TIMESTAMPTZ,
            consecutive_failures INT NOT NULL DEFAULT 0,
            last_error TEXT,
            last_success_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ai_deployments_capabilities_check CHECK (
                cardinality(capabilities) > 0
                AND capabilities <@ ARRAY['text', 'vision', 'embedding']::text[]
            ),
            CHECK (weight > 0),
            CHECK (timeout_seconds BETWEEN 3 AND 300),
            CHECK (max_retries BETWEEN 0 AND 5),
            CHECK (cooldown_seconds BETWEEN 5 AND 3600)
        );
        """,
        # 旧库先补齐能力列，再把旧 pool_kind 数据迁入 capabilities，最后清理旧列、约束与索引。
        "ALTER TABLE ai_deployments ADD COLUMN IF NOT EXISTS capabilities TEXT[] NOT NULL DEFAULT ARRAY['text']::text[];",
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_schema = current_schema()
                  AND table_name = 'ai_deployments'
                  AND column_name = 'pool_kind'
            ) THEN
                UPDATE ai_deployments
                SET capabilities = CASE
                    WHEN pool_kind = 'vision' THEN ARRAY['vision']::text[]
                    WHEN pool_kind = 'embedding' THEN ARRAY['embedding']::text[]
                    ELSE ARRAY['text']::text[]
                END;
            END IF;
        END $$;
        """,
        "ALTER TABLE ai_deployments DROP CONSTRAINT IF EXISTS ai_deployments_channel_id_pool_kind_upstream_model_key;",
        "DROP INDEX IF EXISTS ai_deployments_channel_id_pool_kind_upstream_model_key;",
        "ALTER TABLE ai_deployments DROP CONSTRAINT IF EXISTS ai_deployments_pool_kind_check;",
        "DROP INDEX IF EXISTS ai_deployments_pool_idx;",
        "ALTER TABLE ai_deployments DROP COLUMN IF EXISTS pool_kind;",
        "ALTER TABLE ai_deployments DROP CONSTRAINT IF EXISTS ai_deployments_capabilities_check;",
        """
        ALTER TABLE ai_deployments
        ADD CONSTRAINT ai_deployments_capabilities_check CHECK (
            cardinality(capabilities) > 0
            AND capabilities <@ ARRAY['text', 'vision', 'embedding']::text[]
        );
        """,
        "CREATE UNIQUE INDEX IF NOT EXISTS ai_deployments_channel_model_uidx ON ai_deployments(channel_id, upstream_model);",
        "CREATE INDEX IF NOT EXISTS ai_deployments_capabilities_gin_idx ON ai_deployments USING GIN (capabilities);",
        """
        CREATE TABLE IF NOT EXISTS ai_gateway_attempts (
            id BIGSERIAL PRIMARY KEY,
            request_id TEXT NOT NULL,
            channel_id BIGINT REFERENCES ai_channels(id) ON DELETE SET NULL,
            deployment_id BIGINT REFERENCES ai_deployments(id) ON DELETE SET NULL,
            success BOOLEAN NOT NULL,
            status_code INT,
            error_code TEXT,
            latency_ms INT NOT NULL DEFAULT 0,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """,
        "CREATE INDEX IF NOT EXISTS ai_gateway_attempts_time_idx ON ai_gateway_attempts(created_at DESC);",
        """
        CREATE TABLE IF NOT EXISTS admin_audit_logs (
            id BIGSERIAL PRIMARY KEY,
            actor_user_id UUID REFERENCES users(id) ON DELETE SET NULL,
            action TEXT NOT NULL,
            resource_type TEXT NOT NULL,
            resource_id TEXT,
            details JSONB NOT NULL DEFAULT '{}'::jsonb,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """,
        "CREATE INDEX IF NOT EXISTS admin_audit_logs_time_idx ON admin_audit_logs(created_at DESC);",
        """
        CREATE TABLE IF NOT EXISTS app_update_settings (
            singleton_key TEXT PRIMARY KEY,
            latest_version TEXT,
            latest_build INT NOT NULL DEFAULT 0,
            min_supported_build INT NOT NULL DEFAULT 0,
            force_update BOOLEAN NOT NULL DEFAULT false,
            published_at TIMESTAMPTZ,
            release_notes TEXT[] NOT NULL DEFAULT '{}',
            android_apk_url TEXT,
            android_apk_path TEXT,
            android_download_name TEXT,
            ios_url TEXT,
            updated_by UUID REFERENCES users(id) ON DELETE SET NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """,
        "ALTER TABLE app_update_settings ADD COLUMN IF NOT EXISTS latest_version TEXT;",
        "ALTER TABLE app_update_settings ADD COLUMN IF NOT EXISTS latest_build INT NOT NULL DEFAULT 0;",
        "ALTER TABLE app_update_settings ADD COLUMN IF NOT EXISTS min_supported_build INT NOT NULL DEFAULT 0;",
        "ALTER TABLE app_update_settings ADD COLUMN IF NOT EXISTS force_update BOOLEAN NOT NULL DEFAULT false;",
        "ALTER TABLE app_update_settings ADD COLUMN IF NOT EXISTS published_at TIMESTAMPTZ;",
        "ALTER TABLE app_update_settings ADD COLUMN IF NOT EXISTS release_notes TEXT[] NOT NULL DEFAULT '{}';",
        "ALTER TABLE app_update_settings ADD COLUMN IF NOT EXISTS android_apk_url TEXT;",
        "ALTER TABLE app_update_settings ADD COLUMN IF NOT EXISTS android_apk_path TEXT;",
        "ALTER TABLE app_update_settings ADD COLUMN IF NOT EXISTS android_download_name TEXT;",
        "ALTER TABLE app_update_settings ADD COLUMN IF NOT EXISTS ios_url TEXT;",
        "ALTER TABLE app_update_settings ADD COLUMN IF NOT EXISTS updated_by UUID REFERENCES users(id) ON DELETE SET NULL;",
        "ALTER TABLE app_update_settings ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT now();",
        "ALTER TABLE app_update_settings ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT now();",
    ]

    from backend.repository.recommendation_repository import SCHEMA_SQL
    from backend.services.cook1cook_service import SCHEMA_SQL as crawl_schema
    statements.extend(SCHEMA_SQL)
    statements.extend(crawl_schema)
    with get_connection() as conn, conn.cursor() as cur:
        for stmt in statements:
            cur.execute(stmt)
        conn.commit()


__all__ = ["db_session", "get_connection", "init_db"]
