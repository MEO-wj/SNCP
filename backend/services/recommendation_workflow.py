"""按请求身份组装画像，分页前复核限制。只允许后台任务写入食谱库。"""
from datetime import timedelta
import hashlib
import json
import logging

from flask import request
from werkzeug.exceptions import BadRequest, Conflict

from ai_end.services.literec_service import TEMPLATE_VERSION
from backend.repository.recommendation_repository import interests
from backend.services import cache_service as orders, cook1cook_service
from backend.utils.timezone_context import (
    get_request_local_date, get_request_timezone_cache_key, local_date_span_to_utc_range,
    resolve_request_tzinfo, to_local_date,
)

logger = logging.getLogger(__name__)


def _meals(repo, user_id, today, lookback):
    tz = resolve_request_tzinfo(request)
    bounds = local_date_span_to_utc_range(today - timedelta(days=lookback), today, tz)
    meals = {}
    for row in repo.trend_items(user_id, *bounds):
        meal = meals.setdefault(row["meal_id"], {
            "days_ago": (today - to_local_date(row["eaten_at"], tz)).days,
            "meal_type": row["meal_type"], "items": [],
        })
        meal["items"].append(row)
    return list(meals.values())


def _query(data):
    try:
        offset = int(data.get("offset", 0))
        limit = int(data.get("recommendation_limit", 16))
        similar = data.get("similar_recipe_id")
        if similar is not None:
            similar = int(similar)
        if not 0 <= offset <= 1000000 or not 1 <= limit <= 64:
            raise ValueError
    except (TypeError, ValueError, OverflowError):
        raise BadRequest("分页参数或食谱编号无效")
    keyword = data.get("keyword") or data.get("query") or ""
    tag = data.get("tag") or ""
    if not all(isinstance(x, str) and len(x) <= 256 for x in (keyword, tag)):
        raise BadRequest("搜索条件无效")
    return offset, limit, dict(keyword=keyword.strip(), tag=tag.strip(), similar_recipe_id=similar)


def recommend_page(user_id, data, agent, profiles, rules, meals):
    offset, limit, query = _query(data)
    search = any(query.values())
    today = get_request_local_date(request)
    versions = orders.read_versions(user_id)
    active_rules = rules.list_rules()
    identity = [TEMPLATE_VERSION, versions, today, get_request_timezone_cache_key(request), query, active_rules]
    version = hashlib.sha256(json.dumps(identity, default=str, sort_keys=True).encode()).hexdigest()
    if data.get("version") != version:
        offset = 0
    snapshot = orders.read_order(user_id, version, offset, limit)
    payload = dict(**query, user_id=user_id, library_version=versions["version"],
                   profile=profiles.get_profile(user_id) or {}, rules=active_rules,
                   recent_meals=_meals(meals, user_id, today, 0 if snapshot else 29))
    if snapshot is None:
        offset = 0
        payload.update(interests(user_id))
        payload["recipes"] = agent.recipe_repo.list_recipes(scope="server")
        details = agent.recommend(payload)
        ids = details.pop("recipe_ids")
        total = len(ids)
        orders.save_order(user_id, version, ids, details, search)
        ids = ids[:limit]
    else:
        details = snapshot["details"]
        ids, total = snapshot["ids"], snapshot["total"]

    page = agent.recipe_repo.by_ids(ids)
    payload["recipes"] = page
    safe = set(agent.filter_safe_ids(payload, ids))
    if orders.read_versions(user_id) != versions:
        raise Conflict("推荐依据已更新，请重新加载")
    rows = [dict(r, recipe_id=r["id"], reason=details["reasons"].get(str(r["id"]), ""))
            for r in page if r["id"] in safe]
    refill = None
    if not offset and details.get("shortage") and not data.get("after_refill") and not data.get("version"):
        try:
            refill = cook1cook_service.request_refill()
        except Exception:
            logger.exception("后台补库请求失败")
            refill = {"status": "failed"}
    logger.info("trace=%s tool=literec reuse=%s total=%d shortage=%s degraded=%s refill=%s job=%s",
                request.environ.get("sncp.trace"), snapshot is not None, total,
                details.get("shortage_reason"), details.get("degraded"), (refill or {}).get("status"),
                (refill or {}).get("job_id"))
    return dict(rows=rows, total=total, offset=offset, version=version, refill=refill,
                has_more=offset+limit < total, shortage_reason=details.get("shortage_reason"),
                nutrition=details.get("nutrition"), degraded=details.get("degraded"))
