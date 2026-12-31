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
from backend.services.admin_auth_service import ADMIN_AUDIENCE
from backend.services.cache_service import bump_global_recipe_library_version
from backend.services import update_files
from backend.services.app_update_service import AppUpdateService
from backend.services.ai_channel_service import AiChannelService
from backend.services.ai_gateway_service import AiGatewayService
from backend.services.recommendation_agent import RecommendationAgent
from backend.services import cook1cook_review, cook1cook_service, cook1cook_tools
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
recommendation_agent = RecommendationAgent(recipe_repo=recipe_repo)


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


@bp.post("/app-update/upload")
@admin_required
def upload_update_file():
    check_admin_origin(config)
    request.max_content_length = update_files.MAX_FILE + 1024 * 1024
    file = request.files.get("file")
    if not file:
        return jsonify(error="请选择 APK 或 HBC 文件"), 400
    try:
        return jsonify(update_files.store_upload(config.app_update_android_release_dir, file)), 201
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    except OSError:
        return jsonify(error="无法保存更新文件，请检查发布目录权限和磁盘空间"), 500


@bp.route("/app-update/hbc", methods=["PUT", "DELETE"])
@admin_required
def update_hbc():
    check_admin_origin(config)
    data = request.get_json(silent=True)
    if request.method == "PUT" and not isinstance(data, dict):
        return jsonify(error="缺少热更新信息"), 400
    try:
        update_files.publish_hbc(
            config.app_update_android_release_dir, data if request.method == "PUT" else None,
        )
        return jsonify(hbc=update_files.hbc_status(config.app_update_android_release_dir))
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    except OSError:
        return jsonify(error="无法更新热发布记录，请检查发布目录权限"), 500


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


@bp.route("/ai/channels/<int:channel_id>/deployments", methods=["PUT"])
@admin_required
def save_ai_channel_deployments(channel_id: int):
    check_admin_origin(config)
    try:
        ai_channel_service.save_channel_deployments(
            channel_id,
            (request.get_json(silent=True) or {}).get("deployments"),
            get_request_user_id(request),
        )
    except LookupError as exc:
        return jsonify({"error": str(exc)}), 404
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        return jsonify({"error": f"保存模型部署失败: {exc}"}), 500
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
        result = ai_channel_service.test_all_channels(data.get("capability"))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        return jsonify({"error": f"批量测试失败: {exc}"}), 500
    return jsonify(result), 200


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


@bp.patch("/recipe_sources/<int:source_id>")
@admin_required
def update_recipe_source(source_id: int):
    check_admin_origin(config)
    if request.auth_claims.get("aud") != ADMIN_AUDIENCE:
        return jsonify(error="请使用管理后台会话"), 403
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or set(payload) != {"enabled"} or type(payload["enabled"]) is not bool:
        return jsonify(error="固定来源只允许切换启用状态"), 400
    source = recipe_source_repo.set_enabled(source_id, payload["enabled"])
    if not source:
        return jsonify(error="来源不存在"), 404
    return jsonify(source=source)


@bp.route("/recipe_sources/cook1cook/backfill", methods=["POST"], defaults={"operation": "cook1cook_backfill"})
@bp.route("/recipe_sources/cook1cook/today", methods=["POST"], defaults={"operation": "cook1cook_update_today"})
@bp.route("/recipe_sources/cook1cook/agent", methods=["POST"], defaults={"operation": "agent"})
@admin_required
def cook1cook_submit(operation: str):
    check_admin_origin(config)
    if request.auth_claims.get("aud") != ADMIN_AUDIENCE:
        return jsonify(error="请使用管理后台会话"), 403
    payload = request.get_json(silent=True) if request.data else {}
    try:
        if operation == "agent":
            if not isinstance(payload, dict) or set(payload) != {"message"}:
                raise ValueError("请仅提供管理指令 message")
            result = cook1cook_tools.assistant(payload["message"], AiGatewayService(config))
        else:
            result = cook1cook_tools.dispatch(operation, payload)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except RuntimeError:
        return jsonify({"error": "文字模型或工具路由不可用"}), 503
    return jsonify(result), 202 if result["status"] in ("queued", "running") else 200


@bp.route("/recipe_sources/cook1cook/jobs/latest", defaults={"job_id": None})
@bp.route("/recipe_sources/cook1cook/jobs/<int:job_id>", methods=["GET", "POST"])
@admin_required
def cook1cook_job(job_id: int | None):
    if request.auth_claims.get("aud") != ADMIN_AUDIENCE:
        return jsonify(error="请使用管理后台会话"), 403
    if job_id is None:
        return jsonify(cook1cook_service.latest_job() or {})
    if request.method == "POST":
        check_admin_origin(config)
        data = request.get_json(silent=True)
        try:
            return jsonify(cook1cook_service.control(job_id, data.get("action") if isinstance(data, dict) else None))
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
    job = cook1cook_service.get_job(job_id)
    if not job:
        return jsonify({"error": "采集任务不存在"}), 404
    return jsonify(job), 200


@bp.route("/recipe_sources/cook1cook/reviews", methods=["GET", "POST"], defaults={"review_id": None})
@bp.route("/recipe_sources/cook1cook/reviews/<int:review_id>", methods=["PATCH"])
@admin_required
def cook1cook_reviews(review_id: int | None):
    if request.auth_claims.get("aud") != ADMIN_AUDIENCE:
        return jsonify(error="请使用管理后台会话"), 403
    try:
        if request.method == "GET":
            return jsonify(cook1cook_review.page(int(request.args.get("limit", 20)), int(request.args.get("offset", 0))))
        check_admin_origin(config)
        if request.method == "PATCH":
            from backend.routes.recipes import _recipe_input
            return jsonify(recipe=cook1cook_review.edit(review_id, _recipe_input(allow_cover=False)))
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ValueError("请指定审核动作和编号")
        return jsonify(cook1cook_review.decide(data.get("action"), data.get("ids"), get_request_user_id(request)))
    except ValueError as exc:
        return jsonify(error=str(exc)), 400


@bp.route("/recipes/reindex", methods=["POST"])
@admin_required
def reindex_recipe_embeddings():
    check_admin_origin(config)
    recipes = recipe_repo.list_recipes(scope="server")
    count = recommendation_agent.reindex(recipes)
    bump_global_recipe_library_version()
    return jsonify({"indexed": count}), 200
