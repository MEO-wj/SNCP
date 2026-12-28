"""管理员配置接口。"""

from __future__ import annotations

from uuid import UUID

from flask import Blueprint, jsonify, request

from backend.config import Config
from backend.repository.app_update_repository import AppUpdateRepository
from backend.repository.admin_dashboard_repository import AdminDashboardRepository
from backend.repository.health_rule_repository import HealthRuleRepository
from backend.repository.profile_repository import ProfileRepository
from backend.repository.recipe_repository import RecipeRepository
from backend.repository.recipe_source_repository import RecipeSourceRepository
from backend.repository.user_repository import NotFoundError, UserRepository
from backend.routes.auth import admin_required, webmaster_required
from backend.services.app_update_service import AppUpdateService
from backend.services.ai_channel_service import AiChannelService
from backend.services.ai_gateway_service import AiGatewayService
from backend.services.recommendation_agent import RecommendationAgent
from backend.utils.origin_guard import check_admin_origin
from backend.utils.request_context import get_request_user_id
from backend.utils.timezone_context import resolve_request_tzinfo

bp = Blueprint("admin", __name__)
config = Config()
rule_repo = HealthRuleRepository()
dashboard_repo = AdminDashboardRepository()
profile_repo = ProfileRepository()
user_repo = UserRepository()
app_update_service = AppUpdateService(config, AppUpdateRepository())
ai_channel_service = AiChannelService(config)
recipe_source_repo = RecipeSourceRepository()
recipe_repo = RecipeRepository()
recommendation_agent = RecommendationAgent(recipe_repo=recipe_repo, source_repo=recipe_source_repo)


def _user_role_labels(roles: list[str] | None) -> list[str]:
    # 站长权限已隐含管理权限，身份标签只显示最高级一项。
    role_set = set(roles or [])
    if "webmaster" in role_set:
        return ["站长"]
    if "admin" in role_set:
        return ["管理员"]
    return ["成员"]


@bp.route("/overview", methods=["GET"])
@admin_required
def get_overview():
    try:
        days = int(request.args.get("days") or 7)
    except (TypeError, ValueError):
        days = 7
    try:
        users_limit = int(request.args.get("users_limit") or 10)
    except (TypeError, ValueError):
        users_limit = 10
    snapshot = dashboard_repo.get_dashboard_snapshot(
        days=days,
        users_limit=users_limit,
        users_offset=0,
        request_tz=resolve_request_tzinfo(request),
    )
    return jsonify(snapshot), 200


@bp.route("/users", methods=["GET"])
@admin_required
def list_admin_users():
    try:
        page = int(request.args.get("page") or 1)
    except (TypeError, ValueError):
        page = 1
    try:
        page_size = int(request.args.get("page_size") or 20)
    except (TypeError, ValueError):
        page_size = 20
    payload = dashboard_repo.list_users_page(
        keyword=request.args.get("q"),
        role=request.args.get("role"),
        active_from=request.args.get("active_from"),
        active_to=request.args.get("active_to"),
        page=page,
        page_size=page_size,
        request_tz=resolve_request_tzinfo(request),
    )
    return jsonify(payload), 200


@bp.route("/dashboard", methods=["GET"])
@admin_required
def get_dashboard():
    try:
        days = int(request.args.get("days") or 7)
    except (TypeError, ValueError):
        days = 7
    try:
        users_limit = int(request.args.get("users_limit") or 10)
    except (TypeError, ValueError):
        users_limit = 10
    snapshot = dashboard_repo.get_dashboard_snapshot(
        days=days,
        users_limit=users_limit,
        users_offset=0,
        request_tz=resolve_request_tzinfo(request),
    )
    return jsonify(snapshot), 200


@bp.route("/dashboard/users", methods=["GET"])
@admin_required
def get_dashboard_users():
    try:
        limit = int(request.args.get("limit") or 10)
    except (TypeError, ValueError):
        limit = 10
    try:
        offset = int(request.args.get("offset") or 0)
    except (TypeError, ValueError):
        offset = 0
    payload = dashboard_repo.get_dashboard_users(limit=limit, offset=offset)
    return jsonify(payload), 200


@bp.route("/users/<user_id>", methods=["GET"])
@admin_required
def get_admin_user_detail(user_id: str):
    try:
        target_user_id = UUID(user_id)
    except ValueError:
        return jsonify({"error": "用户不存在"}), 404

    user = dashboard_repo.get_user_detail(target_user_id)
    if not user:
        return jsonify({"error": "用户不存在"}), 404

    claims = getattr(request, "auth_claims", {}) or {}
    viewer_roles = claims.get("roles") or []
    target_roles = user.get("roles") or []
    can_promote_to_admin = (
        "webmaster" in set(viewer_roles)
        and "webmaster" not in set(target_roles)
        and "admin" not in set(target_roles)
    )
    can_revoke_admin = (
        "webmaster" in set(viewer_roles)
        and "webmaster" not in set(target_roles)
        and "admin" in set(target_roles)
    )

    return (
        jsonify(
            {
                "user": {
                    **user,
                    "role_labels": _user_role_labels(target_roles),
                },
                "profile": profile_repo.get_profile(target_user_id) or {},
                "permissions": {
                    "viewer_can_manage_roles": "webmaster" in set(viewer_roles),
                    "can_promote_to_admin": can_promote_to_admin,
                    "can_revoke_admin": can_revoke_admin,
                },
            }
        ),
        200,
    )


@bp.route("/users/<user_id>/promote-admin", methods=["PUT"])
@webmaster_required
def promote_admin_user(user_id: str):
    check_admin_origin(config)
    try:
        target_user_id = UUID(user_id)
    except ValueError:
        return jsonify({"error": "用户不存在"}), 404

    try:
        user = user_repo.get_by_id(target_user_id)
    except NotFoundError:
        return jsonify({"error": "用户不存在"}), 404

    role_set = set(user.roles or [])
    if "webmaster" in role_set:
        return jsonify({"error": "站长账号无需设置为管理员"}), 400

    if "admin" not in role_set:
        user_repo.update_roles(user.id, list({*role_set, "admin"}))
        user = user_repo.get_by_id(user.id)

    return (
        jsonify(
            {
                "user": {
                    "id": str(user.id),
                    "roles": user.roles,
                    "role_labels": _user_role_labels(user.roles),
                },
                "message": "已设置为管理员",
            }
        ),
        200,
    )


@bp.route("/users/<user_id>/revoke-admin", methods=["PUT"])
@webmaster_required
def revoke_admin_user(user_id: str):
    check_admin_origin(config)
    try:
        target_user_id = UUID(user_id)
    except ValueError:
        return jsonify({"error": "用户不存在"}), 404

    try:
        user = user_repo.get_by_id(target_user_id)
    except NotFoundError:
        return jsonify({"error": "用户不存在"}), 404

    role_set = set(user.roles or [])
    if "webmaster" in role_set:
        return jsonify({"error": "站长账号不可撤销管理员权限"}), 400

    if "admin" in role_set:
        next_roles = [role for role in user.roles if role != "admin"]
        user_repo.update_roles(user.id, next_roles)
        user = user_repo.get_by_id(user.id)

    return (
        jsonify(
            {
                "user": {
                    "id": str(user.id),
                    "roles": user.roles,
                    "role_labels": _user_role_labels(user.roles),
                },
                "message": "已撤销管理员权限",
            }
        ),
        200,
    )


@bp.route("/health_rules", methods=["GET"])
@admin_required
def list_health_rules():
    rules = rule_repo.list_rules()
    return jsonify({"rules": rules}), 200


@bp.route("/app-update", methods=["GET"])
@admin_required
def get_app_update_settings():
    return jsonify(app_update_service.get_admin_settings_payload(external_download_url=True)), 200


@bp.route("/app-update", methods=["PUT"])
@admin_required
def save_app_update_settings():
    check_admin_origin(config)
    data = request.get_json(silent=True) or {}
    try:
        payload = app_update_service.save_admin_settings(
            data,
            updated_by=get_request_user_id(request),
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:  # pragma: no cover
        return jsonify({"error": f"保存更新配置失败: {exc}"}), 500
    return jsonify(payload), 200


@bp.route("/app-update/revoke", methods=["POST"])
@admin_required
def revoke_app_update_release():
    check_admin_origin(config)
    try:
        payload = app_update_service.revoke_current_release(
            updated_by=get_request_user_id(request),
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:  # pragma: no cover
        return jsonify({"error": f"撤销更新失败: {exc}"}), 500
    return jsonify(payload), 200


@bp.route("/health_rules", methods=["POST"])
@admin_required
def upsert_health_rule():
    check_admin_origin(config)
    data = request.get_json(silent=True) or {}
    tag = (data.get("tag") or "").strip()
    if not tag:
        return jsonify({"error": "tag 必填"}), 400
    rule = rule_repo.upsert_rule(tag, data.get("forbidden_foods") or [], data.get("tips") or [])
    return jsonify({"rule": rule}), 201


@bp.route("/health_rules/<int:rule_id>", methods=["DELETE"])
@admin_required
def delete_health_rule(rule_id: int):
    check_admin_origin(config)
    deleted = rule_repo.delete_rule(rule_id)
    if not deleted:
        return jsonify({"error": "规则不存在"}), 404
    return jsonify({"deleted": True}), 200


@bp.route("/ai/channels", methods=["GET"])
@admin_required
def list_ai_channels():
    try:
        return jsonify(ai_channel_service.overview()), 200
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 503


@bp.route("/ai/channels", methods=["POST"])
@admin_required
def create_ai_channel():
    check_admin_origin(config)
    try:
        channel = ai_channel_service.create_channel(request.get_json(silent=True) or {}, get_request_user_id(request))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        return jsonify({"error": f"创建渠道失败: {exc}"}), 500
    return jsonify({"channel": channel}), 201


@bp.route("/ai/channels/<int:channel_id>", methods=["PATCH"])
@admin_required
def update_ai_channel(channel_id: int):
    check_admin_origin(config)
    try:
        ai_channel_service.update_channel(channel_id, request.get_json(silent=True) or {}, get_request_user_id(request))
    except LookupError as exc:
        return jsonify({"error": str(exc)}), 404
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"updated": True}), 200


@bp.route("/ai/channels/<int:channel_id>", methods=["DELETE"])
@admin_required
def delete_ai_channel(channel_id: int):
    check_admin_origin(config)
    try:
        deleted = ai_channel_service.delete_channel(channel_id, get_request_user_id(request))
    except LookupError as exc:
        return jsonify({"error": str(exc)}), 404
    return jsonify({"deleted": True, "channel": deleted}), 200


@bp.route("/ai/channels/<int:channel_id>/credential", methods=["PUT"])
@admin_required
def rotate_ai_channel_credential(channel_id: int):
    check_admin_origin(config)
    credential = str((request.get_json(silent=True) or {}).get("credential") or "")
    try:
        ai_channel_service.rotate_credential(channel_id, credential, get_request_user_id(request))
    except LookupError as exc:
        return jsonify({"error": str(exc)}), 404
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"updated": True}), 200


@bp.route("/ai/channels/<int:channel_id>/test", methods=["POST"])
@admin_required
def test_ai_channel(channel_id: int):
    check_admin_origin(config)
    data = request.get_json(silent=True) or {}
    try:
        deployment_id = int(data["deployment_id"]) if data.get("deployment_id") else None
        result = ai_channel_service.test_channel(channel_id, deployment_id)
    except (ValueError, LookupError) as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        return jsonify({"error": f"渠道测试失败: {exc}"}), 502
    return jsonify(result), 200


@bp.route("/ai/channels/<int:channel_id>/models/discover", methods=["POST"])
@admin_required
def discover_ai_channel_models(channel_id: int):
    check_admin_origin(config)
    try:
        result = ai_channel_service.discover_models(channel_id)
    except LookupError as exc:
        return jsonify({"error": str(exc)}), 404
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        return jsonify({"error": f"读取上游模型失败: {AiGatewayService.safe_error(exc)}"}), 502
    return jsonify(result), 200


@bp.route("/ai/channels/test-all", methods=["POST"])
@admin_required
def test_all_ai_channels():
    check_admin_origin(config)
    try:
        data = request.get_json(silent=True) or {}
        result = ai_channel_service.test_all_channels(data.get("pool_kind"))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        return jsonify({"error": f"批量测试失败: {exc}"}), 500
    return jsonify(result), 200


@bp.route("/ai/pools/<pool_kind>", methods=["PUT"])
@admin_required
def save_ai_pool(pool_kind: str):
    check_admin_origin(config)
    try:
        ai_channel_service.save_pool(pool_kind, (request.get_json(silent=True) or {}).get("deployments"), get_request_user_id(request))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"updated": True}), 200


@bp.route("/ai/pools/<pool_kind>", methods=["GET"])
@admin_required
def get_ai_pool(pool_kind: str):
    if pool_kind not in {"text", "vision", "embedding"}:
        return jsonify({"error": "pool_kind 仅支持 text、vision 或 embedding"}), 400
    channels = ai_channel_service.overview()["channels"]
    deployments = [item for channel in channels for item in channel["deployments"] if item["pool_kind"] == pool_kind]
    return jsonify({"pool_kind": pool_kind, "deployments": deployments}), 200


@bp.route("/ai/usage", methods=["GET"])
@admin_required
def get_ai_pool_usage():
    try:
        days = int(request.args.get("days") or 30)
    except ValueError:
        days = 30
    return jsonify(ai_channel_service.repository.get_usage(days)), 200


@bp.route("/recipe_sources", methods=["GET"])
@admin_required
def list_recipe_sources():
    return jsonify({"sources": recipe_source_repo.list_sources()}), 200


@bp.route("/recipe_sources", methods=["POST"])
@admin_required
def create_recipe_source():
    check_admin_origin(config)
    try:
        source = recipe_source_repo.create_source(request.get_json(silent=True) or {}, get_request_user_id(request))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"source": source}), 201


@bp.route("/recipe_sources/<int:source_id>", methods=["PATCH"])
@admin_required
def update_recipe_source(source_id: int):
    check_admin_origin(config)
    try:
        source = recipe_source_repo.update_source(source_id, request.get_json(silent=True) or {})
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if not source:
        return jsonify({"error": "来源不存在"}), 404
    return jsonify({"source": source}), 200


@bp.route("/recipe_sources/<int:source_id>", methods=["DELETE"])
@admin_required
def delete_recipe_source(source_id: int):
    check_admin_origin(config)
    if not recipe_source_repo.delete_source(source_id):
        return jsonify({"error": "来源不存在"}), 404
    return jsonify({"deleted": True}), 200


@bp.route("/recipe_sources/<int:source_id>/crawl", methods=["POST"])
@admin_required
def crawl_recipe_source(source_id: int):
    check_admin_origin(config)
    data = request.get_json(silent=True) or {}
    try:
        keyword = str(data.get("keyword") or "").strip() or None
        limit = max(1, min(int(data.get("limit") or 5), 10))
        result = recommendation_agent.crawl_sources([source_id], keyword=keyword, limit=limit)
    except Exception as exc:
        return jsonify({"error": f"抓取失败: {exc}"}), 500
    return jsonify(result), 200


@bp.route("/recipe_sources/crawl_all", methods=["POST"])
@admin_required
def crawl_all_recipe_sources():
    check_admin_origin(config)
    data = request.get_json(silent=True) or {}
    try:
        keyword = str(data.get("keyword") or "").strip() or None
        limit = max(1, min(int(data.get("limit") or 5), 10))
        result = recommendation_agent.crawl_sources(None, keyword=keyword, limit=limit)
    except Exception as exc:
        return jsonify({"error": f"抓取失败: {exc}"}), 500
    return jsonify(result), 200


@bp.route("/recipes/reindex", methods=["POST"])
@admin_required
def reindex_recipe_embeddings():
    check_admin_origin(config)
    recipes = recipe_repo.list_recipes(scope="server")
    count = recommendation_agent.index.sync(recipes, recommendation_agent._embed_fn())
    return jsonify({"indexed": count}), 200
