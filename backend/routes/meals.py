from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone

from flask import Blueprint, jsonify, request

from ai_end.services.food_catalog_service import exact_food_id
from ai_end.services.dish_nutrition import list_dishes
from backend.repository.meal_repository import MealRepository
from backend.routes.auth import login_required
from backend.services.cache_service import bump_user_state_version
from backend.services.nutrition_service import sum_nutrition
from backend.utils.request_context import get_request_user_id
from backend.utils.timezone_context import (
    get_request_local_date,
    local_date_span_to_utc_range,
    resolve_request_tzinfo,
    to_local_date,
)

bp = Blueprint("meals", __name__)
_DISH_IDS = {d["name_zh"]: d["dish_id"] for d in list_dishes()}

meal_repo = MealRepository()

VALID_MEAL_TYPES = {"breakfast", "lunch", "dinner", "snack"}


@bp.get("/trend")
@login_required
def meal_trend():
    user_id = get_request_user_id(request)
    if not user_id:
        return jsonify({"error": "用户信息缺失"}), 400

    today = get_request_local_date(request)
    tz = resolve_request_tzinfo(request)
    try:
        week = int(request.args.get("week", "0"))
        if week < 0:
            raise ValueError
        end = today - timedelta(weeks=week)
        start = end - timedelta(days=6)
        bounds = local_date_span_to_utc_range(start, end, tz)
    except (ValueError, OverflowError):
        return jsonify({"error": "请指定有效的历史周数"}), 400

    # 按客户端时区切日。夏令时切换时，一个本地日未必有 24 小时。
    groups = defaultdict(list)
    for row in meal_repo.trend_items(user_id, *bounds):
        groups[to_local_date(row["eaten_at"], tz)].append(row)

    def summarize(totals: dict[str, float]) -> dict[str, float]:
        return {k: round(totals[k], 2) for k in ("calories", "protein", "fat", "carbs")}

    days = []
    for offset in range(7):
        day = start + timedelta(days=offset)
        items = groups[day]
        totals = sum_nutrition(items)
        meals_by_id: dict[int, dict] = {}
        for item in items:
            meal_id = item["meal_id"]
            eaten_at = item["eaten_at"]
            meal = meals_by_id.setdefault(
                meal_id,
                {
                    "meal_id": meal_id,
                    "meal_type": item.get("meal_type") or "snack",
                    "eaten_at": eaten_at.isoformat(),
                    "local_time": eaten_at.astimezone(tz).strftime("%H:%M"),
                    "note": item.get("note"),
                    "items": [],
                },
            )
            weight_g = item.get("weight_g")
            meal["items"].append(
                {
                    "food_id": item.get("food_id"),
                    "food_name": item.get("food_name"),
                    "food_category": item.get("food_category"),
                    "weight_g": float(weight_g) if weight_g is not None else None,
                    "source": item.get("source"),
                    "nutrition": item.get("nutrition") or {},
                }
            )
        records = []
        for meal in sorted(meals_by_id.values(), key=lambda entry: (entry["eaten_at"], entry["meal_id"])):
            meal_totals = sum_nutrition(meal["items"])
            meal["totals"] = summarize(meal_totals)
            records.append(meal)
        days.append({
            "date": day.isoformat(),
            "meals": len(meals_by_id),
            "totals": summarize(totals) if items else None,
            "records": records,
        })
    return jsonify({"days": days})


@bp.delete("")
@login_required
def delete_meals():
    user_id = get_request_user_id(request)
    if not user_id:
        return jsonify({"error": "用户信息缺失"}), 400
    data = request.get_json(silent=True)
    ids = data.get("meal_ids") if isinstance(data, dict) else None
    if not isinstance(ids, list) or not ids:
        return jsonify({"error": "请选择要删除的餐食记录"}), 400
    if any(type(mid) is not int or not 0 < mid < 2**63 for mid in ids):
        return jsonify({"error": "餐食记录编号无效"}), 400
    meal_ids = sorted(set(ids))
    if not meal_repo.delete_meals(user_id, meal_ids):
        return jsonify({"error": "记录已变化，本次未删除，请刷新后重新选择"}), 409
    bump_user_state_version(user_id)
    return jsonify({"deleted": len(meal_ids)})


def _infer_meal_type(local_hour: int) -> str:
    """旧客户端未指定餐次时，按用户本地时间归类。"""
    if local_hour < 10:
        return "breakfast"
    if local_hour < 15:
        return "lunch"
    if local_hour < 17:
        return "snack"
    if local_hour < 22:
        return "dinner"
    return "snack"


@bp.route("", methods=["POST"])
@login_required
def create_meal():
    user_id = get_request_user_id(request)
    if not user_id:
        return jsonify({"error": "用户信息缺失"}), 400

    data = request.get_json(silent=True) or {}
    request_tz = resolve_request_tzinfo(request)
    eaten_at_raw = data.get("eaten_at")
    if eaten_at_raw:
        try:
            eaten_at = datetime.fromisoformat(eaten_at_raw)
        except ValueError:
            return jsonify({"error": "eaten_at 格式应为 ISO8601"}), 400
        if eaten_at.tzinfo is None:
            eaten_at = eaten_at.replace(tzinfo=request_tz)
    else:
        eaten_at = datetime.now(request_tz)
    eaten_at = eaten_at.astimezone(timezone.utc)
    meal_type = data.get("meal_type")
    if meal_type is None:
        meal_type = _infer_meal_type(eaten_at.astimezone(request_tz).hour)
    elif not isinstance(meal_type, str) or meal_type not in VALID_MEAL_TYPES:
        return jsonify({"error": "请选择有效的餐次"}), 400

    client_request_id = data.get("client_request_id")
    if client_request_id is not None and not isinstance(client_request_id, str):
        return jsonify({"error": "client_request_id 必须为字符串"}), 400
    client_request_id = (client_request_id or "").strip() or None

    items = data.get("items") or []
    if not isinstance(items, list):
        return jsonify({"error": "items 必须是数组"}), 400

    normalized_items: list[dict[str, object]] = []
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("food_name"), str):
            return jsonify(error="请填写食物名称"), 400
        name = item["food_name"].strip()
        if not name:
            return jsonify(error="请填写食物名称"), 400
        food_id = _DISH_IDS.get(name) if item.get("source") == "local-yolo" else exact_food_id(name)
        normalized_items.append(
            {
                "food_id": food_id or _DISH_IDS.get(name),
                "food_name": name,
                "food_category": item.get("food_category"),
                "weight_g": item.get("weight_g"),
                "source": item.get("source"),
                "nutrition": item.get("nutrition") or {},
            }
        )

    meal_id, created = meal_repo.create_meal(
        user_id=user_id,
        meal_type=meal_type,
        eaten_at=eaten_at,
        client_request_id=client_request_id,
        note=data.get("note"),
        items=normalized_items,
    )
    bump_user_state_version(user_id)
    return jsonify({"meal_id": meal_id, "created": created}), 201 if created else 200
