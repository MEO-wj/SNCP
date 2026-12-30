"""本地自训练 69 类菜品模型识别服务。

仅依赖本地权重 ai_end/models/full_uec69.pt，不调用任何外部识图 API。
识别后按标准配方换算每 100g 营养，返回前端可编辑的识别结果结构。
"""

from __future__ import annotations

import base64
import io
import threading
from pathlib import Path
from typing import Any

import requests
from PIL import Image

from ai_end.services.dish_nutrition import estimate_by_model_class

MODEL_PATH = Path(__file__).resolve().parents[1] / "models" / "full_uec69.pt"
_CONF_THRESHOLD = 0.25
_MAX_DETECTIONS = 5
_lock = threading.Lock()
_model: Any | None = None


def _load_model() -> Any:
    global _model
    if _model is None:
        if not MODEL_PATH.is_file():
            raise FileNotFoundError(f"本地菜品模型不存在: {MODEL_PATH}")
        from ultralytics import YOLO

        _model = YOLO(str(MODEL_PATH))
    return _model


def _decode_image(image_base64: str | None, image_url: str | None) -> Image.Image | None:
    payload: bytes | None = None
    if image_base64:
        raw = image_base64.split(",", 1)[-1] if image_base64.startswith("data:") else image_base64
        payload = base64.b64decode(raw)
    elif image_url and image_url.startswith(("http://", "https://")):
        response = requests.get(image_url, timeout=15)
        response.raise_for_status()
        payload = response.content
    if not payload:
        return None
    with Image.open(io.BytesIO(payload)) as image:
        return image.convert("RGB")


def _round_bbox(xyxy: list[float]) -> list[float]:
    """将归一化坐标保留 4 位小数，便于前端按图片比例定位检测框。"""
    return [round(float(value), 4) for value in xyxy]


def _build_item(class_id: int, confidence: float, bbox: list[float]) -> dict[str, Any] | None:
    try:
        nutrition = estimate_by_model_class(class_id)
    except KeyError:
        return None
    dish_id = nutrition["dish_id"]
    name = nutrition["name_zh"]
    grams = float(nutrition["grams"])
    low_confidence = "识别置信度较低" in str(nutrition.get("note") or "")
    return {
        "name": name,
        "food_name": name,
        "canonical_name": dish_id,
        "display_name": name,
        "category": "dish",
        "food_category": "菜品",
        "confidence": round(float(confidence), 3),
        "weight_g": grams,
        "source": "local-yolo",
        "nutrition": {k: v for k, v in nutrition["per_100g"].items() if k not in nutrition["incomplete"]},
        "matched": True,
        "bbox": _round_bbox(bbox),
        "notes": f"本地 69 类菜品模型识别；份量按标准配方默认 {grams:.0f}g，可点击重量调整" + ("；该菜品识别置信度较低" if low_confidence else ""),
    }


def recognize(image_base64: str | None = None, image_url: str | None = None) -> dict[str, Any]:
    """返回与 AIService.recognize_foods 一致的结果结构。"""
    image = _decode_image(image_base64, image_url)
    if image is None:
        return {"items": [], "provider": "local-yolo", "message": "未收到可识别的图片。"}
    image_size = {"image_width": image.width, "image_height": image.height}
    try:
        model = _load_model()
    except Exception as exc:
        return {
            "items": [],
            "provider": "local-yolo",
            "message": f"本地模型加载失败: {exc}",
            **image_size,
        }

    with _lock:
        result = model.predict(
            source=image,
            imgsz=640,
            conf=_CONF_THRESHOLD,
            iou=0.45,
            device="cpu",
            max_det=_MAX_DETECTIONS,
            verbose=False,
        )[0]
    boxes = getattr(result, "boxes", None)
    if boxes is None or len(boxes) == 0:
        return {
            "items": [],
            "provider": "local-yolo",
            "message": "本地模型没有识别到 69 类内的菜品，可换一张更清晰的餐食照片或降低识别阈值。",
            "scene_summary": "",
            **image_size,
        }
    class_ids = boxes.cls.cpu().tolist()
    confidences = boxes.conf.cpu().tolist()
    normalized_boxes = boxes.xyxyn.cpu().tolist()
    detections = sorted(
        zip(class_ids, confidences, normalized_boxes),
        key=lambda triple: float(triple[1]),
        reverse=True,
    )
    items: list[dict[str, Any]] = []
    for class_id, confidence, xyxy in detections:
        item = _build_item(int(class_id), float(confidence), list(xyxy))
        if item:
            items.append(item)
    names = [item["name"] for item in items]
    return {
        "items": items,
        "provider": "local-yolo",
        "message": f"已使用本地 69 类菜品模型识别到 {len(items)} 道菜。",
        "scene_summary": "、".join(names),
        **image_size,
    }


__all__ = ["recognize"]
