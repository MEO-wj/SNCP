from __future__ import annotations

from datetime import date, datetime, timedelta, timezone, tzinfo
from typing import Any
from uuid import UUID

from backend.db import db_session
from backend.utils.avatar import resolve_avatar
from backend.utils.timezone_context import local_date_span_to_utc_range, local_day_to_utc_range, to_local_date


class AdminDashboardRepository:
    def log_ai_usage(
        self,
        user_id: UUID | None,
        *,
        endpoint: str,
        provider: str,
        model_name: str,
        model_kind: str,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        total_tokens: int = 0,
        channel_id: int | None = None,
        deployment_id: int | None = None,
        latency_ms: int | None = None,
        request_id: str | None = None,
    ) -> None:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO ai_usage_logs (
                    user_id, endpoint, provider, model_name, model_kind,
                    prompt_tokens, completion_tokens, total_tokens,
                    channel_id, deployment_id, latency_ms, request_id
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    user_id,
                    endpoint,
                    provider,
                    model_name,
                    model_kind,
                    max(int(prompt_tokens or 0), 0),
                    max(int(completion_tokens or 0), 0),
                    max(int(total_tokens or 0), 0),
                    channel_id,
                    deployment_id,
                    max(int(latency_ms or 0), 0),
                    request_id,
                ),
            )
            conn.commit()

    def get_dashboard_snapshot(
        self,
        days: int = 7,
        users_limit: int = 10,
        users_offset: int = 0,
        request_tz: tzinfo = timezone.utc,
    ) -> dict[str, Any]:
        requested_days = int(days if days is not None else 7)
        safe_limit = max(int(users_limit or 10), 1)
        safe_offset = max(int(users_offset or 0), 0)
        today_local = datetime.now(request_tz).date()
        today_start_utc, _ = local_day_to_utc_range(today_local, request_tz)
        active_since_local = today_local - timedelta(days=29)
        active_since_utc, _ = local_day_to_utc_range(active_since_local, request_tz)
        if requested_days <= 0:
            chart_start_day = self._get_ai_usage_start_day(request_tz) or today_local
            safe_days = (today_local - chart_start_day).days + 1
        else:
            safe_days = max(requested_days, 1)
            chart_start_day = today_local - timedelta(days=safe_days - 1)

        token_usage = self._get_token_usage(today_start_utc)
        model_usage = self._get_model_usage()
        route_models = self._get_route_models()
        total_users = self._count_total_users()
        users = self._list_users(safe_limit, safe_offset)

        return {
            "summary": {
                "total_users": total_users,
                "active_users_30d": self._count_active_users_since(active_since_utc),
                "daily_active_users": self._count_active_users_since(today_start_utc),
                "ai_calls_total": self._count_ai_calls(),
                "ai_calls_today": self._count_ai_calls(today_start_utc),
            },
            "tokens": {
                kind: {
                    "used_total": token_usage.get(kind, {}).get("used_total", 0),
                    "used_today": token_usage.get(kind, {}).get("used_today", 0),
                    "call_total": token_usage.get(kind, {}).get("call_total", 0),
                    "call_today": token_usage.get(kind, {}).get("call_today", 0),
                    "primary_model": route_models.get(kind, [{}])[0].get("upstream_model", "") if route_models.get(kind) else "",
                    "routing_models": route_models.get(kind, []),
                    "models": model_usage.get(kind, []),
                }
                for kind in ("text", "image", "embedding")
            },
            "daily_model_usage": self._get_daily_model_usage(chart_start_day, safe_days, request_tz),
            "usage_range": {
                "mode": "all" if requested_days <= 0 else "days",
                "days": safe_days,
                "start": chart_start_day.isoformat(),
                "end": today_local.isoformat(),
            },
            "users": users,
            "users_meta": {
                "limit": safe_limit,
                "offset": safe_offset,
                "returned": len(users),
                "has_more": safe_offset + len(users) < total_users,
            },
        }

    def get_dashboard_users(self, limit: int = 10, offset: int = 0) -> dict[str, Any]:
        safe_limit = max(int(limit or 10), 1)
        safe_offset = max(int(offset or 0), 0)
        total_users = self._count_total_users()
        users = self._list_users(safe_limit, safe_offset)
        return {
            "users": users,
            "users_meta": {
                "limit": safe_limit,
                "offset": safe_offset,
                "returned": len(users),
                "has_more": safe_offset + len(users) < total_users,
                "total_users": total_users,
            },
        }

    def list_users_page(
        self,
        *,
        keyword: str | None = None,
        role: str | None = None,
        active_from: str | None = None,
        active_to: str | None = None,
        page: int = 1,
        page_size: int = 20,
        request_tz: tzinfo = timezone.utc,
    ) -> dict[str, Any]:
        """按关键字、角色和活跃区间筛选用户，返回文档约定的分页结构。"""
        safe_page = max(int(page or 1), 1)
        safe_size = min(max(int(page_size or 20), 1), 100)
        offset = (safe_page - 1) * safe_size

        # WHERE 阶段无法引用 SELECT 别名，活跃区间必须内联同样的计算表达式。
        active_expr = (
            "GREATEST("
            "COALESCE(u.last_login_at, u.created_at), "
            "COALESCE(u.last_seen_at, u.created_at), "
            "COALESCE(ms.last_meal_at, u.created_at), "
            "COALESCE(ai.last_ai_call_at, u.created_at)"
            ")"
        )

        where_clauses: list[str] = []
        params: list[Any] = []
        raw_keyword = (keyword or "").strip()
        if raw_keyword:
            where_clauses.append("(u.display_name ILIKE %s OR u.phone ILIKE %s)")
            pattern = f"%{raw_keyword}%"
            params.extend([pattern, pattern])
        raw_role = (role or "").strip().lower()
        if raw_role in {"admin", "webmaster"}:
            where_clauses.append("%s = ANY(u.roles)")
            params.append(raw_role)
        if active_from:
            try:
                since_utc, _ = local_day_to_utc_range(datetime.fromisoformat(active_from).date(), request_tz)
            except (TypeError, ValueError):
                since_utc = None
            if since_utc is not None:
                where_clauses.append(f"{active_expr} >= %s")
                params.append(since_utc)
        if active_to:
            try:
                _, until_utc = local_day_to_utc_range(datetime.fromisoformat(active_to).date(), request_tz)
            except (TypeError, ValueError):
                until_utc = None
            if until_utc is not None:
                where_clauses.append(f"{active_expr} < %s")
                params.append(until_utc)

        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
        # 计数查询必须带上同样的 JOIN，否则活跃筛选引用的 CTE 别名不存在。
        join_sql = (
            "LEFT JOIN meal_stats ms ON ms.user_id = u.id "
            "LEFT JOIN ai_stats ai ON ai.user_id = u.id"
        )

        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                f"""
                WITH meal_stats AS (
                    SELECT user_id, COUNT(*) AS meal_count, MAX(created_at) AS last_meal_at
                    FROM meals
                    GROUP BY user_id
                ),
                ai_stats AS (
                    SELECT user_id, COUNT(*) AS ai_call_count, MAX(created_at) AS last_ai_call_at
                    FROM ai_usage_logs
                    GROUP BY user_id
                )
                SELECT COUNT(*) AS total
                FROM users u
                {join_sql}
                {where_sql}
                """,
                params,
            )
            total = int((cur.fetchone() or {}).get("total") or 0)

            cur.execute(
                f"""
                WITH meal_stats AS (
                    SELECT user_id, COUNT(*) AS meal_count, MAX(created_at) AS last_meal_at
                    FROM meals
                    GROUP BY user_id
                ),
                ai_stats AS (
                    SELECT user_id, COUNT(*) AS ai_call_count, MAX(created_at) AS last_ai_call_at
                    FROM ai_usage_logs
                    GROUP BY user_id
                )
                SELECT
                    u.id,
                    u.display_name,
                    u.phone,
                    u.roles,
                    u.avatar_data,
                    (SELECT gender FROM health_profiles WHERE user_id = u.id) AS gender,
                    u.created_at,
                    u.last_login_at,
                    COALESCE(ms.meal_count, 0) AS meal_count,
                    COALESCE(ai.ai_call_count, 0) AS ai_call_count,
                    {active_expr} AS last_active_at
                FROM users u
                {join_sql}
                {where_sql}
                ORDER BY
                    CASE
                        WHEN 'webmaster' = ANY(u.roles) THEN 0
                        WHEN 'admin' = ANY(u.roles) THEN 1
                        ELSE 2
                    END ASC,
                    last_active_at DESC,
                    u.created_at DESC
                LIMIT %s OFFSET %s
                """,
                [*params, safe_size, offset],
            )
            rows = cur.fetchall()

        items: list[dict[str, Any]] = []
        for row in rows:
            items.append(
                {
                    "id": str(row.get("id") or ""),
                    "display_name": row.get("display_name") or "",
                    "phone": row.get("phone") or "",
                    "roles": row.get("roles") or [],
                    "role_labels": self._role_labels(row.get("roles") or []),
                    "avatar_url": resolve_avatar(row["id"], row.get("gender"), row.get("avatar_data")),
                    "created_at": self._to_iso(row.get("created_at")),
                    "last_login_at": self._to_iso(row.get("last_login_at")),
                    "last_active_at": self._to_iso(row.get("last_active_at")),
                    "meal_count": int(row.get("meal_count") or 0),
                    "ai_call_count": int(row.get("ai_call_count") or 0),
                }
            )
        return {
            "items": items,
            "pagination": {
                "page": safe_page,
                "page_size": safe_size,
                "total": total,
                "has_more": offset + len(items) < total,
            },
        }

    def _get_token_usage(self, today_start_utc: datetime) -> dict[str, dict[str, Any]]:
        usage: dict[str, dict[str, Any]] = {
            "text": {
                "used_total": 0,
                "used_today": 0,
                "call_total": 0,
                "call_today": 0,
            },
            "image": {
                "used_total": 0,
                "used_today": 0,
                "call_total": 0,
                "call_today": 0,
            },
            "embedding": {
                "used_total": 0,
                "used_today": 0,
                "call_total": 0,
                "call_today": 0,
            },
        }
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    model_kind,
                    COALESCE(SUM(total_tokens), 0) AS used_total,
                    COUNT(*) AS call_total,
                    COALESCE(SUM(CASE WHEN created_at >= %s THEN total_tokens ELSE 0 END), 0) AS used_today,
                    COUNT(*) FILTER (WHERE created_at >= %s) AS call_today
                FROM ai_usage_logs
                GROUP BY model_kind
                """,
                (today_start_utc, today_start_utc),
            )
            rows = cur.fetchall()
        for row in rows:
            kind = self._normalize_model_kind(row.get("model_kind"))
            if kind not in usage:
                continue
            usage[kind] = {
                "used_total": int(row.get("used_total") or 0),
                "used_today": int(row.get("used_today") or 0),
                "call_total": int(row.get("call_total") or 0),
                "call_today": int(row.get("call_today") or 0),
            }

        return usage

    def _get_model_usage(self) -> dict[str, list[dict[str, Any]]]:
        """按模型汇总本地已记录的真实 Token 与调用次数，供环形图展示。"""
        usage: dict[str, list[dict[str, Any]]] = {"text": [], "image": [], "embedding": []}
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT model_kind, model_name, provider,
                       COALESCE(SUM(prompt_tokens), 0) AS prompt_tokens,
                       COALESCE(SUM(completion_tokens), 0) AS completion_tokens,
                       COALESCE(SUM(total_tokens), 0) AS token_total,
                       COUNT(*) AS call_total
                FROM ai_usage_logs
                GROUP BY model_kind, model_name, provider
                ORDER BY COALESCE(SUM(total_tokens), 0) DESC, COUNT(*) DESC
                """
            )
            rows = cur.fetchall()

        for row in rows:
            kind = self._normalize_model_kind(row.get("model_kind"))
            if not kind:
                continue
            model_name = str(row.get("model_name") or "未知模型")
            provider = self._normalize_provider(row.get("provider"), model_name)
            usage[kind].append(
                {
                    "model_key": self._model_usage_key(kind, provider, model_name),
                    "model_name": model_name,
                    "provider": provider,
                    "model_kind": kind,
                    "prompt_tokens": int(row.get("prompt_tokens") or 0),
                    "completion_tokens": int(row.get("completion_tokens") or 0),
                    "token_total": int(row.get("token_total") or 0),
                    "call_total": int(row.get("call_total") or 0),
                }
            )
        return usage

    def _get_route_models(self) -> dict[str, list[dict[str, Any]]]:
        """返回当前启用的号池路由；总览只展示真实配置，不回退到旧版固定模型。"""
        routes: dict[str, list[dict[str, Any]]] = {"text": [], "image": [], "embedding": []}
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT d.capabilities, d.upstream_model, d.display_name, d.priority, d.weight,
                       d.cooldown_until, c.id AS channel_id, c.name AS channel_name,
                       c.provider_type, c.status AS channel_status
                FROM ai_deployments d
                JOIN ai_channels c ON c.id = d.channel_id
                WHERE d.enabled AND c.enabled
                  AND c.credential_ciphertext IS NOT NULL
                  AND c.credential_nonce IS NOT NULL
                ORDER BY d.priority, d.weight DESC, d.id
                """
            )
            rows = cur.fetchall()

        now = datetime.now(timezone.utc)
        for row in rows:
            capabilities = {
                str(item).strip().lower()
                for item in (row.get("capabilities") or [])
                if str(item).strip()
            }
            kinds = [
                kind
                for kind, capability in (("text", "text"), ("image", "vision"), ("embedding", "embedding"))
                if capability in capabilities
            ]
            if not kinds:
                continue
            cooldown_until = row.get("cooldown_until")
            cooling_down = bool(cooldown_until and cooldown_until > now)
            record = {
                "channel_id": int(row["channel_id"]),
                "channel_name": str(row.get("channel_name") or ""),
                "provider_type": str(row.get("provider_type") or ""),
                "upstream_model": str(row.get("upstream_model") or ""),
                "display_name": str(row.get("display_name") or row.get("upstream_model") or ""),
                "priority": int(row.get("priority") or 100),
                "weight": int(row.get("weight") or 100),
                "status": "cooldown" if cooling_down else str(row.get("channel_status") or "untested"),
            }
            for kind in kinds:
                routes[kind].append({**record})
        return routes

    def _count_total_users(self) -> int:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS total FROM users")
            row = cur.fetchone() or {}
        return int(row.get("total") or 0)

    def _count_ai_calls(self, since: datetime | None = None) -> int:
        with db_session() as conn, conn.cursor() as cur:
            if since is None:
                cur.execute("SELECT COUNT(*) AS total FROM ai_usage_logs")
            else:
                cur.execute("SELECT COUNT(*) AS total FROM ai_usage_logs WHERE created_at >= %s", (since,))
            row = cur.fetchone() or {}
        return int(row.get("total") or 0)

    def _count_active_users_since(self, since: datetime) -> int:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*) AS total
                FROM (
                    SELECT id AS user_id FROM users WHERE last_login_at >= %s
                    UNION
                    SELECT id AS user_id FROM users WHERE last_seen_at >= %s
                    UNION
                    SELECT user_id FROM meals WHERE created_at >= %s
                    UNION
                    SELECT user_id FROM ai_usage_logs WHERE created_at >= %s
                ) AS active_users
                """,
                (since, since, since, since),
            )
            row = cur.fetchone() or {}
        return int(row.get("total") or 0)

    def _get_ai_usage_start_day(self, request_tz: tzinfo) -> date | None:
        """返回首条 AI 调用在请求时区中的日期，作为全量历史趋势起点。"""
        with db_session() as conn, conn.cursor() as cur:
            cur.execute("SELECT MIN(created_at) AS first_created_at FROM ai_usage_logs")
            row = cur.fetchone() or {}
        first_created_at = row.get("first_created_at")
        if not isinstance(first_created_at, datetime):
            return None
        return to_local_date(first_created_at, request_tz)

    def _get_daily_model_usage(self, start_day: date, days: int, request_tz: tzinfo) -> list[dict[str, Any]]:
        """按请求时区和模型聚合每日调用次数及真实 Token。"""
        end_day = start_day + timedelta(days=days - 1)
        start_utc, end_utc = local_date_span_to_utc_range(start_day, end_day, request_tz)
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    created_at,
                    model_kind,
                    model_name,
                    provider,
                    total_tokens
                FROM ai_usage_logs
                WHERE created_at >= %s AND created_at < %s
                ORDER BY created_at ASC
                """,
                (start_utc, end_utc),
            )
            rows = cur.fetchall()

        points: list[dict[str, Any]] = []
        for offset in range(days):
            current_day = start_day + timedelta(days=offset)
            points.append(
                {
                    "key": current_day.isoformat(),
                    "label": current_day.strftime("%y/%m/%d" if days > 90 else "%m/%d"),
                    "models": [],
                    "_models_by_key": {},
                }
            )

        point_map = {point["key"]: point for point in points}
        for row in rows:
            created_at = row.get("created_at")
            if not isinstance(created_at, datetime):
                continue
            key = to_local_date(created_at, request_tz).isoformat()
            point = point_map.get(key)
            if not point:
                continue
            model_kind = self._normalize_model_kind(row.get("model_kind"))
            if not model_kind:
                continue
            model_name = str(row.get("model_name") or "未知模型")
            provider = self._normalize_provider(row.get("provider"), model_name)
            model_key = self._model_usage_key(model_kind, provider, model_name)
            model = point["_models_by_key"].setdefault(
                model_key,
                {
                    "model_key": model_key,
                    "model_name": model_name,
                    "provider": provider,
                    "model_kind": model_kind,
                    "call_count": 0,
                    "token_total": 0,
                },
            )
            model["call_count"] += 1
            model["token_total"] += int(row.get("total_tokens") or 0)

        for point in points:
            point["models"] = sorted(
                point.pop("_models_by_key").values(),
                key=lambda item: (-item["token_total"], -item["call_count"], item["model_name"]),
            )
        return points

    @staticmethod
    def _normalize_model_kind(value: Any) -> str:
        kind = str(value or "").strip().lower()
        if kind == "text":
            return "text"
        if kind in {"image", "vision"}:
            return "image"
        if kind == "embedding":
            return "embedding"
        return ""

    @staticmethod
    def _normalize_provider(value: Any, model_name: str) -> str:
        provider = str(value or "").strip().lower()
        model = model_name.lower()
        if provider in {"zhipu", "minimax", "deepseek", "openai", "openai_compatible"}:
            return provider
        if "zhipu" in provider or "bigmodel" in provider or model.startswith("glm-"):
            return "zhipu"
        if "deepseek" in provider or model.startswith("deepseek-"):
            return "deepseek"
        if "minimax" in provider or model.startswith("minimax-"):
            return "minimax"
        if "openai" in provider or model.startswith(("gpt-", "o1", "o3", "o4")):
            return "openai"
        return "openai_compatible"

    @staticmethod
    def _model_usage_key(kind: str, provider: str, model_name: str) -> str:
        return f"{kind}:{provider}:{model_name}"

    def get_user_detail(self, user_id: UUID) -> dict[str, Any] | None:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                """
                WITH meal_stats AS (
                    SELECT user_id, COUNT(*) AS meal_count, MAX(created_at) AS last_meal_at
                    FROM meals
                    GROUP BY user_id
                ),
                ai_stats AS (
                    SELECT user_id, COUNT(*) AS ai_call_count, MAX(created_at) AS last_ai_call_at
                    FROM ai_usage_logs
                    GROUP BY user_id
                )
                SELECT
                    u.id,
                    u.display_name,
                    u.phone,
                    u.roles,
                    u.avatar_data,
                    (SELECT gender FROM health_profiles WHERE user_id = u.id) AS gender,
                    u.created_at,
                    u.last_login_at,
                    COALESCE(ms.meal_count, 0) AS meal_count,
                    COALESCE(ai.ai_call_count, 0) AS ai_call_count,
                    GREATEST(
                        COALESCE(u.last_login_at, u.created_at),
                        COALESCE(u.last_seen_at, u.created_at),
                        COALESCE(ms.last_meal_at, u.created_at),
                        COALESCE(ai.last_ai_call_at, u.created_at)
                    ) AS last_active_at
                FROM users u
                LEFT JOIN meal_stats ms ON ms.user_id = u.id
                LEFT JOIN ai_stats ai ON ai.user_id = u.id
                WHERE u.id = %s
                """,
                (user_id,),
            )
            row = cur.fetchone()

        if not row:
            return None

        return {
            "id": str(row.get("id") or ""),
            "display_name": row.get("display_name") or "",
            "phone": row.get("phone") or "",
            "roles": row.get("roles") or [],
            "avatar_url": resolve_avatar(row["id"], row.get("gender"), row.get("avatar_data")),
            "created_at": self._to_iso(row.get("created_at")),
            "last_login_at": self._to_iso(row.get("last_login_at")),
            "last_active_at": self._to_iso(row.get("last_active_at")),
            "meal_count": int(row.get("meal_count") or 0),
            "ai_call_count": int(row.get("ai_call_count") or 0),
        }

    def _list_users(self, limit: int, offset: int = 0) -> list[dict[str, Any]]:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                """
                WITH meal_stats AS (
                    SELECT user_id, COUNT(*) AS meal_count, MAX(created_at) AS last_meal_at
                    FROM meals
                    GROUP BY user_id
                ),
                ai_stats AS (
                    SELECT user_id, COUNT(*) AS ai_call_count, MAX(created_at) AS last_ai_call_at
                    FROM ai_usage_logs
                    GROUP BY user_id
                )
                SELECT
                    u.id,
                    u.display_name,
                    u.phone,
                    u.roles,
                    u.avatar_data,
                    (SELECT gender FROM health_profiles WHERE user_id = u.id) AS gender,
                    u.created_at,
                    u.last_login_at,
                    COALESCE(ms.meal_count, 0) AS meal_count,
                    COALESCE(ai.ai_call_count, 0) AS ai_call_count,
                    GREATEST(
                        COALESCE(u.last_login_at, u.created_at),
                        COALESCE(u.last_seen_at, u.created_at),
                        COALESCE(ms.last_meal_at, u.created_at),
                        COALESCE(ai.last_ai_call_at, u.created_at)
                    ) AS last_active_at
                FROM users u
                LEFT JOIN meal_stats ms ON ms.user_id = u.id
                LEFT JOIN ai_stats ai ON ai.user_id = u.id
                ORDER BY
                    CASE
                        WHEN 'webmaster' = ANY(u.roles) THEN 0
                        WHEN 'admin' = ANY(u.roles) THEN 1
                        ELSE 2
                    END ASC,
                    last_active_at DESC,
                    u.created_at DESC
                LIMIT %s
                OFFSET %s
                """,
                (limit, offset),
            )
            rows = cur.fetchall()

        users: list[dict[str, Any]] = []
        for row in rows:
            users.append(
                {
                    "id": str(row.get("id") or ""),
                    "display_name": row.get("display_name") or "",
                    "phone": row.get("phone") or "",
                    "roles": row.get("roles") or [],
                    "role_labels": self._role_labels(row.get("roles") or []),
                    "avatar_url": resolve_avatar(row["id"], row.get("gender"), row.get("avatar_data")),
                    "created_at": self._to_iso(row.get("created_at")),
                    "last_login_at": self._to_iso(row.get("last_login_at")),
                    "last_active_at": self._to_iso(row.get("last_active_at")),
                    "meal_count": int(row.get("meal_count") or 0),
                    "ai_call_count": int(row.get("ai_call_count") or 0),
                }
            )
        return users

    @staticmethod
    def _role_labels(roles: list[str] | None) -> list[str]:
        # 站长权限已隐含管理权限，身份标签只显示最高级一项。
        role_set = set(roles or [])
        if "webmaster" in role_set:
            return ["站长"]
        if "admin" in role_set:
            return ["管理员"]
        return ["成员"]

    @staticmethod
    def _to_iso(value: Any) -> str | None:
        if isinstance(value, datetime):
            return value.isoformat()
        return None


__all__ = ["AdminDashboardRepository"]
