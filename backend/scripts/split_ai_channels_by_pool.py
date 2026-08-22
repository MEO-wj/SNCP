from __future__ import annotations

import json

from backend.config import Config
from backend.db import db_session
from backend.services.ai_credential_service import AiCredentialService


def split_mixed_channels() -> list[dict[str, object]]:
    """把历史双池渠道拆成独立渠道，同时按新渠道 ID 重新加密密钥。"""
    credentials = AiCredentialService(Config().ai_channel_master_key)
    migrated: list[dict[str, object]] = []

    with db_session() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT c.*
            FROM ai_channels c
            WHERE EXISTS (
                SELECT 1 FROM ai_deployments d
                WHERE d.channel_id = c.id AND d.pool_kind <> c.pool_kind
            )
            ORDER BY c.id
            FOR UPDATE
            """
        )
        channels = [dict(row) for row in cur.fetchall()]

        for channel in channels:
            cur.execute(
                """
                SELECT DISTINCT pool_kind
                FROM ai_deployments
                WHERE channel_id = %s AND pool_kind <> %s
                ORDER BY pool_kind
                """,
                (channel["id"], channel["pool_kind"]),
            )
            for row in cur.fetchall():
                target_kind = str(row["pool_kind"])
                cur.execute(
                    "SELECT id FROM ai_channels WHERE name = %s AND pool_kind = %s FOR UPDATE",
                    (channel["name"], target_kind),
                )
                existing = cur.fetchone()
                if existing:
                    target_channel_id = int(existing["id"])
                else:
                    cur.execute(
                        """
                        INSERT INTO ai_channels (
                            name, pool_kind, provider_type, base_url, enabled, status,
                            last_error, last_tested_at, created_by
                        ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                        RETURNING id
                        """,
                        (
                            channel["name"], target_kind, channel["provider_type"], channel["base_url"],
                            channel["enabled"], channel["status"], channel["last_error"],
                            channel["last_tested_at"], channel["created_by"],
                        ),
                    )
                    target_channel_id = int(cur.fetchone()["id"])
                    if channel.get("credential_ciphertext") and channel.get("credential_nonce"):
                        if not credentials.configured:
                            raise RuntimeError("AI_CHANNEL_MASTER_KEY 未配置，无法拆分带密钥的历史渠道")
                        plaintext = credentials.decrypt(
                            int(channel["id"]),
                            str(channel["provider_type"]),
                            bytes(channel["credential_ciphertext"]),
                            bytes(channel["credential_nonce"]),
                        )
                        encrypted = credentials.encrypt(target_channel_id, str(channel["provider_type"]), plaintext)
                        cur.execute(
                            """
                            UPDATE ai_channels
                            SET credential_ciphertext=%s, credential_nonce=%s,
                                credential_fingerprint=%s, credential_last4=%s
                            WHERE id=%s
                            """,
                            (*encrypted, target_channel_id),
                        )

                cur.execute(
                    "SELECT id FROM ai_deployments WHERE channel_id=%s AND pool_kind=%s",
                    (channel["id"], target_kind),
                )
                deployment_ids = [int(item["id"]) for item in cur.fetchall()]
                cur.execute(
                    "UPDATE ai_deployments SET channel_id=%s, updated_at=now() WHERE channel_id=%s AND pool_kind=%s",
                    (target_channel_id, channel["id"], target_kind),
                )
                if deployment_ids:
                    cur.execute(
                        "UPDATE ai_usage_logs SET channel_id=%s WHERE deployment_id = ANY(%s)",
                        (target_channel_id, deployment_ids),
                    )
                    cur.execute(
                        "UPDATE ai_gateway_attempts SET channel_id=%s WHERE deployment_id = ANY(%s)",
                        (target_channel_id, deployment_ids),
                    )
                details = {
                    "source_channel_id": int(channel["id"]),
                    "target_channel_id": target_channel_id,
                    "pool_kind": target_kind,
                    "deployments": len(deployment_ids),
                }
                cur.execute(
                    """
                    INSERT INTO admin_audit_logs (action, resource_type, resource_id, details)
                    VALUES ('ai.channel.split_pool', 'ai_channel', %s, %s::jsonb)
                    """,
                    (str(target_channel_id), json.dumps(details, ensure_ascii=False)),
                )
                migrated.append(details)

        conn.commit()
    return migrated


if __name__ == "__main__":
    print(json.dumps(split_mixed_channels(), ensure_ascii=False))
