from __future__ import annotations

import json
import logging
import re
import time
from decimal import Decimal
from datetime import date, datetime
from typing import Any
from uuid import UUID

import requests

from backend.config import Config
from backend.services.ai_gateway_service import AiGatewayService
from ai_end.services.food_catalog_service import (
    build_catalog_meal_item,
    build_local_hint_matches,
    get_catalog_prompt_lines,
)
from ai_end.data.food_catalog import FOOD_CATALOG
from ai_end.skills.recognition_skill import build_visual_recognition_messages

logger = logging.getLogger(__name__)

ZHIPU_RETRYABLE_ERROR_CODES = {"1302", "1305"}
ZHIPU_RETRY_DELAYS_SECONDS = (1.0, 2.0)


class AIService:
    """负责识图、食谱草稿和按需营养分析。"""

    def __init__(self, config: Config | None = None) -> None:
        self.config = config or Config()
        self.ai_gateway = AiGatewayService(self.config)

    def recognize_foods(
        self,
        image_base64: str | None = None,
        image_url: str | None = None,
        hint_text: str | None = None,
        *,
        mode: str = "initial",
    ) -> dict[str, Any]:
        """每次请求只进入一次复核分支，重试时由客户端保留上次结果。"""
        hint = (hint_text or "").strip()
        if not image_base64 and not image_url:
            return self._recognize_text(hint)

        local = {"items": [], "provider": "local-yolo"}
        reference = None
        reason = "retry"
        if mode != "retry":
            try:
                from ai_end.services.local_dish_recognition import recognize

                local = recognize(image_base64=image_base64, image_url=image_url)
                items = [item for item in local["items"] if item.get("matched") and item.get("nutrition")]
                local["items"] = items
                reference = {
                    "status": "matched" if items else "no_result",
                    "detections": [
                        {"name_zh": item["name"], "confidence": item["confidence"], "bbox": item.get("bbox")}
                        for item in items
                    ],
                }
                if hint:
                    reason = "hint"
                elif not items:
                    reason = "empty"
                elif any(item["confidence"] < self.config.yolo_food_conf for item in items):
                    reason = "low_confidence"
                else:
                    return {**local, "recognition_path": "yolo"}
            except Exception as exc:
                logger.warning("本地识图失败，转视觉复核 (%s)", type(exc).__name__)
                reason = "yolo_error"

        reviewed = {}
        if self._ai_available("vision"):
            try:
                reviewed = self._recognize_with_zhipu(
                    image_base64=image_base64,
                    image_url=image_url,
                    hint_text=hint,
                    yolo_reference=reference,
                )
            except Exception as exc:
                logger.warning("视觉复核失败 (%s)", type(exc).__name__)
        # 整菜配方和复核拆出的食材是两套替代结果，不能合并计入这一餐。
        if reviewed.get("items"):
            return {**reviewed, "recognition_path": "vision", "review_reason": reason}

        local["recognition_path"] = "review_failed"
        local["review_reason"] = reason
        local["message"] = (
            "视觉复核未取得有效结果，暂时显示初识结果，请核对食物与份量。"
            if local["items"] else "视觉复核未取得有效结果，请手动添加食物或重新拍照。"
        )
        return self._copy_ai_meta(local, reviewed)

    def _recognize_text(self, hint: str) -> dict[str, Any]:
        local_items = build_local_hint_matches(hint)
        complex_input = bool(re.search(r"没|不吃|只吃|不要|去掉|除了|剩下|换成|改成|一半|之一", hint))
        if complex_input:
            # 否定和分量修饰不能按简单的食物名命中保存。
            local_items = []
        if hint and not local_items and self._ai_available("text"):
            try:
                data = self._zhipu_chat_completion(
                    [
                        {"role": "system", "content": (
                            "从饮食记录中提取实际吃下的食物和克重，排除否定项、合并重复项。"
                            "只用目录中的标准 ID，不确定时返回空数组，最多 8 项。"
                            '只返回 JSON {"items":[{"canonical_name":"rice","weight_g":100}]}。\n'
                            + "\n".join(get_catalog_prompt_lines())
                        )},
                        {"role": "user", "content": hint},
                    ],
                    model=self.config.zhipu_text_model,
                    model_kind="text",
                    max_tokens=600,
                    response_format_type="json_object",
                )
                return self._copy_ai_meta({
                    "items": self._normalize_recognition_items(data.get("items") or []),
                    "provider": self._ai_provider(data),
                    "recognition_path": "text",
                }, data)
            except Exception as exc:
                logger.warning("文字食物解析失败 (%s)", type(exc).__name__)
        return {
            "items": local_items,
            "provider": "local-hint",
            "recognition_path": "catalog",
            "message": "请核对估算份量。" if local_items else "未能确认食物，请手动添加。",
        }

    def extract_recipe_draft(
        self,
        image_base64: str | None = None,
        image_url: str | None = None,
        hint_text: str | None = None,
    ) -> dict[str, Any]:
        if self._ai_available("vision") and (image_base64 or image_url):
            try:
                recipe = self._extract_recipe_draft_with_zhipu(
                    image_base64=image_base64,
                    image_url=image_url,
                    hint_text=hint_text,
                )
                return {
                    "recipe": recipe,
                    "provider": self._ai_provider(recipe),
                    "message": "已根据图片生成食谱草稿，请继续核对食材、步骤和标签。",
                }
            except Exception as exc:  # pragma: no cover
                logger.warning("extract recipe draft with zhipu failed: %s", exc)

        return {
            "recipe": self._build_empty_recipe_draft(hint_text=hint_text),
            "provider": "local",
            "message": "暂时无法调用识图模型，已保留图片，可继续手动完善食谱资料。",
        }

    def analyze_nutrition(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self.config.ai_nutrition_analysis_url:
            headers = {"Content-Type": "application/json"}
            if self.config.ai_nutrition_analysis_key:
                headers["Authorization"] = f"Bearer {self.config.ai_nutrition_analysis_key}"
            response = requests.post(
                self.config.ai_nutrition_analysis_url,
                json=payload,
                headers=headers,
                timeout=30,
            )
            response.raise_for_status()
            return {"analysis": response.json(), "provider": "remote"}

        if self._ai_available("text"):
            try:
                analysis = self._analyze_with_zhipu(payload)
                return {"analysis": analysis, "provider": self._ai_provider(analysis)}
            except Exception as exc:  # pragma: no cover
                return {
                    "analysis": self._build_local_analysis(payload),
                    "provider": "local",
                    "message": f"AI 分析不可用，已切换为规则分析: {exc}",
                }

        return {
            "analysis": self._build_local_analysis(payload),
            "provider": "local",
            "message": "未配置营养分析服务，已使用本地规则生成建议。",
        }

    @classmethod
    def _safe_chinese_text(cls, value: Any, candidate_value: Any, fallback: str) -> str:
        text = str(value or "").strip()
        if text and not cls._contains_latin(text):
            return text
        candidate_text = str(candidate_value or "").strip()
        if candidate_text and not cls._contains_latin(candidate_text):
            return candidate_text
        return fallback

    @classmethod
    def _safe_chinese_list(cls, value: Any, candidate_value: Any) -> list[str]:
        items = [str(item).strip() for item in (value or []) if str(item).strip()] if isinstance(value, list) else []
        cleaned = [item for item in items if not cls._contains_latin(item)]
        if cleaned:
            return cleaned
        candidate_items = (
            [str(item).strip() for item in (candidate_value or []) if str(item).strip()]
            if isinstance(candidate_value, list)
            else []
        )
        return [item for item in candidate_items if not cls._contains_latin(item)]

    @staticmethod
    def _draft_ingredients(value: Any) -> list[dict[str, str]]:
        # 草稿缺项留空供管理员核实，避免自动填充带编号的虚构食材。
        result = []
        for item in value if isinstance(value, list) else []:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            if name and not re.search(r"外部食材|其他食材|食材\s*\d+", name):
                result.append({"name": name, "amount": str(item.get("amount") or "").strip()})
        return result

    @staticmethod
    def _build_recipe_draft_prompt(hint_text: str | None) -> str:
        hint = str(hint_text or "").strip()
        return (
            "请识别这张菜品或食谱图片，生成适合管理员继续编辑的食谱草稿。\n"
            "请返回 JSON 对象，字段包括：\n"
            "name: 食谱名称\n"
            "cuisine: 菜系或分类，如家常、轻食、早餐\n"
            "summary: 一段简短中文简介\n"
            "tags: 标签数组\n"
            "suitable_for: 适宜人群数组\n"
            "ingredients: 食材数组，每项包含 name 和 amount\n"
            "steps: 步骤数组\n"
            "source_provider: 固定填“AI识图生成”或相近中文\n"
            "如果有把握不足，请返回保守且可编辑的草稿，不要留英文。"
            + (f"\n用户补充提示：{hint}" if hint else "")
        )

    @staticmethod
    def _recipe_draft_schema() -> dict[str, Any]:
        return {
            "name": "recipe_draft",
            "strict": True,
            "schema": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "cuisine": {"type": "string"},
                    "summary": {"type": "string"},
                    "tags": {"type": "array", "items": {"type": "string"}},
                    "suitable_for": {"type": "array", "items": {"type": "string"}},
                    "ingredients": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string"},
                                "amount": {"type": "string"},
                            },
                            "required": ["name", "amount"],
                            "additionalProperties": False,
                        },
                    },
                    "steps": {"type": "array", "items": {"type": "string"}},
                    "source_provider": {"type": "string"},
                },
                "required": [
                    "name",
                    "cuisine",
                    "summary",
                    "tags",
                    "suitable_for",
                    "ingredients",
                    "steps",
                    "source_provider",
                ],
                "additionalProperties": False,
            },
        }

    def _normalize_recipe_draft(self, data: dict[str, Any], *, hint_text: str | None) -> dict[str, Any]:
        fallback = self._build_empty_recipe_draft(hint_text=hint_text)
        name = self._safe_chinese_text(data.get("name"), fallback.get("name"), "未命名食谱")
        cuisine = self._safe_chinese_text(data.get("cuisine"), fallback.get("cuisine"), "家常")
        summary = self._safe_chinese_text(
            data.get("summary"),
            fallback.get("summary"),
            "这是一道可继续完善的食谱草稿，请结合实际食材和做法补充细节。",
        )
        tags = self._safe_chinese_list(data.get("tags"), fallback.get("tags"))
        suitable_for = self._safe_chinese_list(data.get("suitable_for"), fallback.get("suitable_for"))
        ingredients = self._draft_ingredients(data.get("ingredients"))
        steps = self._coerce_string_list(data.get("steps"))
        source_provider = self._safe_chinese_text(
            data.get("source_provider"),
            fallback.get("source_provider"),
            "AI识图生成",
        )
        return {
            "name": name,
            "cuisine": cuisine,
            "summary": summary,
            "tags": tags,
            "suitable_for": suitable_for,
            "ingredients": ingredients,
            "steps": steps,
            "source_provider": source_provider,
        }

    @staticmethod
    def _build_empty_recipe_draft(hint_text: str | None = None) -> dict[str, Any]:
        hint = str(hint_text or "").strip()
        name = hint[:20] if hint else "未命名食谱"
        return {
            "name": name,
            "cuisine": "家常",
            "summary": "可先根据图片生成草稿，再由管理员补充食材、步骤和标签。",
            "tags": [],
            "suitable_for": [],
            "ingredients": [],
            "steps": [],
            "source_provider": "AI识图生成",
        }

    def _normalize_recognition_items(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        normalized: list[dict[str, Any]] = []
        catalog = {key: entry for entry in FOOD_CATALOG for key in (entry["id"], entry["name"])}
        seen = set()
        for item in items:
            if not isinstance(item, dict):
                continue
            entry = catalog.get(str(item.get("canonical_name") or item.get("food_name") or item.get("name")))
            if not entry or entry["id"] in seen:
                continue
            seen.add(entry["id"])
            normalized.append(
                build_catalog_meal_item(
                    entry,
                    weight_g=item.get("weight_g"),
                    confidence=item.get("confidence"),
                    source=item.get("source") or "ai",
                    display_name=item.get("display_name") or item.get("name") or entry["name"],
                    notes=item.get("notes"),
                )
            )
        return normalized

    def _build_local_analysis(self, payload: dict[str, Any]) -> dict[str, Any]:
        totals = payload.get("totals") or {}
        warnings = payload.get("warnings") or []
        macro_ratio = payload.get("macro_ratio") or {}
        protein_ratio = float(macro_ratio.get("protein") or 0.0)
        fat_ratio = float(macro_ratio.get("fat") or 0.0)
        carbs_ratio = float(macro_ratio.get("carbs") or 0.0)

        highlights: list[str] = []
        if (totals.get("protein") or 0) >= 25:
            highlights.append("蛋白摄入相对充足。")
        if (totals.get("fiber") or 0) >= 8:
            highlights.append("膳食纤维表现较好。")
        if 0.2 <= fat_ratio <= 0.35:
            highlights.append("脂肪供能占比处于相对合理区间。")
        if not highlights:
            highlights.append("这餐的营养结构比较基础，建议结合全天饮食结构一起看。")

        risks: list[str] = []
        if fat_ratio > 0.35:
            risks.append("脂肪供能占比偏高，全天结构容易偏油。")
        if protein_ratio < 0.15:
            risks.append("蛋白供能占比偏低，饱腹感和恢复支持可能不足。")
        if carbs_ratio < 0.35:
            risks.append("碳水供能占比偏低，容易影响全天能量分配。")
        risks.extend(warnings[:3])

        next_actions: list[str] = []
        if fat_ratio > 0.35:
            next_actions.append("下一餐优先换成瘦肉、豆制品或清淡做法，主动压低脂肪占比。")
        if protein_ratio < 0.15:
            next_actions.append("适当增加鱼虾、鸡胸肉、鸡蛋或豆制品，提高蛋白占比。")
        if not next_actions:
            next_actions = [
                "优先保证优质蛋白和蔬菜的搭配。",
                "高盐高糖食物尽量放到更小份量。",
                "把总热量分散到三餐和必要加餐中。",
            ]

        score = 80
        if fat_ratio > 0.4:
            score -= 18
        elif fat_ratio > 0.35:
            score -= 10
        if protein_ratio < 0.12:
            score -= 10
        elif protein_ratio < 0.15:
            score -= 6
        if carbs_ratio < 0.3:
            score -= 8
        elif carbs_ratio < 0.35:
            score -= 4

        return {
            "score": max(0, min(int(round(score)), 100)),
            "summary": " ".join(highlights[:2]),
            "strengths": highlights[:3],
            "risks": risks[:3],
            "next_actions": next_actions[:3],
        }

    def _normalize_analysis_result(self, data: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
        normalized: dict[str, Any] = {
            "score": self._coerce_score(data.get("score"), default=80),
            "summary": str(data.get("summary") or "").strip(),
            "strengths": self._coerce_string_list(data.get("strengths")),
            "risks": self._coerce_string_list(data.get("risks")),
            "next_actions": self._coerce_string_list(data.get("next_actions")),
        }

        if not normalized["summary"]:
            normalized["summary"] = "已结合当前摄入结构生成建议。"
        if not normalized["strengths"]:
            normalized["strengths"] = ["已结合当天摄入情况生成综合判断。"]
        if not normalized["next_actions"]:
            normalized["next_actions"] = ["下一餐继续关注优质蛋白、蔬菜和烹饪用油控制。"]
        return normalized

    def _coerce_string_list(self, value: Any) -> list[str]:
        if not isinstance(value, list):
            return []
        result: list[str] = []
        for item in value:
            text = str(item or "").strip()
            if text:
                result.append(text)
        return result[:3]

    def _coerce_score(self, value: Any, *, default: int) -> int:
        try:
            score = int(round(float(value)))
        except (TypeError, ValueError):
            score = default
        return max(0, min(score, 100))

    @staticmethod
    def _build_image_data_url(image_base64: str | None) -> str | None:
        if not image_base64:
            return None
        image_payload = image_base64.strip()
        if image_payload.startswith("data:"):
            return image_payload
        return f"data:image/jpeg;base64,{image_payload}"

    @staticmethod
    def _contains_latin(value: Any) -> bool:
        return bool(re.search(r"[A-Za-z]", str(value or "")))

    @staticmethod
    def _normalize_chat_completion_url(base_url: str) -> str:
        normalized = base_url.rstrip("/")
        if normalized.endswith("/chat/completions"):
            return normalized
        return f"{normalized}/chat/completions"

    @staticmethod
    def _extract_message_content(content: Any) -> str:
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts: list[str] = []
            for item in content:
                if isinstance(item, dict):
                    text = item.get("text")
                    if text:
                        parts.append(str(text))
                elif item:
                    parts.append(str(item))
            return "\n".join(parts)
        if content is None:
            return "{}"
        return str(content)

    @staticmethod
    def _load_json_object(raw: str | dict[str, Any]) -> dict[str, Any]:
        if isinstance(raw, dict):
            return raw
        text = str(raw).strip()
        if text.startswith("```"):
            lines = text.splitlines()
            if lines:
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            text = "\n".join(lines).strip()
        data = json.loads(text)
        return AIService._unwrap_json_payload(data)

    @staticmethod
    def _raise_for_status_with_details(response: requests.Response, *, provider: str) -> None:
        try:
            response.raise_for_status()
        except requests.HTTPError as exc:
            detail = AIService._summarize_response_body(response)
            logger.warning("%s request failed with status %s: %s", provider, response.status_code, detail)
            raise requests.HTTPError(
                f"{exc}. provider={provider}. response_body={detail}",
                request=response.request,
                response=response,
            ) from exc

    @staticmethod
    def _summarize_response_body(response: requests.Response) -> str:
        raw = (response.text or "").strip()
        if not raw:
            return "<empty>"

        try:
            payload = response.json()
        except ValueError:
            payload = None

        if payload is not None:
            compact = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        else:
            compact = " ".join(raw.split())

        if len(compact) > 1200:
            return f"{compact[:1200]}...(truncated)"
        return compact

    @staticmethod
    def _extract_error_code(response: requests.Response) -> str | None:
        payload = AIService._parse_response_payload(response)
        if not isinstance(payload, dict):
            return None
        error = payload.get("error")
        if isinstance(error, dict) and error.get("code") is not None:
            return str(error.get("code"))
        if payload.get("code") is not None:
            return str(payload.get("code"))
        return None

    @staticmethod
    def _should_retry_zhipu_response(response: requests.Response) -> bool:
        if response.status_code != 429:
            return False
        error_code = AIService._extract_error_code(response)
        return error_code is None or error_code in ZHIPU_RETRYABLE_ERROR_CODES

    @staticmethod
    def _parse_response_payload(response: requests.Response) -> Any:
        try:
            return response.json()
        except ValueError:
            return None

    @staticmethod
    def _unwrap_json_payload(data: Any) -> dict[str, Any]:
        if isinstance(data, dict):
            if len(data) == 1:
                sole_value = next(iter(data.values()))
                if isinstance(sole_value, str):
                    stripped = sole_value.strip()
                    if stripped.startswith("{") or stripped.startswith("["):
                        parsed = json.loads(stripped)
                        if isinstance(parsed, dict):
                            return AIService._unwrap_json_payload(parsed)
            return data
        raise ValueError("AI 返回结果不是 JSON 对象")


    @classmethod
    def _prepare_for_json(cls, value: Any) -> Any:
        if isinstance(value, dict):
            return {str(key): cls._prepare_for_json(item) for key, item in value.items()}
        if isinstance(value, list):
            return [cls._prepare_for_json(item) for item in value]
        if isinstance(value, tuple):
            return [cls._prepare_for_json(item) for item in value]
        if isinstance(value, Decimal):
            if value.is_finite() and value == value.to_integral_value():
                return int(value)
            return float(value)
        if isinstance(value, UUID):
            return str(value)
        if isinstance(value, (datetime, date)):
            return value.isoformat()
        return value


    def _copy_ai_meta(self, target: dict[str, Any], source: dict[str, Any] | None) -> dict[str, Any]:
        if not isinstance(source, dict):
            return target
        meta = source.get("_meta_ai")
        if isinstance(meta, dict):
            target["_meta_ai"] = meta
        return target

    @staticmethod
    def _normalize_ai_usage(usage: Any) -> dict[str, int]:
        if not isinstance(usage, dict):
            return {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        prompt_tokens = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
        completion_tokens = int(usage.get("completion_tokens") or usage.get("output_tokens") or 0)
        total_tokens = int(usage.get("total_tokens") or (prompt_tokens + completion_tokens) or 0)
        return {
            "prompt_tokens": max(prompt_tokens, 0),
            "completion_tokens": max(completion_tokens, 0),
            "total_tokens": max(total_tokens, 0),
        }

    def _build_ai_meta(self, *, provider: str, model: str, model_kind: str, usage: Any) -> dict[str, Any]:
        return {
            "provider": provider,
            "model": model,
            "model_kind": model_kind,
            "usage": self._normalize_ai_usage(usage),
        }

    def _zhipu_chat_completion(
        self,
        messages: list[dict[str, Any]],
        *,
        model: str,
        model_kind: str,
        max_tokens: int,
        response_format_type: str | None = None,
        retry_on_rate_limit: bool = True,
        timeout_seconds: int = 60,
    ) -> dict[str, Any]:
        if self.ai_gateway.pool_enabled():
            return self.ai_gateway.complete_json(
                messages,
                pool_kind="vision" if model_kind == "image" else "text",
                max_tokens=max_tokens,
                response_format_type=response_format_type,
                single_attempt=not retry_on_rate_limit,
            )

        url = self._normalize_chat_completion_url(self.config.zhipu_base_url)
        headers = {
            "Authorization": f"Bearer {self.config.zhipu_api_key}",
            "Content-Type": "application/json",
        }
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": False,
            "max_tokens": max_tokens,
            "thinking": {"type": "disabled"},
        }
        if response_format_type:
            payload["response_format"] = {"type": response_format_type}

        provider = f"zhipu:{model}"
        for attempt in range(len(ZHIPU_RETRY_DELAYS_SECONDS) + 1):
            response = requests.post(url, headers=headers, json=payload, timeout=timeout_seconds)
            try:
                self._raise_for_status_with_details(response, provider=provider)
            except requests.HTTPError:
                if (
                    not retry_on_rate_limit
                    or not self._should_retry_zhipu_response(response)
                    or attempt >= len(ZHIPU_RETRY_DELAYS_SECONDS)
                ):
                    raise
                delay_seconds = ZHIPU_RETRY_DELAYS_SECONDS[attempt]
                error_code = self._extract_error_code(response) or "unknown"
                logger.warning(
                    "%s transient error detected, retrying in %.1fs (attempt %s/%s, code=%s)",
                    provider,
                    delay_seconds,
                    attempt + 1,
                    len(ZHIPU_RETRY_DELAYS_SECONDS),
                    error_code,
                )
                time.sleep(delay_seconds)
                continue

            data = response.json()
            content = self._extract_message_content(((data.get("choices") or [{}])[0].get("message") or {}).get("content"))
            parsed = self._load_json_object(content)
            parsed["_meta_ai"] = self._build_ai_meta(
                provider="zhipu",
                model=model,
                model_kind=model_kind,
                usage=data.get("usage"),
            )
            return parsed

        raise RuntimeError(f"{provider} request ended without a response")

    def _extract_recipe_draft_with_zhipu(
        self,
        *,
        image_base64: str | None,
        image_url: str | None,
        hint_text: str | None,
    ) -> dict[str, Any]:
        data_url = image_url or self._build_image_data_url(image_base64)
        if not data_url:
            return self._build_empty_recipe_draft(hint_text=hint_text)

        messages = [
            {
                "role": "system",
                "content": (
                    "你是中文食谱整理助手。请根据食物图片识别菜品，并输出结构化食谱草稿。"
                    "如果图片信息不完整，可以给出合理且保守的估计，但不要编造过细的营养数据。"
                    "请严格返回 JSON 对象，不要输出解释。"
                ),
            },
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": self._build_recipe_draft_prompt(hint_text)},
                    {"type": "image_url", "image_url": {"url": data_url}},
                ],
            },
        ]
        data = self._zhipu_chat_completion(
            messages,
            model=self.config.zhipu_vision_model,
            model_kind="image",
            max_tokens=1400,
            response_format_type="json_object",
        )
        return self._copy_ai_meta(self._normalize_recipe_draft(data, hint_text=hint_text), data)

    def _recognize_with_zhipu(
        self,
        *,
        image_base64: str | None,
        image_url: str | None,
        hint_text: str | None,
        yolo_reference: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        data_url = image_url or self._build_image_data_url(image_base64)
        if not data_url:
            return {
                "items": [],
                "provider": "local",
                "message": "缺少图片输入，无法调用视觉识别。",
            }

        messages = build_visual_recognition_messages(
            catalog_lines=get_catalog_prompt_lines(),
            image_url=data_url,
            hint_text=hint_text,
            yolo_reference=yolo_reference,
        )
        data = self._zhipu_chat_completion(
            messages,
            model=self.config.zhipu_vision_model,
            model_kind="image",
            max_tokens=1200,
            retry_on_rate_limit=False,
        )
        result = {
            "items": self._normalize_recognition_items(data.get("items") or []),
            "provider": self._ai_provider(data),
            "scene_summary": data.get("scene_summary"),
            "message": "已通过 AI 视觉模型完成识别，请在保存前确认份量。",
        }
        return self._copy_ai_meta(result, data)

    def _analyze_with_zhipu(self, payload: dict[str, Any]) -> dict[str, Any]:
        messages = [
            {
                "role": "system",
                "content": (
                    "你是中文营养分析助手。请基于用户当餐或当天数据，输出简洁、可执行、"
                    "适合中老年与慢病人群的建议。不要诊断疾病。"
                    "请同时给出 0-100 的营养评分，综合考虑总量目标、蛋白/脂肪/碳水供能结构。"
                    "请严格返回 JSON 对象，不要输出解释。"
                ),
            },
            {
                "role": "user",
                "content": (
                    "请根据下面 JSON 给出营养总结。\n"
                    "返回格式必须是 JSON 对象，结构如下："
                    '{"score":0,"summary":"","strengths":[""],"risks":[""],"next_actions":[""]}\n'
                    f"{json.dumps(self._prepare_for_json(payload), ensure_ascii=False)}"
                ),
            },
        ]
        result = self._zhipu_chat_completion(
            messages,
            model=self.config.zhipu_text_model,
            model_kind="text",
            max_tokens=900,
            response_format_type="json_object",
        )
        return self._copy_ai_meta(self._normalize_analysis_result(result, payload), result)

    def _ai_available(self, pool_kind: str) -> bool:
        return self.ai_gateway.is_available(pool_kind)

    @staticmethod
    def _ai_provider(result: dict[str, Any]) -> str:
        meta = result.get("_meta_ai") if isinstance(result, dict) else None
        return str(meta.get("provider") or "zhipu") if isinstance(meta, dict) else "zhipu"


__all__ = ["AIService"]
