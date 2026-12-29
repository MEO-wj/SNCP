from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from psycopg.errors import UniqueViolation

from backend.db import db_session


class AiPoolRepository:
    def list_channels(self) -> list[dict[str, Any]]:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT c.id, c.name, c.provider_type, c.base_url, c.credential_last4,
                       c.enabled, c.status, c.last_error, c.last_tested_at,
                       c.created_at, c.updated_at,
                       COALESCE(jsonb_agg(jsonb_build_object(
                           'id', d.id, 'channel_id', d.channel_id,
                           'upstream_model', d.upstream_model, 'display_name', d.display_name,
                           'capabilities', d.capabilities,
                           'enabled', d.enabled, 'priority', d.priority, 'weight', d.weight,
                           'timeout_seconds', d.timeout_seconds, 'max_retries', d.max_retries,
                           'cooldown_seconds', d.cooldown_seconds,
                           'monthly_token_quota', d.monthly_token_quota,
                           'cooldown_until', d.cooldown_until,
                           'consecutive_failures', d.consecutive_failures,
                           'last_error', d.last_error, 'last_success_at', d.last_success_at
                       ) ORDER BY d.priority, d.id)
                       FILTER (WHERE d.id IS NOT NULL), '[]'::jsonb) AS deployments
                FROM ai_channels c
                LEFT JOIN ai_deployments d ON d.channel_id = c.id
                GROUP BY c.id
                ORDER BY c.created_at, c.id
                """
            )
            return [dict(row) for row in cur.fetchall()]

    def get_channel_secret(self, channel_id: int) -> dict[str, Any] | None:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute("SELECT * FROM ai_channels WHERE id = %s", (channel_id,))
            row = cur.fetchone()
            return dict(row) if row else None

    def create_channel(self, payload: dict[str, Any], actor_user_id: UUID | None) -> dict[str, Any]:
        with db_session() as conn, conn.cursor() as cur:
            try:
                cur.execute(
                    """
                    INSERT INTO ai_channels (name, provider_type, base_url, enabled, created_by)
                    VALUES (%s, %s, %s, %s, %s)
                    RETURNING *
                    """,
                    (
                        payload["name"], payload["provider_type"],
                        payload["base_url"], payload.get("enabled", True), actor_user_id,
                    ),
                )
            except UniqueViolation as exc:
                conn.rollback()
                raise ValueError("同名渠道已存在，请继续配置已有渠道") from exc
            row = dict(cur.fetchone())
            self._audit(
                cur,
                actor_user_id,
                "ai.channel.create",
                "ai_channel",
                row["id"],
                {"name": row["name"], "provider_type": row["provider_type"]},
            )
            conn.commit()
            return row

    def update_channel(
        self,
        channel_id: int,
        payload: dict[str, Any],
        actor_user_id: UUID | None,
        encrypted_credential: tuple[bytes, bytes, str, str] | None = None,
    ) -> bool:
        fields: list[str] = []
        values: list[Any] = []
        for key in ("name", "provider_type", "base_url", "enabled"):
            if key in payload:
                fields.append(f"{key} = %s")
                values.append(payload[key])
        if encrypted_credential:
            ciphertext, nonce, fingerprint, last4 = encrypted_credential
            fields.extend([
                "credential_ciphertext = %s",
                "credential_nonce = %s",
                "credential_fingerprint = %s",
                "credential_last4 = %s",
            ])
            values.extend([ciphertext, nonce, fingerprint, last4])
        if not fields:
            return True
        connection_changed = "base_url" in payload or encrypted_credential is not None
        if payload.get("enabled") is False:
            fields.append("status = 'disabled'")
        elif connection_changed:
            fields.append("status = CASE WHEN enabled THEN 'untested' ELSE status END")
        elif payload.get("enabled") is True:
            fields.append("status = CASE WHEN status = 'disabled' THEN 'untested' ELSE status END")
        if connection_changed or payload.get("enabled") is False:
            fields.append("last_error = NULL")
        if connection_changed:
            fields.append("last_tested_at = NULL")
        values.append(channel_id)
        with db_session() as conn, conn.cursor() as cur:
            try:
                cur.execute(f"UPDATE ai_channels SET {', '.join(fields)}, updated_at = now() WHERE id = %s", values)
            except UniqueViolation as exc:
                conn.rollback()
                raise ValueError("同名渠道已存在") from exc
            updated = cur.rowcount > 0
            if updated:
                self._audit(cur, actor_user_id, "ai.channel.update", "ai_channel", channel_id, {"fields": list(payload)})
                if encrypted_credential:
                    self._audit(
                        cur,
                        actor_user_id,
                        "ai.channel.credential.rotate",
                        "ai_channel",
                        channel_id,
                        {"last4": encrypted_credential[3]},
                    )
            conn.commit()
            return updated

    def delete_channel(self, channel_id: int, actor_user_id: UUID | None) -> dict[str, Any] | None:
        """删除渠道及其部署和加密密钥，历史用量日志保留用于运营统计。"""
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT name, provider_type
                FROM ai_channels
                WHERE id = %s
                FOR UPDATE
                """,
                (channel_id,),
            )
            row = cur.fetchone()
            if not row:
                return None
            deleted = dict(row)
            cur.execute(
                "SELECT COUNT(*)::int AS deployment_count FROM ai_deployments WHERE channel_id = %s",
                (channel_id,),
            )
            deleted["deployment_count"] = cur.fetchone()["deployment_count"]
            cur.execute("DELETE FROM ai_channels WHERE id = %s", (channel_id,))
            self._audit(
                cur,
                actor_user_id,
                "ai.channel.delete",
                "ai_channel",
                channel_id,
                {
                    "name": deleted["name"],
                    "provider_type": deleted["provider_type"],
                    "deployment_count": deleted["deployment_count"],
                },
            )
            conn.commit()
            return deleted

    def save_credential(
        self,
        channel_id: int,
        ciphertext: bytes,
        nonce: bytes,
        fingerprint: str,
        last4: str,
        actor_user_id: UUID | None,
    ) -> bool:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                """
                UPDATE ai_channels
                SET credential_ciphertext = %s, credential_nonce = %s,
                    credential_fingerprint = %s, credential_last4 = %s,
                    status = CASE WHEN enabled THEN 'untested' ELSE status END,
                    last_error = NULL, updated_at = now()
                WHERE id = %s
                """,
                (ciphertext, nonce, fingerprint, last4, channel_id),
            )
            updated = cur.rowcount > 0
            if updated:
                self._audit(cur, actor_user_id, "ai.channel.credential.rotate", "ai_channel", channel_id, {"last4": last4})
            conn.commit()
            return updated

    def replace_channel_deployments(
        self,
        channel_id: int,
        deployments: list[dict[str, Any]],
        actor_user_id: UUID | None,
    ) -> None:
        """按渠道整体替换模型部署：删除未提交部署，插入新部署并更新已有部署。"""
        submitted_ids = [int(item["id"]) for item in deployments if item.get("id")]
        with db_session() as conn, conn.cursor() as cur:
            if submitted_ids:
                cur.execute(
                    "DELETE FROM ai_deployments WHERE channel_id = %s AND NOT (id = ANY(%s))",
                    (channel_id, submitted_ids),
                )
            else:
                cur.execute("DELETE FROM ai_deployments WHERE channel_id = %s", (channel_id,))
            for item in deployments:
                values = (
                    channel_id,
                    item["upstream_model"],
                    item.get("display_name") or item["upstream_model"],
                    list(item.get("capabilities") or []),
                    bool(item.get("enabled", True)),
                    int(item.get("priority", 100)),
                    int(item.get("weight", 100)),
                    int(item.get("timeout_seconds", 60)),
                    int(item.get("max_retries", 1)),
                    int(item.get("cooldown_seconds", 60)),
                    item.get("monthly_token_quota"),
                )
                if item.get("id"):
                    cur.execute(
                        """
                        UPDATE ai_deployments SET upstream_model=%s, display_name=%s,
                            capabilities=%s, enabled=%s, priority=%s, weight=%s, timeout_seconds=%s,
                            max_retries=%s, cooldown_seconds=%s, monthly_token_quota=%s, updated_at=now()
                        WHERE id=%s AND channel_id=%s
                        """,
                        (*values[1:], int(item["id"]), channel_id),
                    )
                    if cur.rowcount == 0:
                        conn.rollback()
                        raise ValueError("部署不存在或不属于当前渠道")
                else:
                    cur.execute(
                        """
                        INSERT INTO ai_deployments (
                            channel_id, upstream_model, display_name, capabilities, enabled, priority,
                            weight, timeout_seconds, max_retries, cooldown_seconds, monthly_token_quota
                        ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                        ON CONFLICT (channel_id, upstream_model) DO UPDATE SET
                            display_name=EXCLUDED.display_name, capabilities=EXCLUDED.capabilities,
                            enabled=EXCLUDED.enabled, priority=EXCLUDED.priority, weight=EXCLUDED.weight,
                            timeout_seconds=EXCLUDED.timeout_seconds, max_retries=EXCLUDED.max_retries,
                            cooldown_seconds=EXCLUDED.cooldown_seconds,
                            monthly_token_quota=EXCLUDED.monthly_token_quota, updated_at=now()
                        """,
                        values,
                    )
            self._audit(
                cur,
                actor_user_id,
                "ai.channel.deployments.replace",
                "ai_channel",
                channel_id,
                {
                    "deployments": len(deployments),
                    "capabilities": [
                        {
                            "upstream_model": item["upstream_model"],
                            "capabilities": list(item.get("capabilities") or []),
                        }
                        for item in deployments
                    ],
                },
            )
            conn.commit()

    def get_candidates(self, capability: str) -> list[dict[str, Any]]:
        usage_kind = "image" if capability == "vision" else "text"
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT d.*, c.name AS channel_name, c.provider_type, c.base_url,
                       c.credential_ciphertext, c.credential_nonce,
                       COALESCE(u.tokens_used, 0) AS month_tokens_used
                FROM ai_deployments d
                JOIN ai_channels c ON c.id = d.channel_id
                LEFT JOIN LATERAL (
                    SELECT SUM(total_tokens)::bigint AS tokens_used
                    FROM ai_usage_logs l
                    WHERE l.deployment_id = d.id AND l.model_kind = %s
                      AND l.created_at >= date_trunc('month', now())
                ) u ON true
                WHERE d.capabilities @> ARRAY[%s]::text[] AND d.enabled AND c.enabled
                  AND (d.cooldown_until IS NULL OR d.cooldown_until <= now())
                  AND (d.monthly_token_quota IS NULL OR COALESCE(u.tokens_used, 0) < d.monthly_token_quota)
                  AND c.credential_ciphertext IS NOT NULL AND c.credential_nonce IS NOT NULL
                ORDER BY d.priority, d.id
                """,
                (usage_kind, capability),
            )
            return [dict(row) for row in cur.fetchall()]

    def get_test_candidates(self, channel_id: int) -> list[dict[str, Any]]:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT d.*, c.name AS channel_name, c.provider_type, c.base_url,
                       c.credential_ciphertext, c.credential_nonce
                FROM ai_deployments d JOIN ai_channels c ON c.id = d.channel_id
                WHERE c.id = %s AND d.enabled
                  AND c.credential_ciphertext IS NOT NULL AND c.credential_nonce IS NOT NULL
                ORDER BY d.priority, d.id
                """,
                (channel_id,),
            )
            return [dict(row) for row in cur.fetchall()]

    def mark_attempt(
        self, request_id: str, deployment_id: int, channel_id: int, *, success: bool,
        latency_ms: int, status_code: int | None = None, error_code: str | None = None,
    ) -> None:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO ai_gateway_attempts (request_id, channel_id, deployment_id, success, status_code, error_code, latency_ms) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                (request_id, channel_id, deployment_id, success, status_code, error_code, max(latency_ms, 0)),
            )
            if success:
                cur.execute("UPDATE ai_deployments SET consecutive_failures=0, cooldown_until=NULL, last_error=NULL, last_success_at=now(), updated_at=now() WHERE id=%s", (deployment_id,))
                cur.execute("UPDATE ai_channels SET status='healthy', last_error=NULL, last_tested_at=now(), updated_at=now() WHERE id=%s", (channel_id,))
            else:
                cur.execute(
                    """
                    UPDATE ai_deployments SET consecutive_failures=consecutive_failures+1,
                        cooldown_until=now() + make_interval(secs => cooldown_seconds),
                        last_error=%s, updated_at=now() WHERE id=%s
                    """,
                    (error_code, deployment_id),
                )
                cur.execute("UPDATE ai_channels SET status='degraded', last_error=%s, last_tested_at=now(), updated_at=now() WHERE id=%s", (error_code, channel_id))
            conn.commit()

    def set_channel_test_result(self, channel_id: int, *, healthy: bool, error: str | None = None) -> None:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                """
                UPDATE ai_channels
                SET status = %s, last_error = %s, last_tested_at = now(), updated_at = now()
                WHERE id = %s
                """,
                ("healthy" if healthy else "degraded", None if healthy else error, channel_id),
            )
            conn.commit()

    def get_usage(self, days: int) -> dict[str, Any]:
        safe_days = max(1, min(int(days), 90))
        capability_order = {"text": 0, "vision": 1, "embedding": 2}
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT c.id AS channel_id, c.name AS channel_name, c.provider_type,
                       COUNT(l.id)::int AS calls, COALESCE(SUM(l.total_tokens), 0)::bigint AS total_tokens,
                       COALESCE(SUM(l.prompt_tokens), 0)::bigint AS prompt_tokens,
                       COALESCE(SUM(l.completion_tokens), 0)::bigint AS completion_tokens,
                       COALESCE(AVG(l.latency_ms), 0)::int AS average_latency_ms
                FROM ai_channels c LEFT JOIN ai_usage_logs l ON l.channel_id = c.id
                  AND l.created_at >= now() - make_interval(days => %s)
                GROUP BY c.id ORDER BY total_tokens DESC, c.id
                """,
                (safe_days,),
            )
            channels = [dict(row) for row in cur.fetchall()]
            # 汇总每个渠道下实际被调用的模型，用于展示模型名称、能力标签和模型图标。
            cur.execute(
                """
                SELECT l.channel_id, l.model_name, l.model_kind,
                       COUNT(*)::int AS calls, COALESCE(SUM(l.total_tokens), 0)::bigint AS total_tokens,
                       COALESCE(AVG(l.latency_ms), 0)::int AS average_latency_ms
                FROM ai_usage_logs l
                WHERE l.channel_id IS NOT NULL
                  AND l.created_at >= now() - make_interval(days => %s)
                GROUP BY l.channel_id, l.model_name, l.model_kind
                ORDER BY l.channel_id, total_tokens DESC, l.model_name
                """,
                (safe_days,),
            )
            model_rows = [dict(row) for row in cur.fetchall()]
            cur.execute("SELECT channel_id, upstream_model, capabilities FROM ai_deployments")
            deployment_capabilities = {
                (int(row["channel_id"]), str(row["upstream_model"])): list(row.get("capabilities") or [])
                for row in cur.fetchall()
            }
            cur.execute("SELECT COUNT(*)::int AS attempts, COUNT(*) FILTER (WHERE success)::int AS successes FROM ai_gateway_attempts WHERE created_at >= now() - make_interval(days => %s)", (safe_days,))
            attempts = dict(cur.fetchone())
        models_by_channel: dict[int, dict[str, dict[str, Any]]] = {}
        for row in model_rows:
            channel_id = int(row["channel_id"])
            model_name = str(row.get("model_name") or "未知模型")
            entry = models_by_channel.setdefault(channel_id, {}).setdefault(
                model_name,
                {
                    "model_name": model_name,
                    "capabilities": set(),
                    "calls": 0,
                    "total_tokens": 0,
                    "latency_weighted_ms": 0,
                },
            )
            entry["calls"] += int(row.get("calls") or 0)
            entry["total_tokens"] += int(row.get("total_tokens") or 0)
            entry["latency_weighted_ms"] += int(row.get("average_latency_ms") or 0) * int(row.get("calls") or 0)
            model_kind = str(row.get("model_kind") or "").strip().lower()
            configured = deployment_capabilities.get((channel_id, model_name)) or []
            if configured:
                entry["capabilities"].update(configured)
            elif model_kind == "image":
                entry["capabilities"].add("vision")
            elif model_kind in {"text", "image"}:
                entry["capabilities"].add("text")
            elif model_kind:
                entry["capabilities"].add(model_kind)
        for channel in channels:
            channel_id = int(channel["channel_id"])
            models = []
            for entry in models_by_channel.get(channel_id, {}).values():
                calls = max(int(entry["calls"]), 1)
                models.append(
                    {
                        "model_name": entry["model_name"],
                        "capabilities": sorted(entry["capabilities"], key=lambda item: capability_order.get(item, 99)),
                        "calls": int(entry["calls"]),
                        "total_tokens": int(entry["total_tokens"]),
                        "average_latency_ms": round(entry["latency_weighted_ms"] / calls),
                    }
                )
            channel["models"] = sorted(models, key=lambda item: (-item["total_tokens"], item["model_name"]))
        total_attempts = attempts["attempts"] or 0
        return {"days": safe_days, "channels": channels, "attempts": total_attempts, "success_rate": round((attempts["successes"] or 0) / total_attempts * 100, 1) if total_attempts else 0}

    @staticmethod
    def _audit(cur, actor_user_id: UUID | None, action: str, resource_type: str, resource_id: Any, details: dict[str, Any]) -> None:
        cur.execute(
            "INSERT INTO admin_audit_logs (actor_user_id, action, resource_type, resource_id, details) VALUES (%s,%s,%s,%s,%s::jsonb)",
            (actor_user_id, action, resource_type, str(resource_id), json.dumps(details, ensure_ascii=False)),
        )


__all__ = ["AiPoolRepository"]
