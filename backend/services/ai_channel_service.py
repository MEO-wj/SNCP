from __future__ import annotations

from typing import Any
from uuid import UUID

from backend.config import Config
from backend.repository.ai_pool_repository import AiPoolRepository
from backend.services.ai_credential_service import AiCredentialService
from backend.services.ai_gateway_service import AiGatewayService


PROVIDER_PRESETS = {
    "zhipu": {"label": "智谱 GLM", "base_url": "https://open.bigmodel.cn/api/paas/v4"},
    "minimax": {"label": "MiniMax", "base_url": "https://api.minimax.io/v1"},
    "deepseek": {"label": "DeepSeek", "base_url": "https://api.deepseek.com"},
    "openai": {"label": "OpenAI", "base_url": "https://api.openai.com/v1"},
    "openai_compatible": {"label": "自定义渠道（OpenAI 兼容）", "base_url": ""},
}

# 供应商兼容接口可能不会返回完整模型目录，官方目录只用于补全选择项；
# 实际调用仍完全使用管理员配置的 Base URL 与 API Key。
PROVIDER_MODEL_CATALOG = {
    "zhipu": [
        {"id": "glm-4.7", "owned_by": "zhipu", "capabilities": ["text"]},
        {"id": "glm-4.6", "owned_by": "zhipu", "capabilities": ["text"]},
        {"id": "glm-4.6v", "owned_by": "zhipu", "capabilities": ["vision"]},
        {"id": "glm-4.6v-flash", "owned_by": "zhipu", "capabilities": ["vision"]},
        {"id": "embedding-3", "owned_by": "zhipu", "capabilities": ["embedding"]},
        {"id": "glm-4.1v-thinking-flash", "owned_by": "zhipu", "capabilities": ["vision"]},
        {"id": "glm-4v-flash", "owned_by": "zhipu", "capabilities": ["vision"]},
        {"id": "glm-ocr", "owned_by": "zhipu", "capabilities": ["vision"]},
    ],
    "minimax": [
        {"id": "MiniMax-M2.7", "owned_by": "minimax", "capabilities": ["text"]},
        {"id": "MiniMax-M2.7-highspeed", "owned_by": "minimax", "capabilities": ["text"]},
        {"id": "MiniMax-M2.5", "owned_by": "minimax", "capabilities": ["text"]},
        {"id": "MiniMax-VL-01", "owned_by": "minimax", "capabilities": ["vision"]},
    ],
    "deepseek": [
        {"id": "deepseek-v4-flash", "owned_by": "deepseek", "capabilities": ["text"]},
        {"id": "deepseek-v4-pro", "owned_by": "deepseek", "capabilities": ["text"]},
    ],
    "openai": [
        {"id": "gpt-5.4", "owned_by": "openai", "capabilities": ["text", "vision"]},
        {"id": "text-embedding-3-small", "owned_by": "openai", "capabilities": ["embedding"]},
        {"id": "text-embedding-3-large", "owned_by": "openai", "capabilities": ["embedding"]},
        {"id": "gpt-5-mini", "owned_by": "openai", "capabilities": ["text", "vision"]},
    ],
}


class AiChannelService:
    def __init__(self, config: Config | None = None, repository: AiPoolRepository | None = None) -> None:
        self.config = config or Config()
        self.repository = repository or AiPoolRepository()
        self.credentials = AiCredentialService(self.config.ai_channel_master_key)

    def overview(self) -> dict[str, Any]:
        channels = self.repository.list_channels()
        for channel in channels:
            channel["credential_masked"] = self.credentials.mask(channel.pop("credential_last4", None))
            channel["has_credential"] = bool(channel["credential_masked"])
        return {
            "router_mode": self.config.ai_router_mode,
            "master_key_configured": self.credentials.configured,
            "provider_presets": PROVIDER_PRESETS,
            "channels": channels,
        }

    def create_channel(self, payload: dict[str, Any], actor_user_id: UUID | None) -> dict[str, Any]:
        normalized = self._channel_payload(payload, creating=True)
        credential = str(payload.get("credential") or "").strip()
        if credential and not self.credentials.configured:
            raise ValueError("AI_CHANNEL_MASTER_KEY 未配置，无法保存渠道密钥")
        row = self.repository.create_channel(normalized, actor_user_id)
        if credential:
            self.rotate_credential(int(row["id"]), credential, actor_user_id)
        return row

    def update_channel(self, channel_id: int, payload: dict[str, Any], actor_user_id: UUID | None) -> None:
        normalized = self._channel_payload(payload, creating=False)
        existing = self.repository.get_channel_secret(channel_id)
        if not existing:
            raise LookupError("渠道不存在")
        if "provider_type" in normalized and normalized["provider_type"] != existing["provider_type"] and existing.get("credential_ciphertext"):
            raise ValueError("已保存密钥的渠道不能直接更换供应商，请新建渠道")
        normalized = {
            key: value
            for key, value in normalized.items()
            if existing.get(key) != value
        }
        credential = str(payload.get("credential") or "").strip() if "credential" in payload else ""
        if credential and not self.credentials.configured:
            raise ValueError("AI_CHANNEL_MASTER_KEY 未配置，无法保存渠道密钥")
        encrypted_credential = None
        if credential:
            provider = normalized.get("provider_type", existing["provider_type"])
            encrypted_credential = self.credentials.encrypt(channel_id, provider, credential)
        if not self.repository.update_channel(
            channel_id,
            normalized,
            actor_user_id,
            encrypted_credential=encrypted_credential,
        ):
            raise LookupError("渠道不存在")

    def delete_channel(self, channel_id: int, actor_user_id: UUID | None) -> dict[str, Any]:
        deleted = self.repository.delete_channel(channel_id, actor_user_id)
        if not deleted:
            raise LookupError("渠道不存在")
        return deleted

    def rotate_credential(self, channel_id: int, credential: str, actor_user_id: UUID | None) -> None:
        channel = self.repository.get_channel_secret(channel_id)
        if not channel:
            raise LookupError("渠道不存在")
        encrypted = self.credentials.encrypt(channel_id, channel["provider_type"], credential)
        self.repository.save_credential(channel_id, *encrypted, actor_user_id)

    def save_pool(self, pool_kind: str, deployments: Any, actor_user_id: UUID | None) -> None:
        if pool_kind not in {"text", "vision", "embedding"}:
            raise ValueError("pool_kind 仅支持 text、vision 或 embedding")
        if not isinstance(deployments, list):
            raise ValueError("deployments 必须是数组")
        normalized = [self._deployment_payload(item) for item in deployments]
        self.repository.replace_pool(pool_kind, normalized, actor_user_id)

    def test_channel(self, channel_id: int, deployment_id: int | None = None) -> dict[str, Any]:
        candidates = self.repository.get_test_candidates(channel_id)
        if deployment_id is not None:
            candidates = [item for item in candidates if int(item["id"]) == deployment_id]
        if not candidates:
            raise ValueError("该渠道没有可测试的启用部署，或密钥尚未配置")
        candidate = candidates[0]
        gateway = AiGatewayService(self.config, self.repository, self.credentials)
        try:
            result = gateway.test_deployment(candidate, candidate["pool_kind"])
            self.repository.mark_attempt(
                "admin-test", int(candidate["id"]), channel_id,
                success=True, latency_ms=result["latency_ms"], status_code=result["status_code"],
            )
            return result
        except Exception as exc:
            self.repository.mark_attempt(
                "admin-test", int(candidate["id"]), channel_id,
                success=False, latency_ms=0,
                status_code=gateway.status_code_from_error(exc), error_code=gateway.safe_error(exc),
            )
            raise

    def test_all_channels(self, pool_kind: str | None = None) -> dict[str, Any]:
        if pool_kind not in {None, "text", "vision", "embedding"}:
            raise ValueError("pool_kind 仅支持 text、vision 或 embedding")
        channels = self.overview()["channels"]
        results: list[dict[str, Any]] = []
        passed = 0
        failed = 0

        for channel in channels:
            if not channel["enabled"]:
                continue
            deployments = [
                item for item in channel["deployments"]
                if item["enabled"] and (pool_kind is None or item["pool_kind"] == pool_kind)
            ]
            if pool_kind is not None and not deployments:
                continue
            channel_results: list[dict[str, Any]] = []
            channel_errors: list[str] = []

            if not channel["has_credential"] or not deployments:
                reason = "密钥未配置" if not channel["has_credential"] else "没有启用的模型部署"
                channel_errors.append(reason)
                failed += 1
            else:
                for deployment in deployments:
                    try:
                        test_result = self.test_channel(int(channel["id"]), int(deployment["id"]))
                        channel_results.append(
                            {
                                "deployment_id": int(deployment["id"]),
                                "model": deployment["upstream_model"],
                                "pool_kind": deployment["pool_kind"],
                                "ok": True,
                                "latency_ms": int(test_result["latency_ms"]),
                            }
                        )
                        passed += 1
                    except Exception as exc:
                        message = AiGatewayService.safe_error(exc)
                        channel_errors.append(message)
                        channel_results.append(
                            {
                                "deployment_id": int(deployment["id"]),
                                "model": deployment["upstream_model"],
                                "pool_kind": deployment["pool_kind"],
                                "ok": False,
                                "error": message,
                            }
                        )
                        failed += 1

            channel_ok = not channel_errors
            self.repository.set_channel_test_result(
                int(channel["id"]),
                healthy=channel_ok,
                error="；".join(channel_errors)[:600] if channel_errors else None,
            )
            results.append(
                {
                    "channel_id": int(channel["id"]),
                    "channel_name": channel["name"],
                    "ok": channel_ok,
                    "deployments": channel_results,
                    "error": channel_errors[0] if channel_errors else None,
                }
            )

        return {
            "ok": failed == 0 and bool(results),
            "summary": {
                "channels": len(results),
                "deployments": passed + failed,
                "passed": passed,
                "failed": failed,
            },
            "results": results,
        }

    def discover_models(self, channel_id: int) -> dict[str, Any]:
        channel = self.repository.get_channel_secret(channel_id)
        if not channel:
            raise LookupError("渠道不存在")
        if not channel.get("credential_ciphertext") or not channel.get("credential_nonce"):
            raise ValueError("请先配置该渠道的 API Key")
        gateway = AiGatewayService(self.config, self.repository, self.credentials)
        warning = None
        try:
            discovered = gateway.discover_models(channel)
        except Exception as exc:
            discovered = []
            warning = f"上游模型发现不可用，已显示供应商官方目录：{gateway.safe_error(exc)}"

        catalog = PROVIDER_MODEL_CATALOG.get(str(channel["provider_type"]), [])
        merged: dict[str, dict[str, Any]] = {}
        for item in discovered:
            model_id = str(item["id"])
            merged[model_id] = {
                **item,
                "capabilities": self._infer_capabilities(model_id),
                "source": "upstream",
            }
        for item in catalog:
            model_id = str(item["id"])
            merged[model_id] = {
                **merged.get(model_id, {}),
                **item,
                "source": "catalog" if model_id not in merged else "upstream+catalog",
            }
        models = [merged[key] for key in sorted(merged, key=str.lower)]
        if not models and warning:
            raise ValueError(warning)
        return {
            "channel_id": channel_id,
            "channel_name": channel["name"],
            "models": models,
            "count": len(models),
            "warning": warning,
        }

    @staticmethod
    def _infer_capabilities(model_id: str) -> list[str]:
        normalized = model_id.lower()
        vision_markers = ("vision", "-vl", "_vl", "4v", "4.6v", "ocr", "image")
        embedding_markers = ("embedding", "embed", "bge", "text-embed")
        if any(marker in normalized for marker in embedding_markers):
            return ["embedding"]
        return ["vision"] if any(marker in normalized for marker in vision_markers) else ["text"]

    @staticmethod
    def _channel_payload(payload: dict[str, Any], *, creating: bool) -> dict[str, Any]:
        result: dict[str, Any] = {}
        if creating or "name" in payload:
            result["name"] = str(payload.get("name") or "").strip()
            if not result["name"]:
                raise ValueError("渠道名称不能为空")
        if creating or "provider_type" in payload:
            provider = str(payload.get("provider_type") or "").strip().lower()
            if provider not in PROVIDER_PRESETS:
                raise ValueError("不支持的供应商类型")
            result["provider_type"] = provider
        if creating:
            pool_kind = str(payload.get("pool_kind") or "").strip().lower()
            if pool_kind not in {"text", "vision", "embedding"}:
                raise ValueError("创建渠道时必须指定 text、vision 或 embedding 类型")
            result["pool_kind"] = pool_kind
        elif "pool_kind" in payload:
            raise ValueError("渠道类型创建后不可修改，请新建对应类型的渠道")
        if creating or "base_url" in payload:
            provider = result.get("provider_type") or str(payload.get("provider_type") or "")
            default_url = PROVIDER_PRESETS.get(provider, {}).get("base_url") or ""
            base_url = str(payload.get("base_url") or default_url).strip().rstrip("/")
            if not base_url.startswith(("https://", "http://")):
                raise ValueError("Base URL 必须是有效的 HTTP(S) 地址")
            result["base_url"] = base_url
        if "enabled" in payload or creating:
            result["enabled"] = bool(payload.get("enabled", True))
        return result

    @staticmethod
    def _deployment_payload(payload: Any) -> dict[str, Any]:
        if not isinstance(payload, dict):
            raise ValueError("部署配置格式错误")
        model = str(payload.get("upstream_model") or "").strip()
        if not model:
            raise ValueError("模型标识不能为空")
        quota = payload.get("monthly_token_quota")
        normalized = {
            "id": payload.get("id"),
            "channel_id": int(payload.get("channel_id") or 0),
            "upstream_model": model,
            "display_name": str(payload.get("display_name") or model).strip(),
            "enabled": bool(payload.get("enabled", True)),
            "priority": max(int(payload.get("priority") or 100), 1),
            "weight": max(int(payload.get("weight") or 100), 1),
            "timeout_seconds": min(max(int(payload.get("timeout_seconds") or 60), 3), 300),
            "max_retries": min(max(int(payload.get("max_retries") or 1), 0), 5),
            "cooldown_seconds": min(max(int(payload.get("cooldown_seconds") or 60), 5), 3600),
            "monthly_token_quota": int(quota) if quota not in (None, "") else None,
        }
        if normalized["channel_id"] <= 0:
            raise ValueError("必须选择渠道")
        if normalized["monthly_token_quota"] is not None and normalized["monthly_token_quota"] <= 0:
            raise ValueError("月 Token 配额必须大于 0")
        return normalized


__all__ = ["AiChannelService", "PROVIDER_MODEL_CATALOG", "PROVIDER_PRESETS"]
