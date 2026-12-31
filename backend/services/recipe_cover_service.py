from __future__ import annotations

import base64
import binascii
import hashlib
import io
import re
import tempfile
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from PIL import Image, ImageOps


MAX_COVER_BYTES = 6 * 1024 * 1024
UPLOAD_DIR = Path(__file__).resolve().parents[1] / "static" / "uploads" / "recipe-covers"
UPLOAD_PATH = "/static/uploads/recipe-covers/"
DATA_URL_PATTERN = re.compile(r"^data:(image/(?:jpeg|jpg|png|webp));base64,(.+)$", re.IGNORECASE | re.DOTALL)
MIME_EXTENSIONS = {
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}


def is_recipe_cover_data_url(value: Any) -> bool:
    return isinstance(value, str) and value.strip().lower().startswith("data:image/")


def compress_recipe_cover(raw: bytes) -> bytes:
    """解码后重编码，移除外站元数据。限制像素数以控制解压后的内存占用。"""
    try:
        with Image.open(io.BytesIO(raw), formats=("JPEG", "PNG", "WEBP")) as original:
            if original.width * original.height > 20_000_000 or getattr(original, "is_animated", False):
                raise ValueError("封面像素过大或为动图")
            original.thumbnail((1200, 1200), Image.Resampling.LANCZOS)
            image = ImageOps.exif_transpose(original)
            if image.has_transparency_data:
                rgba = image.convert("RGBA")
                image = Image.new("RGB", rgba.size, "white")
                image.paste(rgba, mask=rgba.getchannel("A"))
            else:
                image = image.convert("RGB")
            for quality in (82, 70, 58):
                output = io.BytesIO()
                image.save(output, "JPEG", quality=quality, optimize=True)
                if output.tell() <= 512 * 1024:
                    return output.getvalue()
            raise ValueError("封面压缩后仍过大")
    except (Image.DecompressionBombError, OSError, SyntaxError) as exc:
        raise ValueError("封面无法解码") from exc


def save_crawled_cover(data: bytes) -> str:
    """相同压缩结果共用文件，临时文件与目标同卷，避免客户端读到半张图。"""
    filename = hashlib.sha256(data).hexdigest() + ".jpg"
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    target = UPLOAD_DIR / filename
    if not target.exists():
        with tempfile.NamedTemporaryFile(dir=UPLOAD_DIR, delete=False) as temp:
            path = Path(temp.name)
            try:
                temp.write(data)
                temp.close()
                path.replace(target)
            finally:
                path.unlink(missing_ok=True)
    return UPLOAD_PATH + filename


def normalize_recipe_cover_url(value: Any, public_base_url: str) -> str | None:
    cover_url = str(value or "").strip()
    if not cover_url:
        return None
    # 两端通过各自的 API 地址解析本地封面，避免反向代理的内网地址泄漏到响应中。
    if cover_url.startswith(UPLOAD_PATH):
        return cover_url
    if cover_url.startswith("data:"):
        return cover_url
    if cover_url.startswith("http://") or cover_url.startswith("https://"):
        parsed = urlparse(cover_url)
        if parsed.hostname in {"localhost", "127.0.0.1", "10.0.2.2"} and parsed.path.startswith("/static/uploads/"):
            return f"{public_base_url.rstrip('/')}{parsed.path}"
        return cover_url
    if cover_url.startswith("/"):
        return f"{public_base_url.rstrip('/')}{cover_url}"
    return cover_url


def prepare_recipe_cover_payload(payload: dict[str, Any], public_base_url: str) -> dict[str, Any]:
    next_payload = dict(payload)
    cover_url = str(next_payload.get("cover_url") or "").strip()
    if is_recipe_cover_data_url(cover_url):
        next_payload["cover_url"] = store_recipe_cover_data_url(cover_url, public_base_url)
    elif cover_url:
        next_payload["cover_url"] = cover_url
    elif "cover_url" in next_payload:
        next_payload["cover_url"] = None
    return next_payload


def store_recipe_cover_data_url(data_url: str, public_base_url: str) -> str:
    matched = DATA_URL_PATTERN.match(data_url.strip())
    if not matched:
        raise ValueError("封面图片格式不支持，请使用 JPG、PNG 或 WebP 图片。")

    mime_type = matched.group(1).lower()
    extension = MIME_EXTENSIONS.get(mime_type)
    if not extension:
        raise ValueError("封面图片格式不支持，请使用 JPG、PNG 或 WebP 图片。")

    try:
        image_bytes = base64.b64decode(matched.group(2), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("封面图片数据无效，请重新选择图片。") from exc

    if len(image_bytes) > MAX_COVER_BYTES:
        raise ValueError("封面图片过大，请选择 6MB 以内的图片。")

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid.uuid4().hex}.{extension}"
    target = UPLOAD_DIR / filename
    target.write_bytes(image_bytes)
    return UPLOAD_PATH + filename


__all__ = [
    "compress_recipe_cover",
    "save_crawled_cover",
    "is_recipe_cover_data_url",
    "normalize_recipe_cover_url",
    "prepare_recipe_cover_payload",
    "store_recipe_cover_data_url",
]
