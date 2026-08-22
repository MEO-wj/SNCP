"""后台专用认证路由：登录、会话查询、刷新与退出。

刷新令牌只通过 HttpOnly Cookie 传递，路径限制在 /api/admin/auth，
App 无法读取该 Cookie；Access Token 仅保存在 Web 前端内存中。
"""

from __future__ import annotations

import logging
from typing import Any

from flask import Blueprint, jsonify, make_response, request

from backend.config import Config
from backend.repository.user_repository import UserRepository
from backend.services.admin_auth_service import AdminAuthService
from backend.services.auth_service import AuthMetadata, AuthService
from backend.services.exceptions import InvalidCredentialsError, UnauthorizedError, ValidationError
from backend.utils.origin_guard import check_admin_origin

bp = Blueprint("admin_auth", __name__)

config = Config()
logger = logging.getLogger(__name__)
user_repo = UserRepository()
auth_service = AuthService(config, user_repo, logger=logger)
admin_auth_service = AdminAuthService(config, user_repo, auth_service=auth_service, logger=logger)

REFRESH_COOKIE_NAME = "sncp_admin_refresh"
REFRESH_COOKIE_PATH = "/api/admin/auth"


def _auth_metadata() -> AuthMetadata:
    return AuthMetadata(
        user_agent=request.headers.get("User-Agent"),
        ip=request.headers.get("X-Real-IP") or request.remote_addr,
    )


def _bearer_token() -> str | None:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        return auth_header.split(" ", 1)[1]
    return None


def _role_labels(roles: list[str] | None) -> list[str]:
    # 站长权限已隐含管理权限，身份标签只显示最高级一项。
    role_set = set(roles or [])
    if "webmaster" in role_set:
        return ["站长"]
    if "admin" in role_set:
        return ["管理员"]
    return ["成员"]


def _admin_payload(user) -> dict[str, Any]:
    return {
        "id": str(user.id),
        "phone": user.phone,
        "display_name": user.display_name,
        "roles": user.roles,
        "role_labels": _role_labels(user.roles),
        "avatar_url": user.avatar_data or None,
    }


def _set_refresh_cookie(resp, token: str) -> None:
    resp.set_cookie(
        REFRESH_COOKIE_NAME,
        token,
        max_age=int(config.admin_refresh_token_ttl.total_seconds()),
        httponly=True,
        samesite="Lax",
        secure=config.admin_cookie_secure,
        path=REFRESH_COOKIE_PATH,
    )


def _clear_refresh_cookie(resp) -> None:
    resp.set_cookie(REFRESH_COOKIE_NAME, "", expires=0, httponly=True, samesite="Lax", path=REFRESH_COOKIE_PATH)


@bp.route("/login", methods=["POST"])
def login():
    check_admin_origin(config, request)
    data = request.get_json(force=True, silent=True) or {}
    identifier = str(data.get("phone") or data.get("account") or data.get("username") or "").strip()
    password = str(data.get("password") or "")

    try:
        result = admin_auth_service.login(identifier, password, _auth_metadata())
    except ValidationError as exc:
        return jsonify({"error": str(exc)}), 400
    except InvalidCredentialsError:
        return jsonify({"error": "账号或密码错误"}), 401
    except UnauthorizedError:
        # 账号存在但非管理员：不得先签发后台令牌再由前端隐藏页面。
        return jsonify({"error": "仅管理员或站长可登录后台"}), 403
    except Exception as exc:  # pragma: no cover
        logger.exception("admin login failed")
        return jsonify({"error": f"登录失败: {exc}"}), 500

    resp = make_response(
        jsonify(
            {
                "access_token": result.access_token,
                "token_type": "bearer",
                "expires_in": int(config.admin_access_token_ttl.total_seconds()),
                "user": _admin_payload(result.user),
            }
        ),
        200,
    )
    _set_refresh_cookie(resp, result.refresh_token)
    return resp


@bp.route("/session", methods=["GET"])
def session():
    token = _bearer_token()
    try:
        claims = admin_auth_service.parse_access_token(token or "")
    except UnauthorizedError:
        return jsonify({"error": "未授权访问"}), 401

    return (
        jsonify(
            {
                "user": {
                    "id": claims.get("sub"),
                    "display_name": claims.get("name"),
                    "phone": claims.get("phone"),
                    "roles": claims.get("roles") or [],
                    "role_labels": _role_labels(claims.get("roles") or []),
                },
                "permissions": {
                    "can_manage_roles": "webmaster" in set(claims.get("roles") or []),
                },
            }
        ),
        200,
    )


@bp.route("/refresh", methods=["POST"])
def refresh():
    check_admin_origin(config, request)
    token = request.cookies.get(REFRESH_COOKIE_NAME)
    try:
        result = admin_auth_service.refresh(token or "", _auth_metadata())
    except ValidationError as exc:
        return jsonify({"error": str(exc)}), 400
    except UnauthorizedError:
        return jsonify({"error": "刷新令牌无效或已过期"}), 401
    except Exception as exc:  # pragma: no cover
        logger.exception("admin refresh failed")
        return jsonify({"error": f"刷新失败: {exc}"}), 500

    resp = make_response(
        jsonify(
            {
                "access_token": result.access_token,
                "token_type": "bearer",
                "expires_in": int(config.admin_access_token_ttl.total_seconds()),
                "user": _admin_payload(result.user),
            }
        ),
        200,
    )
    _set_refresh_cookie(resp, result.refresh_token)
    return resp


@bp.route("/logout", methods=["POST"])
def logout():
    check_admin_origin(config, request)
    token = request.cookies.get(REFRESH_COOKIE_NAME)
    try:
        admin_auth_service.logout(token or "")
    except ValidationError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:  # pragma: no cover
        logger.exception("admin logout failed")
        return jsonify({"error": f"登出失败: {exc}"}), 500

    resp = make_response(jsonify({"message": "已登出"}), 200)
    _clear_refresh_cookie(resp)
    return resp


__all__ = ["bp"]
