from __future__ import annotations

import base64
import secrets
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, Mock, patch

import pytest
import requests
from psycopg.errors import UniqueViolation

from backend.config import Config
from backend.repository.admin_dashboard_repository import AdminDashboardRepository
from backend.repository.ai_pool_repository import AiPoolRepository
from backend.services.ai_channel_service import AiChannelService
from backend.services.ai_credential_service import AiCredentialService
from backend.services.ai_gateway_service import AiGatewayService, AiPoolUnavailableError, VISION_TEST_IMAGE_DATA_URL


def test_credential_roundtrip_and_aad_isolation() -> None:
    master_key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
    service = AiCredentialService(master_key)
    ciphertext, nonce, fingerprint, last4 = service.encrypt(7, "deepseek", "sk-test-secret")

    assert service.decrypt(7, "deepseek", ciphertext, nonce) == "sk-test-secret"
    assert fingerprint
    assert last4 == "cret"
    assert service.mask(last4) == "••••••••cret"
    with pytest.raises(Exception):
        service.decrypt(8, "deepseek", ciphertext, nonce)


def test_weighted_router_falls_back_after_retryable_failure() -> None:
    master_key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
    credentials = AiCredentialService(master_key)
    ciphertext, nonce, _, _ = credentials.encrypt(1, "deepseek", "sk-one")
    ciphertext2, nonce2, _, _ = credentials.encrypt(2, "openai", "sk-two")
    candidates = [
        {
            "id": 11, "channel_id": 1, "channel_name": "主渠道", "provider_type": "deepseek",
            "base_url": "https://api.deepseek.com", "credential_ciphertext": ciphertext,
            "credential_nonce": nonce, "pool_kind": "text", "upstream_model": "deepseek-chat",
            "priority": 1, "weight": 100, "timeout_seconds": 10, "max_retries": 0,
        },
        {
            "id": 22, "channel_id": 2, "channel_name": "备用渠道", "provider_type": "openai",
            "base_url": "https://api.openai.com/v1", "credential_ciphertext": ciphertext2,
            "credential_nonce": nonce2, "pool_kind": "text", "upstream_model": "gpt-4.1-mini",
            "priority": 2, "weight": 100, "timeout_seconds": 10, "max_retries": 0,
        },
    ]
    repository = Mock()
    repository.get_candidates.return_value = candidates
    gateway = AiGatewayService(Config(), repository, credentials)

    failed_response = Mock(status_code=429, text='{"error":"rate limit"}')
    failed_response.json.return_value = {"error": "rate limit"}
    success_response = Mock(status_code=200)
    success_response.json.return_value = {
        "model": "gpt-4.1-mini",
        "choices": [{"message": {"content": '{"ok":true}'}}],
        "usage": {"prompt_tokens": 4, "completion_tokens": 2, "total_tokens": 6},
    }

    with patch("backend.services.ai_gateway_service.requests.post", side_effect=[failed_response, success_response]):
        result = gateway.complete_json([{"role": "user", "content": "test"}], pool_kind="text", max_tokens=20)

    assert result["ok"] is True
    assert result["_meta_ai"]["channel_id"] == 2
    assert repository.mark_attempt.call_count == 2


def test_router_does_not_fallback_on_invalid_request() -> None:
    master_key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
    credentials = AiCredentialService(master_key)
    ciphertext, nonce, _, _ = credentials.encrypt(1, "openai", "sk-one")
    repository = Mock()
    repository.get_candidates.return_value = [{
        "id": 1, "channel_id": 1, "channel_name": "渠道", "provider_type": "openai",
        "base_url": "https://api.openai.com/v1", "credential_ciphertext": ciphertext,
        "credential_nonce": nonce, "pool_kind": "text", "upstream_model": "bad-model",
        "priority": 1, "weight": 1, "timeout_seconds": 10, "max_retries": 2,
    }]
    gateway = AiGatewayService(Config(), repository, credentials)
    response = Mock(status_code=400, text='{"error":"invalid model"}')
    response.json.return_value = {"error": "invalid model"}

    with patch("backend.services.ai_gateway_service.requests.post", return_value=response) as post:
        with pytest.raises(RuntimeError):
            gateway.complete_json([{"role": "user", "content": "test"}], pool_kind="text", max_tokens=20)

    assert post.call_count == 1


def test_empty_pool_has_clear_error() -> None:
    repository = Mock()
    repository.get_candidates.return_value = []
    gateway = AiGatewayService(Config(), repository, Mock())
    with pytest.raises(AiPoolUnavailableError, match="没有可用部署"):
        gateway.complete_json([], pool_kind="vision", max_tokens=20)


def test_vision_channel_probe_uses_supported_jpeg_message_format() -> None:
    gateway = AiGatewayService(Config(), Mock(), Mock())
    response = {
        "model": "glm-4.6v-flash",
        "choices": [{"message": {"content": '{"ok":true}'}}],
    }
    gateway._request = Mock(return_value=(response, 200))

    result = gateway.test_deployment({"upstream_model": "glm-4.6v-flash"}, "vision")

    messages = gateway._request.call_args.args[1]
    content = messages[0]["content"]
    assert result["ok"] is True
    assert content[0] == {"type": "text", "text": '仅返回 JSON：{"ok":true}'}
    assert content[1]["type"] == "image_url"
    assert content[1]["image_url"]["url"] == VISION_TEST_IMAGE_DATA_URL
    assert VISION_TEST_IMAGE_DATA_URL.startswith("data:image/jpeg;base64,/9j/")


def test_model_discovery_uses_compatible_endpoint_and_deduplicates() -> None:
    master_key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
    credentials = AiCredentialService(master_key)
    ciphertext, nonce, _, _ = credentials.encrypt(3, "openai_compatible", "sk-discovery")
    gateway = AiGatewayService(Config(), Mock(), credentials)
    response = Mock(status_code=200)
    response.json.return_value = {
        "data": [
            {"id": "model-b", "owned_by": "vendor"},
            {"id": "model-a"},
            {"id": "model-b", "owned_by": "vendor"},
        ]
    }
    channel = {
        "id": 3,
        "provider_type": "openai_compatible",
        "base_url": "https://newapi.example/v1/chat/completions",
        "credential_ciphertext": ciphertext,
        "credential_nonce": nonce,
    }

    with patch("backend.services.ai_gateway_service.requests.get", return_value=response) as get:
        models = gateway.discover_models(channel)

    assert models == [
        {"id": "model-a", "owned_by": ""},
        {"id": "model-b", "owned_by": "vendor"},
    ]
    assert get.call_args.args[0] == "https://newapi.example/v1/models"
    assert get.call_args.kwargs["headers"]["Authorization"] == "Bearer sk-discovery"


def test_zhipu_catalog_keeps_vision_models_available_when_discovery_fails() -> None:
    repository = Mock()
    repository.get_channel_secret.return_value = {
        "id": 9,
        "name": "智谱渠道",
        "provider_type": "zhipu",
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "credential_ciphertext": b"ciphertext",
        "credential_nonce": b"nonce",
    }
    service = AiChannelService(Config(), repository)

    with patch(
        "backend.services.ai_channel_service.AiGatewayService.discover_models",
        side_effect=requests.ConnectionError("上游不可达"),
    ):
        result = service.discover_models(9)

    models = {item["id"]: item for item in result["models"]}
    assert models["glm-4.6v"]["capabilities"] == ["vision"]
    assert models["glm-4.6v"]["source"] == "catalog"
    assert result["warning"]


def test_batch_test_only_uses_selected_pool_kind() -> None:
    repository = Mock()
    service = AiChannelService(Config(), repository)
    service.overview = Mock(return_value={
        "channels": [{
            "id": 5,
            "name": "双模渠道",
            "enabled": True,
            "has_credential": True,
            "deployments": [
                {"id": 51, "enabled": True, "pool_kind": "text", "upstream_model": "glm-4.7"},
                {"id": 52, "enabled": True, "pool_kind": "vision", "upstream_model": "glm-4.6v"},
            ],
        }]
    })
    service.test_channel = Mock(return_value={"latency_ms": 18, "status_code": 200})

    result = service.test_all_channels("vision")

    service.test_channel.assert_called_once_with(5, 52)
    assert result["summary"] == {"channels": 1, "deployments": 1, "passed": 1, "failed": 0}


def test_delete_channel_removes_entire_channel_configuration() -> None:
    repository = Mock()
    repository.delete_channel.return_value = {
        "name": "智谱主渠道",
        "provider_type": "zhipu",
        "deployment_count": 2,
    }
    service = AiChannelService(Config(), repository)

    deleted = service.delete_channel(7, None)

    repository.delete_channel.assert_called_once_with(7, None)
    assert deleted["deployment_count"] == 2


def test_create_channel_requires_and_persists_pool_kind() -> None:
    repository = Mock()
    repository.create_channel.return_value = {
        "id": 8,
        "name": "视觉渠道",
        "pool_kind": "vision",
        "provider_type": "openai_compatible",
        "base_url": "https://gateway.example/v1",
    }
    service = AiChannelService(Config(), repository)

    with pytest.raises(ValueError, match="必须指定"):
        service.create_channel(
            {
                "name": "缺少类型",
                "provider_type": "openai_compatible",
                "base_url": "https://gateway.example/v1",
            },
            None,
        )

    service.create_channel(
        {
            "name": "视觉渠道",
            "pool_kind": "vision",
            "provider_type": "openai_compatible",
            "base_url": "https://gateway.example/v1",
        },
        None,
    )
    assert repository.create_channel.call_args.args[0]["pool_kind"] == "vision"


def test_update_channel_saves_connection_and_rotates_credential_together() -> None:
    master_key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
    repository = Mock()
    repository.get_channel_secret.return_value = {
        "id": 7,
        "provider_type": "openai_compatible",
        "credential_ciphertext": b"old",
    }
    repository.update_channel.return_value = True
    service = AiChannelService(Config(), repository)
    service.credentials = AiCredentialService(master_key)

    service.update_channel(
        7,
        {
            "name": "新渠道名称",
            "base_url": "https://gateway.example/v1/",
            "credential": "sk-new-secret",
        },
        None,
    )

    args = repository.update_channel.call_args
    assert args.args[:3] == (
        7,
        {"name": "新渠道名称", "base_url": "https://gateway.example/v1"},
        None,
    )
    encrypted = args.kwargs["encrypted_credential"]
    assert encrypted[3] == "cret"
    assert "sk-new-secret" not in repr(args)


def test_update_channel_keeps_existing_credential_when_key_is_blank() -> None:
    repository = Mock()
    repository.get_channel_secret.return_value = {
        "id": 7,
        "provider_type": "openai_compatible",
        "credential_ciphertext": b"old",
    }
    repository.update_channel.return_value = True
    service = AiChannelService(Config(), repository)

    service.update_channel(7, {"name": "仅改名称", "credential": "  "}, None)

    assert repository.update_channel.call_args.kwargs["encrypted_credential"] is None


def test_repository_resets_health_when_connection_changes() -> None:
    cursor = MagicMock()
    cursor.rowcount = 1
    connection = MagicMock()
    connection.cursor.return_value.__enter__.return_value = cursor
    session = MagicMock()
    session.__enter__.return_value = connection

    with patch("backend.repository.ai_pool_repository.db_session", return_value=session):
        updated = AiPoolRepository().update_channel(
            7,
            {"name": "新名称", "base_url": "https://gateway.example/v1"},
            None,
            encrypted_credential=(b"cipher", b"nonce", "fingerprint", "last"),
        )

    sql = cursor.execute.call_args_list[0].args[0]
    params = cursor.execute.call_args_list[0].args[1]
    assert updated is True
    assert "credential_ciphertext = %s" in sql
    assert "status = CASE WHEN enabled THEN 'untested' ELSE status END" in sql
    assert "last_tested_at = NULL" in sql
    assert "sk-" not in repr(params)


def test_repository_returns_readable_error_for_duplicate_channel_name() -> None:
    cursor = MagicMock()
    cursor.execute.side_effect = UniqueViolation("duplicate channel name")
    connection = MagicMock()
    connection.cursor.return_value.__enter__.return_value = cursor
    session = MagicMock()
    session.__enter__.return_value = connection

    with patch("backend.repository.ai_pool_repository.db_session", return_value=session):
        with pytest.raises(ValueError, match="同名渠道"):
            AiPoolRepository().create_channel(
                {
                    "name": "Handy_Deepseek",
                    "pool_kind": "text",
                    "provider_type": "openai_compatible",
                    "base_url": "https://api.example.com",
                },
                None,
            )

    connection.rollback.assert_called_once()


def test_dashboard_route_models_follow_enabled_pool_configuration() -> None:
    cursor = MagicMock()
    cursor.fetchall.return_value = [
        {
            "pool_kind": "text", "upstream_model": "deepseek-v4-flash", "display_name": "DeepSeek V4 Flash",
            "priority": 10, "weight": 100, "cooldown_until": None, "channel_id": 2,
            "channel_name": "DeepSeek 主渠道", "provider_type": "deepseek", "channel_status": "healthy",
        },
        {
            "pool_kind": "vision", "upstream_model": "glm-4.6v", "display_name": "GLM-4.6V",
            "priority": 20, "weight": 80, "cooldown_until": datetime.now(timezone.utc) + timedelta(minutes=1),
            "channel_id": 3, "channel_name": "智谱视觉", "provider_type": "zhipu", "channel_status": "degraded",
        },
    ]
    connection = MagicMock()
    connection.cursor.return_value.__enter__.return_value = cursor
    session = MagicMock()
    session.__enter__.return_value = connection

    with patch("backend.repository.admin_dashboard_repository.db_session", return_value=session):
        routes = AdminDashboardRepository()._get_route_models()

    assert routes["text"][0]["upstream_model"] == "deepseek-v4-flash"
    assert routes["text"][0]["provider_type"] == "deepseek"
    assert routes["image"][0]["upstream_model"] == "glm-4.6v"
    assert routes["image"][0]["status"] == "cooldown"


def test_dashboard_token_usage_only_uses_recorded_logs() -> None:
    cursor = MagicMock()
    cursor.fetchall.return_value = [
        {
            "model_kind": "text",
            "used_total": 3210,
            "used_today": 210,
            "call_total": 12,
            "call_today": 2,
        }
    ]
    connection = MagicMock()
    connection.cursor.return_value.__enter__.return_value = cursor
    session = MagicMock()
    session.__enter__.return_value = connection

    with patch("backend.repository.admin_dashboard_repository.db_session", return_value=session):
        usage = AdminDashboardRepository()._get_token_usage(datetime.now(timezone.utc))

    assert usage["text"] == {
        "used_total": 3210,
        "used_today": 210,
        "call_total": 12,
        "call_today": 2,
    }
    assert usage["image"] == {
        "used_total": 0,
        "used_today": 0,
        "call_total": 0,
        "call_today": 0,
    }


def test_dashboard_model_usage_groups_real_tokens_by_model() -> None:
    cursor = MagicMock()
    cursor.fetchall.return_value = [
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
            "model_kind": "text",
            "model_name": "deepseek-chat",
            "provider": "deepseek",
            "prompt_tokens": 90,
            "completion_tokens": 10,
            "token_total": 100,
            "call_total": 2,
        },
    ]
    connection = MagicMock()
    connection.cursor.return_value.__enter__.return_value = cursor
    session = MagicMock()
    session.__enter__.return_value = connection

    with patch("backend.repository.admin_dashboard_repository.db_session", return_value=session):
        usage = AdminDashboardRepository()._get_model_usage()

    assert usage["image"][0]["provider"] == "zhipu"
    assert usage["image"][0]["token_total"] == 150
    assert usage["text"][0]["model_key"] == "text:deepseek:deepseek-chat"
    assert usage["text"][0]["call_total"] == 2


def test_dashboard_daily_model_usage_keeps_calls_without_token_values() -> None:
    cursor = MagicMock()
    cursor.fetchall.return_value = [
        {
            "created_at": datetime(2026, 8, 19, 1, 0, tzinfo=timezone.utc),
            "model_kind": "text",
            "model_name": "deepseek-chat",
            "provider": "deepseek",
            "total_tokens": 0,
        },
        {
            "created_at": datetime(2026, 8, 19, 2, 0, tzinfo=timezone.utc),
            "model_kind": "text",
            "model_name": "deepseek-chat",
            "provider": "deepseek",
            "total_tokens": 80,
        },
    ]
    connection = MagicMock()
    connection.cursor.return_value.__enter__.return_value = cursor
    session = MagicMock()
    session.__enter__.return_value = connection

    with patch("backend.repository.admin_dashboard_repository.db_session", return_value=session):
        points = AdminDashboardRepository()._get_daily_model_usage(
            datetime(2026, 8, 19, tzinfo=timezone.utc).date(),
            1,
            timezone.utc,
        )

    assert points[0]["models"][0]["call_count"] == 2
    assert points[0]["models"][0]["token_total"] == 80


def test_dashboard_all_history_starts_at_first_ai_call_local_day() -> None:
    cursor = MagicMock()
    cursor.fetchone.return_value = {
        "first_created_at": datetime(2026, 8, 18, 16, 30, tzinfo=timezone.utc),
    }
    connection = MagicMock()
    connection.cursor.return_value.__enter__.return_value = cursor
    session = MagicMock()
    session.__enter__.return_value = connection

    with patch("backend.repository.admin_dashboard_repository.db_session", return_value=session):
        start_day = AdminDashboardRepository()._get_ai_usage_start_day(timezone(timedelta(hours=8)))

    assert start_day == datetime(2026, 8, 19).date()
