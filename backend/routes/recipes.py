"""食谱接口。"""

from __future__ import annotations

from flask import Blueprint, jsonify, request

from backend.repository.recipe_repository import RecipeRepository
from backend.repository.recommendation_repository import favorite_ids, interact
from backend.utils.request_context import get_request_user_id
from backend.routes.auth import login_required
from backend.services.cache_service import bump_global_recipe_library_version
from backend.services.recipe_cover_service import (
    is_recipe_cover_data_url,
    normalize_recipe_cover_url,
    prepare_recipe_cover_payload,
    store_recipe_cover_data_url,
)

bp = Blueprint("recipes", __name__)
recipe_repo = RecipeRepository()


def _resolve_scope(default: str = "all") -> str | None:
    scope = request.args.get("scope")
    if scope is None:
        data = request.get_json(silent=True) or {}
        scope = data.get("scope")
    if scope is None or not str(scope).strip():
        return default
    normalized = str(scope).strip().lower()
    return normalized if normalized in {"all", "server"} else None


def _request_is_admin() -> bool:
    claims = getattr(request, "auth_claims", {}) or {}
    roles = claims.get("roles") or []
    return "admin" in roles or "webmaster" in roles


def _public_base_url() -> str:
    return request.host_url.rstrip("/")


def _coerce_recipe_id(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _normalize_recipe_for_response(recipe: dict) -> dict:
    normalized = dict(recipe)
    cover_url = normalized.get("cover_url")
    if is_recipe_cover_data_url(cover_url):
        try:
            stored_cover_url = store_recipe_cover_data_url(str(cover_url), _public_base_url())
            normalized["cover_url"] = normalize_recipe_cover_url(stored_cover_url, _public_base_url())
            recipe_id = _coerce_recipe_id(normalized.get("id"))
            if recipe_id is not None:
                recipe_repo.update_cover_url(recipe_id, stored_cover_url)
        except ValueError:
            normalized["cover_url"] = None
    else:
        normalized["cover_url"] = normalize_recipe_cover_url(cover_url, _public_base_url())
    return normalized


def _normalize_recipes_for_response(recipes: list[dict]) -> list[dict]:
    return [_normalize_recipe_for_response(recipe) for recipe in recipes]


def _recipe_input(*, allow_cover=True):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValueError("请传入食谱对象")
    if "name" in data:
        if not isinstance(data["name"], str) or not data["name"].strip():
            raise ValueError("食谱名不能为空")
        data["name"] = data["name"].strip()
    for key in ("aliases", "tags", "suitable_for", "cooking_methods", "flavors", "textures",
                "meal_types", "allergens", "steps"):
        if key in data:
            values = data[key]
            if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
                raise ValueError(f"{key} 须为文本列表")
            data[key] = [v.strip() for v in values if v.strip()]
    if data.get("nutrition_basis", "unknown") not in ("unknown", "per_recipe", "per_100g", "per_serving"):
        raise ValueError("营养计量依据无效")
    for key in ("servings", "serving_g"):
        value = data.get(key)
        if value is not None and (type(value) not in (int, float) or not 0 < value < 1e9):
            raise ValueError("份数和每份重量必须为正数")
    nutrition = data.get("nutrition", {})
    if not isinstance(nutrition, dict) or any(
        type(v) not in (float, int) or not 0 <= v < 1e9 for v in nutrition.values()
    ):
        raise ValueError("营养含量须为非负数，未知请留空")
    items = data.get("ingredients", [])
    if not isinstance(items, list) or not all(
        isinstance(i, dict) and isinstance(i.get("name"), str) and i["name"].strip()
        and i.get("role", "main") in ("main", "other")
        and (i.get("weight_g") is None or (type(i["weight_g"]) in (int, float) and 0 <= i["weight_g"] < 1e9))
        for i in items
    ):
        raise ValueError("食材名称、主辅料或重量格式无效")
    for item in items:
        if item.get("food_id") is not None and not isinstance(item["food_id"], str):
            raise ValueError("标准食材编号无效")
    if "ingredients" in data or "allergens" in data:
        data.setdefault("allergens_verified", False)
    if type(data.get("allergens_verified", False)) is not bool:
        raise ValueError("请明确过敏原核实状态")
    if not allow_cover:
        data.pop("cover_url", None)
        return data
    return prepare_recipe_cover_payload(data, _public_base_url())


@bp.route("", methods=["GET"])
@login_required
def list_recipes():
    keyword = request.args.get("keyword")
    tag = request.args.get("tag")
    scope = _resolve_scope("all")
    if scope is None:
        return jsonify({"error": "scope 仅支持 all 或 server"}), 400
    recipes = recipe_repo.list_recipes(keyword=keyword, tag=tag, scope=scope)
    return jsonify({"recipes": _normalize_recipes_for_response(recipes)}), 200


@bp.route("", methods=["POST"])
@login_required
def create_recipe():
    if not _request_is_admin():
        return jsonify({"error": "需要管理员权限"}), 403
    try:
        data = _recipe_input()
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if not data.get("name"):
        return jsonify({"error": "name 必填"}), 400

    scope = _resolve_scope("server")
    if scope != "server":
        return jsonify({"error": "写入仅支持 scope=server"}), 400

    recipe, created = recipe_repo.create_recipe(data)
    if created:
        bump_global_recipe_library_version()
    return jsonify({"recipe": _normalize_recipe_for_response(recipe), "created": created}), 201 if created else 200


@bp.route("/<int:recipe_id>", methods=["PUT"])
@login_required
def update_recipe(recipe_id: int):
    scope = _resolve_scope("server")
    if scope != "server":
        return jsonify({"error": "写入仅支持 scope=server"}), 400
    if not _request_is_admin():
        return jsonify({"error": "需要管理员权限"}), 403

    try:
        data = _recipe_input()
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    recipe = recipe_repo.update_recipe(recipe_id, data)
    if not recipe:
        return jsonify({"error": "食谱不存在"}), 404
    bump_global_recipe_library_version()
    return jsonify({"recipe": _normalize_recipe_for_response(recipe)}), 200


@bp.route("/<int:recipe_id>", methods=["DELETE"])
@login_required
def delete_recipe(recipe_id: int):
    scope = _resolve_scope("server")
    if scope != "server":
        return jsonify({"error": "写入仅支持 scope=server"}), 400
    if not _request_is_admin():
        return jsonify({"error": "需要管理员权限"}), 403

    deleted = recipe_repo.delete_recipe(recipe_id)
    if not deleted:
        return jsonify({"error": "食谱不存在"}), 404
    bump_global_recipe_library_version()
    return jsonify({"deleted": True}), 200


@bp.get("/<int(signed=True):recipe_id>")
@login_required
def get_recipe(recipe_id):
    rows = recipe_repo.by_ids([recipe_id]) if abs(recipe_id) < 2**63 else []
    if not rows:
        return jsonify(error="食谱不存在"), 404
    return jsonify(recipe=_normalize_recipe_for_response(rows[0]))


@bp.get("/favorites")
@login_required
def favorite_recipes():
    ids = favorite_ids(get_request_user_id(request))
    return jsonify(recipes=_normalize_recipes_for_response(recipe_repo.by_ids(ids)))


@bp.route("/<recipe_id>/interest", methods=["POST", "PUT", "DELETE"])
@login_required
def recipe_interest(recipe_id):
    # 内置食谱使用负编号，不能用默认无符号路由转换器。
    rid = _coerce_recipe_id(recipe_id)
    if not rid or abs(rid) >= 2**63 or not recipe_repo.by_ids([rid]):
        return jsonify(error="食谱不存在"), 404
    action = {"POST": "click", "PUT": "favorite", "DELETE": "remove"}[request.method]
    return jsonify(favorite=interact(get_request_user_id(request), rid, action))


@bp.get("/refill/<int:job_id>")
@login_required
def refill_status(job_id):
    from backend.routes.ai import meal_repo, profile_repo, recommendation_agent, rule_repo
    from backend.services.recommendation_workflow import preview_page
    known = request.args.getlist("cover", type=int)
    if len(known) > 6 or any(not 0 < rid < 2**63 for rid in known):
        return jsonify(error="预览封面编号无效"), 400
    result = preview_page(get_request_user_id(request), job_id, recommendation_agent,
                          profile_repo, rule_repo, meal_repo, known)
    if result is None:
        return jsonify(error="任务不存在或已过期"), 404
    response = jsonify(result)
    response.headers["Cache-Control"] = "private, no-store"
    return response
