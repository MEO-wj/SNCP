"""后台专用认证服务。

独立 Web 管理后台使用与 App 不同的 audience 签发短期 Access Token，
刷新令牌保存在 HttpOnly Cookie 中，由 /api/admin/auth 路径下的接口轮换。
只有具备 admin 或 webmaster 角色的账号才能建立后台会话。
"""

from __future__ import annotations

import base64
import logging
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from typing import Any
from uuid import UUID, uuid4

import jwt

from backend.config import Config
from backend.models.auth import Session, User
from backend.repository.user_repository import NotFoundError, UserRepository
from backend.services.auth_service import AuthMetadata, AuthService
from backend.services.exceptions import UnauthorizedError, ValidationError

#: 后台 Access Token 的 audience，与 App Token（aud=app）相互隔离。
ADMIN_AUDIENCE = "admin"
APP_AUDIENCE = "app"


@dataclass
class AdminSessionResult:
    access_token: str
    refresh_token: str
    user: User


class AdminAuthService:
    """后台会话：登录校验角色、签发短期令牌、按 Cookie 轮换刷新会话。"""

    ADMIN_ROLES = {"admin", "webmaster"}

    def __init__(
        self,
        cfg: Config,
        repo: UserRepository,
        auth_service: AuthService | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self.cfg = cfg
        self.repo = repo
        self.auth_service = auth_service or AuthService(cfg, repo, logger=logger)
        self.log = logger or logging.getLogger(__name__)

    def login(self, identifier: str, password: str, meta: AuthMetadata) -> AdminSessionResult:
        """复用账号密码校验，验证成功后强制检查管理员角色。"""
        result = self.auth_service.login(identifier, password, meta)
        self._require_admin_role(result.user)
        return self._issue_tokens(result.user, meta)

    def refresh(self, refresh_token: str, meta: AuthMetadata) -> AdminSessionResult:
        """轮换后台刷新会话，并在角色被撤销时拒绝续期。"""
        token = (refresh_token or "").strip()
        if not token:
            # 无 Cookie 即无会话，按未授权处理（前端据此跳转登录页）
            raise UnauthorizedError("refresh token missing")

        hashed = self._hash_refresh_token(token)
        try:
            session = self.repo.get_session_by_hash(hashed)
        except NotFoundError as exc:
            raise UnauthorizedError("session not found") from exc

        if session.revoked_at is not None:
            raise UnauthorizedError("session revoked")
        if datetime.now(timezone.utc) > session.expires_at:
            raise UnauthorizedError("session expired")

        try:
            user = self.repo.get_by_id(session.user_id)
        except NotFoundError as exc:
            raise UnauthorizedError("user missing") from exc

        self._require_admin_role(user)
        self.repo.revoke_session(session.id)
        return self._issue_tokens(user, meta)

    def logout(self, refresh_token: str) -> None:
        token = (refresh_token or "").strip()
        if not token:
            raise ValidationError("refresh token missing")
        hashed = self._hash_refresh_token(token)
        try:
            session = self.repo.get_session_by_hash(hashed)
        except NotFoundError:
            return
        self.repo.revoke_session(session.id)

    def parse_access_token(self, token: str) -> dict[str, Any]:
        """校验后台 Access Token，仅接受 admin audience。"""
        if not token:
            raise UnauthorizedError("token missing")
        try:
            payload = jwt.decode(
                token,
                self.cfg.auth_jwt_secret,
                algorithms=["HS256"],
                audience=ADMIN_AUDIENCE,
                options={"require": ["exp", "iat", "sub", "aud"]},
            )
        except jwt.ExpiredSignatureError as exc:
            raise UnauthorizedError("token expired") from exc
        except jwt.PyJWTError as exc:
            raise UnauthorizedError("token invalid") from exc
        return payload

    def _require_admin_role(self, user: User) -> None:
        if not self.ADMIN_ROLES.intersection(set(user.roles or [])):
            raise UnauthorizedError("admin role required")

    def _issue_tokens(self, user: User, meta: AuthMetadata) -> AdminSessionResult:
        access_token = self._sign_access_token(user)
        refresh_token, session = self._generate_refresh_token(user, meta)
        self.repo.create_session(session)
        return AdminSessionResult(access_token=access_token, refresh_token=refresh_token, user=user)

    def _sign_access_token(self, user: User) -> str:
        now = datetime.now(timezone.utc)
        payload = {
            "aud": ADMIN_AUDIENCE,
            "sub": str(user.id),
            "name": user.display_name,
            "roles": user.roles,
            "phone": user.phone,
            "iat": int(now.timestamp()),
            "exp": int((now + self._access_ttl()).timestamp()),
        }
        return jwt.encode(payload, self.cfg.auth_jwt_secret, algorithm="HS256")

    def _generate_refresh_token(self, user: User, meta: AuthMetadata) -> tuple[str, Session]:
        raw_bytes = os.urandom(48)
        raw_token = base64.urlsafe_b64encode(raw_bytes).decode("ascii").rstrip("=")

        now = datetime.now(timezone.utc)
        session = Session(
            id=uuid4(),
            user_id=user.id,
            refresh_token_sha=self._hash_refresh_token(raw_token),
            expires_at=now + self._refresh_ttl(),
            user_agent=meta.user_agent,
            ip=meta.ip,
            revoked_at=None,
            created_at=now,
        )
        return raw_token, session

    def _hash_refresh_token(self, token: str) -> str:
        key = self.cfg.auth_refresh_hash_key or ""
        digest = sha256(f"{key}{token}".encode("utf-8")).digest()
        return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")

    def _access_ttl(self) -> timedelta:
        return self.cfg.admin_access_token_ttl or timedelta(minutes=15)

    def _refresh_ttl(self) -> timedelta:
        return self.cfg.admin_refresh_token_ttl or timedelta(hours=8)


__all__ = ["AdminAuthService", "AdminSessionResult", "ADMIN_AUDIENCE", "APP_AUDIENCE"]
