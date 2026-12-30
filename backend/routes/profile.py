"""用户健康档案接口。"""

from __future__ import annotations

import math

from flask import Blueprint, jsonify, request

from backend.repository.profile_repository import ProfileRepository
from backend.routes.auth import login_required
from backend.services.cache_service import bump_user_state_version
from backend.utils.avatar import resolve_avatar
from backend.utils.request_context import get_request_user_id

bp = Blueprint("profile", __name__)
profile_repo = ProfileRepository()


@bp.route("", methods=["GET"])
@login_required
def get_profile():
    user_id = get_request_user_id(request)
    if not user_id:
        return jsonify({"error": "用户信息缺失"}), 400
    profile = profile_repo.get_profile(user_id)
    return jsonify({"profile": profile or {}}), 200


@bp.route("", methods=["PUT"])
@login_required
def update_profile():
    user_id = get_request_user_id(request)
    if not user_id:
        return jsonify({"error": "用户信息缺失"}), 400
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify(error="档案必须是对象"), 400
    for key in ("allergies", "blocked_foods", "chronic_conditions", "taste_preferences"):
        if key in data:
            values = data[key]
            if not isinstance(values, list) or any(not isinstance(v, str) for v in values):
                return jsonify(error="过敏原、忌口、慢病及口味须分别填写文本列表"), 400
            data[key] = [v.strip() for v in values if v.strip()]
    fields = {"calories", "protein", "fat", "carbs", "fiber", "sodium", "sugar"}
    for key in ("nutrition_targets", "nutrition_limits"):
        values = data.get(key, {})
        if not isinstance(values, dict) or any(
            k not in fields or type(v) not in (int, float) or not (0 < v < 1e9 and math.isfinite(v))
            for k, v in values.items()
        ):
            return jsonify({"error": "营养目标和上限须为有效正数"}), 400
    prior = {}
    if ("nutrition_targets" in data) != ("nutrition_limits" in data):
        prior = profile_repo.get_profile(user_id) or {}
    limits = data.get("nutrition_limits", prior.get("nutrition_limits", {}))
    targets = data.get("nutrition_targets", prior.get("nutrition_targets", {}))
    if any(value > limits.get(key, float("inf")) for key, value in targets.items()):
        return jsonify({"error": "每日目标不能超过上限"}), 400
    profile = profile_repo.upsert_profile(user_id, data)
    bump_user_state_version(user_id)
    avatar = resolve_avatar(user_id, profile.get("gender"), profile.pop("avatar_data", None))
    return jsonify({"profile": profile, "avatar_url": avatar}), 200

