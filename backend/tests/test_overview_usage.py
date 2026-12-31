from __future__ import annotations

from datetime import datetime, time, timezone
from unittest.mock import MagicMock, patch

from backend.repository.admin_dashboard_repository import AdminDashboardRepository


class _FakeCursor:
    """按 SQL 标记返回预置结果，用来隔离总览聚合的数据库访问。"""

    def __init__(self, responses: list[tuple[str, dict]]) -> None:
        self._responses = responses
        self._result: dict = {}
        self.executed: list[str] = []

    def execute(self, sql: str, params=None) -> None:
        normalized = " ".join(sql.split())
        self.executed.append(normalized)
        for marker, result in self._responses:
            if marker in normalized:
                self._result = result
                return
        raise AssertionError(f"未覆盖的 SQL: {normalized[:80]}")

    def fetchall(self):
        return self._result.get("fetchall", [])

    def fetchone(self):
        if "fetchone" in self._result:
            return self._result["fetchone"]
        rows = self._result.get("fetchall", [])
        return rows[0] if rows else None


def _patch_session(cursor: _FakeCursor):
    connection = MagicMock()
    connection.cursor.return_value.__enter__.return_value = cursor
    session = MagicMock()
    session.__enter__.return_value = connection
    return patch("backend.repository.admin_dashboard_repository.db_session", return_value=session)


def _token_row(kind: str, *, used_total: int, used_today: int, call_total: int, call_today: int) -> dict:
    return {
        "model_kind": kind,
        "used_total": used_total,
        "used_today": used_today,
        "call_total": call_total,
        "call_today": call_today,
    }


def _snapshot_responses() -> list[tuple[str, dict]]:
    today = datetime.now(timezone.utc).date()
    return [
        (
            "GROUP BY model_kind, model_name, provider",
            {
                "fetchall": [
                    {
                        "model_kind": "text",
                        "model_name": "deepseek-chat",
                        "provider": "deepseek",
                        "prompt_tokens": 90,
                        "completion_tokens": 10,
                        "token_total": 100,
                        "call_total": 2,
                    },
                    {
                        "model_kind": "image",
                        "model_name": "glm-4.6v",
                        "provider": "bigmodel",
                        "prompt_tokens": 120,
                        "completion_tokens": 30,
                        "token_total": 150,
                        "call_total": 3,
                    },
                    {
                        "model_kind": "embedding",
                        "model_name": "text-embedding-3-small",
                        "provider": "openai",
                        "prompt_tokens": 0,
                        "completion_tokens": 0,
                        "token_total": 640,
                        "call_total": 5,
                    },
                    {
                        "model_kind": "audio",
                        "model_name": "whisper-1",
                        "provider": "openai",
                        "prompt_tokens": 0,
                        "completion_tokens": 0,
                        "token_total": 12,
                        "call_total": 1,
                    },
                ]
            },
        ),
        (
            "GROUP BY model_kind",
            {
                "fetchall": [
                    _token_row("text", used_total=3210, used_today=210, call_total=12, call_today=2),
                    _token_row("image", used_total=1500, used_today=150, call_total=6, call_today=1),
                    _token_row("embedding", used_total=640, used_today=64, call_total=5, call_today=1),
                ]
            },
        ),
        (
            "FROM ai_deployments",
            {
                "fetchall": [
                    {
                        "capabilities": ["text"], "upstream_model": "deepseek-chat",
                        "display_name": "DeepSeek", "priority": 10, "weight": 100,
                        "cooldown_until": None, "channel_id": 1, "channel_name": "主渠道",
                        "provider_type": "deepseek", "channel_status": "healthy",
                    },
                    {
                        "capabilities": ["vision"], "upstream_model": "glm-4.6v",
                        "display_name": "GLM-4.6V", "priority": 20, "weight": 80,
                        "cooldown_until": None, "channel_id": 2, "channel_name": "视觉渠道",
                        "provider_type": "zhipu", "channel_status": "healthy",
                    },
                    {
                        "capabilities": ["embedding"], "upstream_model": "text-embedding-3-small",
                        "display_name": "Embedding", "priority": 30, "weight": 90,
                        "cooldown_until": None, "channel_id": 3, "channel_name": "向量渠道",
                        "provider_type": "openai", "channel_status": "healthy",
                    },
                ]
            },
        ),
        ("COUNT(*) AS total FROM users", {"fetchone": {"total": 4}}),
        ("AS active_users", {"fetchone": {"total": 2}}),
        ("SELECT COUNT(*) AS total FROM ai_usage_logs", {"fetchone": {"total": 9}}),
        (
            "ORDER BY created_at ASC",
            {
                "fetchall": [
                    {
                        "created_at": datetime.combine(today, time(1, 0), tzinfo=timezone.utc),
                        "model_kind": "embedding",
                        "model_name": "text-embedding-3-small",
                        "provider": "openai",
                        "total_tokens": 640,
                    },
                    {
                        "created_at": datetime.combine(today, time(2, 0), tzinfo=timezone.utc),
                        "model_kind": "text",
                        "model_name": "deepseek-chat",
                        "provider": "deepseek",
                        "total_tokens": 100,
                    },
                ]
            },
        ),
        ("ORDER BY CASE", {"fetchall": []}),
    ]


def test_normalize_model_kind_supports_embedding() -> None:
    repository = AdminDashboardRepository()

    assert repository._normalize_model_kind("embedding") == "embedding"
    assert repository._normalize_model_kind(" Embedding ") == "embedding"
    assert repository._normalize_model_kind("text") == "text"
    assert repository._normalize_model_kind("vision") == "image"
    assert repository._normalize_model_kind("audio") == ""


def test_token_usage_initializes_and_fills_embedding_bucket() -> None:
    cursor = _FakeCursor(
        [
            (
                "GROUP BY model_kind",
                {
                    "fetchall": [
                        _token_row("text", used_total=3210, used_today=210, call_total=12, call_today=2),
                        _token_row("image", used_total=1500, used_today=150, call_total=6, call_today=1),
                        _token_row("embedding", used_total=640, used_today=64, call_total=5, call_today=1),
                    ]
                },
            )
        ]
    )

    with _patch_session(cursor):
        usage = AdminDashboardRepository()._get_token_usage(datetime.now(timezone.utc))

    assert set(usage) == {"text", "image", "embedding"}
    assert usage["text"] == {
        "used_total": 3210,
        "used_today": 210,
        "call_total": 12,
        "call_today": 2,
    }
    assert usage["image"] == {
        "used_total": 1500,
        "used_today": 150,
        "call_total": 6,
        "call_today": 1,
    }
    assert usage["embedding"] == {
        "used_total": 640,
        "used_today": 64,
        "call_total": 5,
        "call_today": 1,
    }


def test_token_usage_keeps_empty_embedding_bucket_when_no_logs() -> None:
    cursor = _FakeCursor([("GROUP BY model_kind", {"fetchall": []})])

    with _patch_session(cursor):
        usage = AdminDashboardRepository()._get_token_usage(datetime.now(timezone.utc))

    assert usage["embedding"] == {
        "used_total": 0,
        "used_today": 0,
        "call_total": 0,
        "call_today": 0,
    }


def test_model_usage_returns_text_image_and_embedding_buckets() -> None:
    cursor = _FakeCursor(_snapshot_responses())

    with _patch_session(cursor):
        usage = AdminDashboardRepository()._get_model_usage()

    assert set(usage) == {"text", "image", "embedding"}
    assert usage["text"][0]["model_key"] == "text:deepseek:deepseek-chat"
    assert usage["image"][0]["provider"] == "zhipu"
    assert usage["embedding"] == [
        {
            "model_key": "embedding:openai:text-embedding-3-small",
            "model_name": "text-embedding-3-small",
            "provider": "openai",
            "model_kind": "embedding",
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "token_total": 640,
            "call_total": 5,
        }
    ]


def test_route_models_include_embedding_deployments() -> None:
    cursor = _FakeCursor(_snapshot_responses())

    with _patch_session(cursor):
        routes = AdminDashboardRepository()._get_route_models()

    assert set(routes) == {"text", "image", "embedding"}
    assert [item["upstream_model"] for item in routes["text"]] == ["deepseek-chat"]
    assert [item["upstream_model"] for item in routes["image"]] == ["glm-4.6v"]
    assert [item["upstream_model"] for item in routes["embedding"]] == ["text-embedding-3-small"]
    assert routes["embedding"][0]["channel_id"] == 3
    assert routes["embedding"][0]["provider_type"] == "openai"


def test_dashboard_snapshot_outputs_three_token_buckets_with_embedding_usage() -> None:
    cursor = _FakeCursor(_snapshot_responses())

    with _patch_session(cursor):
        snapshot = AdminDashboardRepository().get_dashboard_snapshot(days=1)

    tokens = snapshot["tokens"]
    assert list(tokens) == ["text", "image", "embedding"]
    expected_keys = {
        "used_total",
        "used_today",
        "call_total",
        "call_today",
        "primary_model",
        "routing_models",
        "models",
    }
    for kind in ("text", "image", "embedding"):
        assert set(tokens[kind]) == expected_keys

    assert tokens["text"]["used_total"] == 3210
    assert tokens["text"]["primary_model"] == "deepseek-chat"
    assert tokens["image"]["primary_model"] == "glm-4.6v"
    assert tokens["embedding"]["used_total"] == 640
    assert tokens["embedding"]["used_today"] == 64
    assert tokens["embedding"]["call_total"] == 5
    assert tokens["embedding"]["call_today"] == 1
    assert tokens["embedding"]["primary_model"] == "text-embedding-3-small"
    assert [item["upstream_model"] for item in tokens["embedding"]["routing_models"]] == [
        "text-embedding-3-small"
    ]
    assert tokens["embedding"]["models"][0]["token_total"] == 640

    # 趋势数据沿用 _normalize_model_kind，embedding 调用同样进入每日聚合。
    daily_models = snapshot["daily_model_usage"][0]["models"]
    embedding_points = [item for item in daily_models if item["model_kind"] == "embedding"]
    assert embedding_points == [
        {
            "model_key": "embedding:openai:text-embedding-3-small",
            "model_name": "text-embedding-3-small",
            "provider": "openai",
            "model_kind": "embedding",
            "call_count": 1,
            "token_total": 640,
        }
    ]
    text_points = [item for item in daily_models if item["model_kind"] == "text"]
    assert text_points[0]["token_total"] == 100
