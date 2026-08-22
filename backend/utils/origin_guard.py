"""后台 Origin 校验。

后台写接口除 JWT 之外还必须校验来源，防止跨站请求伪造。
- 原生 App 请求没有 Origin 头，直接放行；
- 同源请求（Nginx 反代 /api 时 Origin 与 Host 一致）直接放行；
- 跨源请求必须命中 ADMIN_ALLOWED_ORIGINS 配置。
"""

from __future__ import annotations

from urllib.parse import urlsplit

from flask import request
from werkzeug.exceptions import Forbidden

from backend.config import Config


def check_admin_origin(cfg: Config, req=request) -> None:
    origin = req.headers.get("Origin")
    if not origin:
        return
    try:
        if urlsplit(origin).netloc == req.host:
            return
    except ValueError:
        pass
    if origin.rstrip("/") not in cfg.admin_allowed_origins:
        raise Forbidden(description="不允许的来源")


__all__ = ["check_admin_origin"]
