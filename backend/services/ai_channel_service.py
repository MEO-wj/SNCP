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
    "qwen": {"label": "通义千问", "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1"},
    "kimi": {"label": "Kimi（Moonshot）", "base_url": "https://api.moonshot.cn/v1"},
    "hunyuan": {"label": "腾讯混元", "base_url": "https://api.hunyuan.cloud.tencent.com/v1"},
    "bytedance": {"label": "字节跳动豆包", "base_url": "https://ark.cn-beijing.volces.com/api/v3"},
    "baidu": {"label": "百度千帆", "base_url": "https://qianfan.baidubce.com/v2"},
    "siliconflow": {"label": "硅基流动", "base_url": "https://api.siliconflow.cn/v1"},
    "openai": {"label": "OpenAI", "base_url": "https://api.openai.com/v1"},
    "openai_compatible": {"label": "自定义渠道（OpenAI 兼容）", "base_url": ""},
}

# 供应商兼容接口可能不会返回完整模型目录，官方目录只用于补全选择项；
# 实际调用仍完全使用管理员配置的 Base URL 与 API Key。
PROVIDER_MODEL_CATALOG = {
    "zhipu": [
        {"id": "glm-4.7", "owned_by": "zhipu", "capabilities": ["text"]},
        {"id": "glm-4.6", "owned_by": "zhipu", "capabilities": ["text"]},
        {"id": "glm-4.6v", "owned_by": "zhipu", "capabilities": ["text", "vision"]},
        {"id": "glm-4.6v-flash", "owned_by": "zhipu", "capabilities": ["text", "vision"]},
        {"id": "embedding-3", "owned_by": "zhipu", "capabilities": ["embedding"]},
        {"id": "glm-4.1v-thinking-flash", "owned_by": "zhipu", "capabilities": ["text", "vision"]},
        {"id": "glm-4v-flash", "owned_by": "zhipu", "capabilities": ["text", "vision"]},
        {"id": "glm-ocr", "owned_by": "zhipu", "capabilities": ["text", "vision"]},
    ],
    "minimax": [
        {"id": "MiniMax-M2.7", "owned_by": "minimax", "capabilities": ["text"]},
        {"id": "MiniMax-M2.7-highspeed", "owned_by": "minimax", "capabilities": ["text"]},
        {"id": "MiniMax-M2.5", "owned_by": "minimax", "capabilities": ["text"]},
        {"id": "MiniMax-VL-01", "owned_by": "minimax", "capabilities": ["text", "vision"]},
    ],
    "deepseek": [
        {"id": "deepseek-flash", "owned_by": "deepseek", "capabilities": ["text", "vision"]},
        {"id": "deepseek-v4-pro", "owned_by": "deepseek", "capabilities": ["text"]},
    ],
    "qwen": [
        {"id": "qwen-max", "owned_by": "qwen", "capabilities": ["text"]},
        {"id": "qwen-plus", "owned_by": "qwen", "capabilities": ["text"]},
        {"id": "qwen-turbo", "owned_by": "qwen", "capabilities": ["text"]},
        {"id": "qwen-vl-max", "owned_by": "qwen", "capabilities": ["text", "vision"]},
        {"id": "qwen-vl-plus", "owned_by": "qwen", "capabilities": ["text", "vision"]},
        {"id": "text-embedding-v3", "owned_by": "qwen", "capabilities": ["embedding"]},
    ],
    "kimi": [
        {"id": "kimi-latest", "owned_by": "kimi", "capabilities": ["text"]},
        {"id": "moonshot-v1-8k", "owned_by": "kimi", "capabilities": ["text"]},
        {"id": "moonshot-v1-32k", "owned_by": "kimi", "capabilities": ["text"]},
        {"id": "moonshot-v1-128k", "owned_by": "kimi", "capabilities": ["text"]},
    ],
    "hunyuan": [
        {"id": "hunyuan-turbos-latest", "owned_by": "hunyuan", "capabilities": ["text"]},
        {"id": "hunyuan-t1-latest", "owned_by": "hunyuan", "capabilities": ["text"]},
        {"id": "hunyuan-vision", "owned_by": "hunyuan", "capabilities": ["text", "vision"]},
        {"id": "hunyuan-embedding", "owned_by": "hunyuan", "capabilities": ["embedding"]},
    ],
    "bytedance": [
        {"id": "doubao-1-5-pro-32k-250115", "owned_by": "bytedance", "capabilities": ["text"]},
        {"id": "doubao-1-5-vision-pro-32k-250115", "owned_by": "bytedance", "capabilities": ["text", "vision"]},
        {"id": "doubao-embedding-large-text-240915", "owned_by": "bytedance", "capabilities": ["embedding"]},
    ],
    "baidu": [
        {"id": "ernie-4.5-turbo-128k", "owned_by": "baidu", "capabilities": ["text"]},
        {"id": "ernie-4.5-turbo-vl-32k", "owned_by": "baidu", "capabilities": ["text", "vision"]},
        {"id": "bge-large-zh-v1.5", "owned_by": "baidu", "capabilities": ["embedding"]},
    ],
    "siliconflow": [
        {"id": "deepseek-ai/DeepSeek-V3", "owned_by": "siliconflow", "capabilities": ["text"]},
        {"id": "Qwen/Qwen2.5-VL-72B-Instruct", "owned_by": "siliconflow", "capabilities": ["text", "vision"]},
        {"id": "Qwen/Qwen3-Embedding-4B", "owned_by": "siliconflow", "capabilities": ["embedding"]},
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

    def _serialize_channel(self, channel: dict[str, Any]) -> dict[str, Any]:
        """统一渠道返回结构，避免创建接口与列表接口字段不一致导致前端空页面。"""
        credential_masked = self.credentials.mask(channel.get("credential_last4"))
        return {
            "id": channel["id"],
            "name": channel["name"],
            "provider_type": channel["provider_type"],
            "base_url": channel["base_url"],
            "credential_masked": credential_masked,
            "has_credential": bool(credential_masked),
            "enabled": bool(channel.get("enabled", True)),
            "status": channel.get("status", "untested"),
            "last_error": channel.get("last_error"),
            "last_tested_at": channel.get("last_tested_at"),
            "deployments": channel.get("deployments") or [],
        }

    def overview(self) -> dict[str, Any]:
        channels = [self._serialize_channel(channel) for channel in self.repository.list_channels()]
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
            row = self.repository.get_channel_secret(int(row["id"])) or row
        return self._serialize_channel({**row, "deployments": []})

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

    def save_channel_deployments(
        self,
        channel_id: int,
        deployments: Any,
        actor_user_id: UUID | None,
    ) -> None:
        if not isinstance(deployments, list):
            raise ValueError("deployments 必须是数组")
        if not self.repository.get_channel_secret(channel_id):
            raise LookupError("渠道不存在")
        normalized = [self._deployment_payload(item, channel_id=channel_id) for item in deployments]
        models = [item["upstream_model"] for item in normalized]
        if len(models) != len(set(models)):
            raise ValueError("同一渠道下模型标识不能重复")
        self.repository.replace_channel_deployments(channel_id, normalized, actor_user_id)

    def test_channel(self, channel_id: int, deployment_id: int | None = None) -> dict[str, Any]:
        candidates = self.repository.get_test_candidates(channel_id)
        if deployment_id is not None:
            candidates = [item for item in candidates if int(item["id"]) == deployment_id]
        if not candidates:
            raise ValueError("该渠道没有可测试的启用部署，或密钥尚未配置")
        candidate = candidates[0]
        capability = self._probe_capability(candidate.get("capabilities"))
        gateway = AiGatewayService(self.config, self.repository, self.credentials)
        try:
            result = gateway.test_deployment(candidate, capability)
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

    def test_all_channels(self, capability: str | None = None) -> dict[str, Any]:
        if capability not in {None, "text", "vision", "embedding"}:
            raise ValueError("capability 仅支持 text、vision 或 embedding")
        channels = self.overview()["channels"]
        results: list[dict[str, Any]] = []
        passed = 0
        failed = 0

        for channel in channels:
            if not channel["enabled"]:
                continue
            deployments = [
                item for item in channel["deployments"]
                if item["enabled"]
                and (capability is None or capability in (item.get("capabilities") or []))
            ]
            if capability is not None and not deployments:
                continue
            channel_results: list[dict[str, Any]] = []
            channel_errors: list[str] = []

            if not channel["has_credential"] or not deployments:
                reason = "密钥未配置" if not channel["has_credential"] else "没有启用的模型部署"
                channel_errors.append(reason)
                failed += 1
            else:
                for deployment in deployments:
                    deployment_capabilities = list(deployment.get("capabilities") or [])
                    try:
                        test_result = self.test_channel(int(channel["id"]), int(deployment["id"]))
                        channel_results.append(
                            {
                                "deployment_id": int(deployment["id"]),
                                "model": deployment["upstream_model"],
                                "capabilities": deployment_capabilities,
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
                                "capabilities": deployment_capabilities,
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
        embedding_markers = ("embedding", "embed", "bge", "text-embed")
        if any(marker in normalized for marker in embedding_markers):
            return ["embedding"]
        # 这些 DeepSeek 模型原生同时支持文本与图像理解，需作为双能力部署参与路由。
        if normalized in {"deepseek-flash", "deepseek-v4-flash", "deepseek-v4-flash-vision-exp"}:
            return ["text", "vision"]
        vision_markers = ("vision", "-vl", "_vl", "4v", "4.6v", "ocr", "image")
        if any(marker in normalized for marker in vision_markers):
            return ["text", "vision"]
        return ["text"]

    @staticmethod
    def _probe_capability(capabilities: Any) -> str:
        capability_set = {str(item).strip().lower() for item in (capabilities or []) if str(item).strip()}
        if capability_set and capability_set == {"embedding"}:
            return "embedding"
        if "vision" in capability_set:
            return "vision"
        return "text"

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
        if "pool_kind" in payload:
            raise ValueError("渠道不再区分号池类型，请通过模型部署的 capabilities 配置能力")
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
    def _deployment_payload(payload: Any, *, channel_id: int | None = None) -> dict[str, Any]:
        if not isinstance(payload, dict):
            raise ValueError("部署配置格式错误")
        model = str(payload.get("upstream_model") or "").strip()
        if not model:
            raise ValueError("模型标识不能为空")
        raw_capabilities = payload.get("capabilities")
        if not isinstance(raw_capabilities, list) or not raw_capabilities:
            raise ValueError("模型能力 capabilities 必须是非空数组")
        capabilities: list[str] = []
        for item in raw_capabilities:
            capability = str(item or "").strip().lower()
            if capability not in {"text", "vision", "embedding"}:
                raise ValueError("模型能力仅支持 text、vision 或 embedding")
            if capability not in capabilities:
                capabilities.append(capability)
        payload_channel_id = payload.get("channel_id")
        if channel_id is not None and payload_channel_id not in (None, "", 0):
            if int(payload_channel_id) != int(channel_id):
                raise ValueError("模型部署必须属于当前渠道")
        resolved_channel_id = int(channel_id if channel_id is not None else (payload_channel_id or 0))
        quota = payload.get("monthly_token_quota")
        normalized = {
            "id": payload.get("id"),
            "channel_id": resolved_channel_id,
            "upstream_model": model,
            "display_name": str(payload.get("display_name") or model).strip(),
            "capabilities": capabilities,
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
