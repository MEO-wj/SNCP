from __future__ import annotations

import json
import logging
import random
import time
from typing import Any
from uuid import uuid4

import requests
from flask import has_app_context, has_request_context, request

from backend.repository.admin_dashboard_repository import AdminDashboardRepository
from backend.utils.request_context import get_request_user_id

from backend.config import Config
from backend.repository.ai_pool_repository import AiPoolRepository
from backend.services.ai_credential_service import AiCredentialService

logger = logging.getLogger(__name__)

# 渠道测试必须使用视觉供应商普遍支持的 JPEG/PNG。智谱官方视觉接口不接受 GIF，
# 因此使用一个小型 JPEG 数据 URI，避免测试探针因图片格式而误判渠道异常。
VISION_TEST_IMAGE_DATA_URL = (
    "data:image/jpeg;base64,"
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAUDBAQEAwUEBAQFBQUGBwwIBwcHBw8LCwkMEQ8SEhEPERETFhwXExQaFRERGCEY"
    "Gh0dHx8fExciJCIeJBweHx7/2wBDAQUFBQcGBw4ICA4eFBEUHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4e"
    "Hh4eHh4eHh4eHh4eHh7/wAARCABAAEADASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAg"
    "EDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RF"
    "RkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJyt"
    "LT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQD"
    "BAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSE"
    "lKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU"
    "1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDvaKKK/JD9mCiiigAooooAKKKKACiiigAooooAKKKKACiiig"
    "AooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKAP/Z"
)


class AiPoolUnavailableError(RuntimeError):
    pass


class AiGatewayService:
    """数据库驱动的多供应商路由；供应商协议统一为 OpenAI Chat Completions。"""

    def __init__(
        self,
        config: Config | None = None,
        repository: AiPoolRepository | None = None,
        credentials: AiCredentialService | None = None,
    ) -> None:
        self.config = config or Config()
        self.repository = repository or AiPoolRepository()
        self.credentials = credentials or AiCredentialService(self.config.ai_channel_master_key)

    def pool_enabled(self) -> bool:
        return self.config.ai_router_mode == "pool"

    def is_available(self, pool_kind: str) -> bool:
        if not self.pool_enabled():
            return bool(self.config.zhipu_api_key)
        try:
            return bool(self.repository.get_candidates(pool_kind))
        except Exception:
            logger.exception("读取 %s AI 号池失败", pool_kind)
            return False

    def complete_json(
        self,
        messages: list[dict[str, Any]],
        *,
        pool_kind: str,
        max_tokens: int,
        response_format_type: str | None = None,
        tools: list[dict[str, Any]] | None = None,
        single_attempt: bool = False,
    ) -> dict[str, Any]:
        candidates = self._ordered_candidates(self.repository.get_candidates(pool_kind))
        if not candidates:
            raise AiPoolUnavailableError(f"{pool_kind} 号池没有可用部署")

        request_id = str(uuid4())
        errors: list[str] = []
        for candidate in candidates:
            attempts = max(int(candidate.get("max_retries") or 0), 0) + 1
            for attempt in range(attempts):
                started = time.monotonic()
                try:
                    data, status_code = self._request(candidate, messages, max_tokens, response_format_type, tools)
                    latency_ms = int((time.monotonic() - started) * 1000)
                    if tools:
                        # 仅将供应商给出的函数请求交给受限调度器，arguments 不能当成已执行的结果。
                        message = data["choices"][0]["message"]
                        parsed = {"tool_calls": message.get("tool_calls", []), "content": message.get("content")}
                    else:
                        parsed = self._parse_response(data)
                    self.repository.mark_attempt(
                        request_id,
                        int(candidate["id"]),
                        int(candidate["channel_id"]),
                        success=True,
                        latency_ms=latency_ms,
                        status_code=status_code,
                    )
                    parsed["_meta_ai"] = self._build_meta(
                        candidate, data.get("usage"), request_id, latency_ms, pool_kind
                    )
                    if has_app_context() and (not has_request_context() or request.endpoint == "admin.cook1cook_submit"):
                        self._log_tool_usage(parsed["_meta_ai"])
                    return parsed
                except Exception as exc:
                    latency_ms = int((time.monotonic() - started) * 1000)
                    status_code = self.status_code_from_error(exc)
                    error_code = self.safe_error(exc)
                    retryable = not single_attempt and self._is_retryable(exc)
                    errors.append(f"{candidate['channel_name']}/{candidate['upstream_model']}: {error_code}")
                    logger.warning("AI 部署调用失败 request=%s deployment=%s attempt=%s: %s", request_id, candidate["id"], attempt + 1, error_code)
                    if retryable and attempt < attempts - 1:
                        time.sleep(min(0.5 * (2**attempt), 2.0))
                        continue
                    self.repository.mark_attempt(
                        request_id,
                        int(candidate["id"]),
                        int(candidate["channel_id"]),
                        success=False,
                        latency_ms=latency_ms,
                        status_code=status_code,
                        error_code=error_code,
                    )
                    if not retryable:
                        raise RuntimeError(error_code) from exc
                    break

        raise AiPoolUnavailableError("所有 AI 部署均不可用：" + "；".join(errors[-4:]))


    def embed_texts(
        self, texts: list[str], *, timeout_seconds: int | None = None, deployment_id: int | None = None
    ) -> dict[str, Any]:
        """通过 embedding 号池调用 OpenAI 兼容 /embeddings，返回文本向量。"""
        if not texts:
            return {"embeddings": [], "model": "", "provider": "embedding"}
        candidates = self._ordered_candidates(self.repository.get_candidates("embedding"))
        if deployment_id is not None:
            candidates = [item for item in candidates if int(item["id"]) == deployment_id]
        if not candidates:
            raise AiPoolUnavailableError("embedding 号池没有可用部署")
        request_id = str(uuid4())
        errors: list[str] = []
        for candidate in candidates:
            attempts = max(int(candidate.get("max_retries") or 0), 0) + 1
            for attempt in range(attempts):
                started = time.monotonic()
                try:
                    data, status_code = self._request_embeddings(candidate, texts, timeout_seconds)
                    latency_ms = int((time.monotonic() - started) * 1000)
                    items = data.get("data") or []
                    items = sorted(items, key=lambda item: int(item.get("index") or 0))
                    vectors = [item["embedding"] for item in items]
                    if len(vectors) != len(texts):
                        raise ValueError(f"embedding 数量不匹配: got {len(vectors)}, expected {len(texts)}")
                    self.repository.mark_attempt(
                        request_id, int(candidate["id"]), int(candidate["channel_id"]),
                        success=True, latency_ms=latency_ms, status_code=status_code,
                    )
                    if has_app_context():
                        self._log_tool_usage(self._build_meta(
                            candidate, data.get("usage"), request_id, latency_ms, "embedding"
                        ))
                    return {
                        "embeddings": vectors,
                        "model": data.get("model") or candidate["upstream_model"],
                        "provider": candidate["provider_type"],
                        "usage": data.get("usage") or {},
                    }
                except Exception as exc:
                    latency_ms = int((time.monotonic() - started) * 1000)
                    status_code = self.status_code_from_error(exc)
                    error_code = self.safe_error(exc)
                    errors.append(f"{candidate['channel_name']}/{candidate['upstream_model']}: {error_code}")
                    logger.warning("Embedding 调用失败 request=%s deployment=%s attempt=%s: %s", request_id, candidate["id"], attempt + 1, error_code)
                    if self._is_retryable(exc) and attempt < attempts - 1:
                        time.sleep(min(0.5 * (2**attempt), 2.0))
                        continue
                    self.repository.mark_attempt(
                        request_id, int(candidate["id"]), int(candidate["channel_id"]),
                        success=False, latency_ms=latency_ms, status_code=status_code, error_code=error_code,
                    )
                    if not self._is_retryable(exc):
                        raise RuntimeError(error_code) from exc
                    break
        raise AiPoolUnavailableError("所有 embedding 部署均不可用：" + "；".join(errors[-4:]))

    def _request_embeddings(
        self,
        candidate: dict[str, Any],
        texts: list[str],
        timeout_seconds: int | None = None,
    ) -> tuple[dict[str, Any], int]:
        api_key = self.credentials.decrypt(
            int(candidate["channel_id"]),
            str(candidate["provider_type"]),
            bytes(candidate["credential_ciphertext"]),
            bytes(candidate["credential_nonce"]),
        )
        response = requests.post(
            self._embeddings_url(str(candidate["base_url"])),
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={"model": candidate["upstream_model"], "input": texts},
            timeout=int(timeout_seconds or candidate.get("timeout_seconds") or 60),
        )
        if response.status_code >= 400:
            detail = self._response_error(response)
            raise requests.HTTPError(f"HTTP {response.status_code}: {detail}", response=response)
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError("embedding 响应不是 JSON 对象")
        return data, response.status_code

    @staticmethod
    def _embeddings_url(base_url: str) -> str:
        normalized = base_url.rstrip("/")
        return normalized if normalized.endswith("/embeddings") else f"{normalized}/embeddings"

    def test_deployment(self, deployment: dict[str, Any], capability: str) -> dict[str, Any]:
        if capability == "embedding":
            started = time.monotonic()
            data, status_code = self._request_embeddings(deployment, ["测试文本"])
            return {
                "ok": True,
                "status_code": status_code,
                "latency_ms": int((time.monotonic() - started) * 1000),
                "model": data.get("model") or deployment["upstream_model"],
            }
        messages: list[dict[str, Any]] = [{"role": "user", "content": "仅返回 JSON：{\"ok\":true}"}]
        if capability == "vision":
            messages[0]["content"] = [
                {"type": "text", "text": "仅返回 JSON：{\"ok\":true}"},
                {"type": "image_url", "image_url": {"url": VISION_TEST_IMAGE_DATA_URL}},
            ]
        started = time.monotonic()
        data, status_code = self._request(deployment, messages, 40, "json_object")
        return {
            "ok": True,
            "status_code": status_code,
            "latency_ms": int((time.monotonic() - started) * 1000),
            "model": data.get("model") or deployment["upstream_model"],
        }

    def discover_models(self, channel: dict[str, Any]) -> list[dict[str, str]]:
        """读取 OpenAI 兼容的模型清单；仅返回可安全展示的模型元数据。"""
        api_key = self.credentials.decrypt(
            int(channel["id"]),
            str(channel["provider_type"]),
            bytes(channel["credential_ciphertext"]),
            bytes(channel["credential_nonce"]),
        )
        response = requests.get(
            self._models_url(str(channel["base_url"])),
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=20,
        )
        if response.status_code >= 400:
            detail = self._response_error(response)
            raise requests.HTTPError(f"HTTP {response.status_code}: {detail}", response=response)
        data = response.json()
        raw_models = data.get("data") if isinstance(data, dict) else None
        if raw_models is None and isinstance(data, dict):
            raw_models = data.get("models")
        if not isinstance(raw_models, list):
            raise ValueError("上游 /models 响应中缺少模型数组")

        models: dict[str, dict[str, str]] = {}
        for item in raw_models:
            if isinstance(item, str):
                model_id = item.strip()
                owner = ""
            elif isinstance(item, dict):
                model_id = str(item.get("id") or item.get("model") or item.get("name") or "").strip()
                owner = str(item.get("owned_by") or item.get("owner") or "").strip()
            else:
                continue
            if model_id:
                models[model_id] = {"id": model_id, "owned_by": owner}
        return [models[key] for key in sorted(models, key=str.lower)]

    def _request(
        self,
        candidate: dict[str, Any],
        messages: list[dict[str, Any]],
        max_tokens: int,
        response_format_type: str | None,
        tools: list[dict[str, Any]] | None = None,
    ) -> tuple[dict[str, Any], int]:
        api_key = self.credentials.decrypt(
            int(candidate["channel_id"]),
            str(candidate["provider_type"]),
            bytes(candidate["credential_ciphertext"]),
            bytes(candidate["credential_nonce"]),
        )
        payload: dict[str, Any] = {
            "model": candidate["upstream_model"],
            "messages": messages,
            "stream": False,
            "max_tokens": max_tokens,
        }
        # DeepSeek 新模型默认开启思考模式，思考内容会占用输出预算并把结构化 JSON 截断；
        # 业务请求只取最终 JSON，因此统一关闭思考模式，与旧直连链路行为保持一致。
        provider_type = str(candidate.get("provider_type") or "").strip().lower()
        model_name = str(candidate.get("upstream_model") or "").strip().lower()
        if provider_type == "deepseek" or model_name.startswith("deepseek"):
            payload["thinking"] = {"type": "disabled"}
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        if response_format_type:
            payload["response_format"] = {"type": response_format_type}
        response = requests.post(
            self._chat_completion_url(str(candidate["base_url"])),
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=payload,
            timeout=int(candidate.get("timeout_seconds") or 60),
        )
        if response.status_code >= 400:
            detail = self._response_error(response)
            raise requests.HTTPError(f"HTTP {response.status_code}: {detail}", response=response)
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError("AI 响应不是 JSON 对象")
        return data, response.status_code

    @staticmethod
    def _ordered_candidates(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
        by_priority: dict[int, list[dict[str, Any]]] = {}
        for item in candidates:
            by_priority.setdefault(int(item.get("priority") or 100), []).append(item)
        ordered: list[dict[str, Any]] = []
        for priority in sorted(by_priority):
            group = list(by_priority[priority])
            while group:
                chosen = random.choices(group, weights=[max(int(item.get("weight") or 1), 1) for item in group], k=1)[0]
                ordered.append(chosen)
                group.remove(chosen)
        return ordered

    @staticmethod
    def _parse_response(data: dict[str, Any]) -> dict[str, Any]:
        choices = data.get("choices") or []
        message = (choices[0].get("message") or {}) if choices else {}
        content = message.get("content")
        if isinstance(content, list):
            content = "\n".join(str(item.get("text") or "") for item in content if isinstance(item, dict))
        text = str(content or "{}").strip()
        if text.startswith("```"):
            lines = text.splitlines()[1:]
            if lines and lines[-1].strip() == "```":
                lines.pop()
            text = "\n".join(lines).strip()
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"AI 返回内容不是完整 JSON（可能被输出上限或思考模式截断）: {exc}") from exc
        if not isinstance(parsed, dict):
            raise ValueError("AI 返回内容不是 JSON 对象")
        return parsed

    @staticmethod
    def _log_tool_usage(meta):
        """采集和向量请求没有经过识图路由，单独按实际调用能力记账。"""
        http = has_request_context()
        endpoint = request.path if http else "worker/cook1cook"
        trace = request.environ.get("sncp.trace") if http else None
        logger.info("trace=%s endpoint=%s tool=%s request=%s elapsed_ms=%s",
                    trace, endpoint, meta["model_kind"], meta["request_id"], meta["latency_ms"])
        try:
            AdminDashboardRepository().log_ai_usage(
                get_request_user_id(request) if http else None, endpoint=endpoint,
                model_name=meta["model"], model_kind=meta["model_kind"], provider=meta["provider"],
                channel_id=meta["channel_id"], deployment_id=meta["deployment_id"],
                request_id=meta["request_id"], latency_ms=meta["latency_ms"], **meta["usage"],
            )
        except Exception:
            logger.exception("工具用量记录失败 request=%s", meta["request_id"])

    @staticmethod
    def _build_meta(
        candidate: dict[str, Any],
        usage: Any,
        request_id: str,
        latency_ms: int,
        capability: str = "text",
    ) -> dict[str, Any]:
        usage = usage if isinstance(usage, dict) else {}
        prompt = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
        completion = int(usage.get("completion_tokens") or usage.get("output_tokens") or 0)
        return {
            "provider": candidate["provider_type"],
            "channel_id": int(candidate["channel_id"]),
            "deployment_id": int(candidate["id"]),
            "model": candidate["upstream_model"],
            "model_kind": "image" if capability == "vision" else capability,
            "request_id": request_id,
            "latency_ms": latency_ms,
            "usage": {"prompt_tokens": prompt, "completion_tokens": completion, "total_tokens": int(usage.get("total_tokens") or prompt + completion)},
        }

    @staticmethod
    def _chat_completion_url(base_url: str) -> str:
        normalized = base_url.rstrip("/")
        return normalized if normalized.endswith("/chat/completions") else f"{normalized}/chat/completions"

    @staticmethod
    def _models_url(base_url: str) -> str:
        normalized = base_url.rstrip("/")
        for suffix in ("/chat/completions", "/responses"):
            if normalized.endswith(suffix):
                normalized = normalized[: -len(suffix)]
                break
        return f"{normalized}/models"

    @staticmethod
    def status_code_from_error(exc: Exception) -> int | None:
        response = getattr(exc, "response", None)
        return int(response.status_code) if response is not None else None

    @classmethod
    def _is_retryable(cls, exc: Exception) -> bool:
        if isinstance(exc, (requests.Timeout, requests.ConnectionError)):
            return True
        status = cls.status_code_from_error(exc)
        return status in {408, 409, 425, 429} or bool(status and status >= 500)

    @staticmethod
    def safe_error(exc: Exception) -> str:
        text = " ".join(str(exc).split())
        return text[:320] if text else exc.__class__.__name__

    @staticmethod
    def _response_error(response: requests.Response) -> str:
        try:
            data = response.json()
            text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        except ValueError:
            text = " ".join((response.text or "").split())
        return text[:300] or "上游未返回错误详情"


__all__ = ["AiGatewayService", "AiPoolUnavailableError"]
