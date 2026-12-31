"""按请求身份组装画像，分页前复核限制。只允许后台任务写入食谱库。"""
from datetime import timedelta
import hashlib
import json
import logging

from flask import request
from werkzeug.exceptions import BadRequest, Conflict

from ai_end.services.literec_service import TEMPLATE_VERSION
from backend.repository.recommendation_repository import interests, recent_changes, record_search_interests
from backend.services import cache_service as orders, cook1cook_service
from backend.services.recipe_intent import preference_terms
from backend.services.recommendation_agent import RECOMMEND_CLICKS_PER_RANKING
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


def _digest(value):
    return hashlib.sha256(json.dumps(value, default=str, sort_keys=True).encode()).hexdigest()


def _refresh_reason(user_id, snapshot, data, search, offset):
    if not snapshot:
        return "initial"
    details = snapshot["details"]
    if search or not snapshot["total"] or data.get("resume") is True:
        return None
    if data.get("version") and data["version"] != details["order_version"]:
        return None
    if offset >= snapshot["total"]:
        return "round"
    clicked, favorites = recent_changes(user_id, details["as_of"])
    if _digest(favorites) != details["favorites_digest"]:
        return "favorites"
    return "clicks" if clicked >= RECOMMEND_CLICKS_PER_RANKING else None


def recommend_page(user_id, data, agent, profiles, rules, meals):
    offset, limit, query = _query(data)
    search = any(query.values())
    today = get_request_local_date(request)
    versions = orders.read_versions(user_id)
    active_rules = rules.list_rules()
    identity = ["full-ranking-v5", TEMPLATE_VERSION, versions, today, get_request_timezone_cache_key(request), query, active_rules]
    base_version = _digest(identity)
    client_version = data.get("version")
    if not isinstance(client_version, str):
        client_version = None
    snapshot = orders.read_order(user_id, base_version, offset, limit, client_version)
    refresh = _refresh_reason(user_id, snapshot, data, search, offset)
    prefix = []
    if refresh:
        behavior = {} if search else interests(user_id)
        if refresh in ("clicks", "favorites") and snapshot["pos"]:
            prefix = orders.viewed_prefix(user_id, base_version, client_version, offset)
            if prefix is None:
                raise Conflict("推荐顺序已更新，请重新加载")
        # 读取时刻只用于检测新增点击，不参与版本计算。跨轮时解除上一轮固定的前缀。
        version = _digest([base_version, {k: v for k, v in behavior.items() if k != "as_of"}, prefix])
        # 跨轮必须重新抽样与重排，不能复用上一轮快照。
        if snapshot and (version != snapshot["details"]["order_version"] or refresh == "round"):
            snapshot = None
    else:
        version = snapshot["details"]["order_version"]
    payload = dict(**query, user_id=user_id, library_version=versions["version"],
                   recommendation_limit=limit,
                   profile=profiles.get_profile(user_id) or {}, rules=active_rules,
                   recent_meals=_meals(meals, user_id, today, 0 if snapshot else 29))
    if snapshot is None:
        payload.update(behavior)
        payload["recipes"] = agent.recipe_repo.list_recipes(scope="server")
        if query["keyword"]:
            payload["search_plan"] = agent.search_plan(query["keyword"], payload["recipes"])
        details = agent.recommend(payload)
        details["search_plan"] = payload.get("search_plan", {})
        ids = details.pop("recipe_ids")
        # 生成序列长度驱动分页与换轮，合格候选总数仅作为对外 total。
        matched_total = details.get("matched_total")
        matched_total = len(ids) if matched_total is None else int(matched_total)
        if prefix:
            seen = set(prefix)
            eligible = set(ids)
            prefix = [rid for rid in prefix if rid in eligible]
            ids = prefix + [rid for rid in ids if rid not in seen]
        offset = len(prefix)
        sequence_total = len(ids)
        details["matched_total"] = matched_total
        details["order_version"] = version
        if not search:
            details["as_of"] = behavior["as_of"]
            details["favorites_digest"] = _digest(behavior["favorites"])
        orders.save_order(user_id, base_version, ids, details, search)
        size = min(sequence_total, limit)
        ids = ids[offset:offset + size] + ids[:max(0, offset + size - sequence_total)]
    else:
        details = snapshot["details"]
        ids, sequence_total, offset = snapshot["ids"], snapshot["total"], snapshot["pos"]
        matched_total = details.get("matched_total")
        matched_total = sequence_total if matched_total is None else int(matched_total)

    page = agent.recipe_repo.by_ids(ids)
    payload["recipes"] = page
    safe = set(agent.filter_safe_ids(payload, ids))
    if orders.read_versions(user_id) != versions:
        raise Conflict("推荐依据已更新，请重新加载")
    rows = [dict(r, recipe_id=r["id"], reason=details["reasons"].get(str(r["id"]), ""))
            for r in page if r["id"] in safe]
    refill = None
    plan = details.get("search_plan", {})
    submitted = not offset and not data.get("after_refill") and not client_version and not data.get("resume")
    if submitted and plan:
        record_search_interests(user_id, preference_terms(plan))
    if submitted and plan.get("terms") and details.get("shortage"):
        try:
            job = cook1cook_service.request_search(
                user_id, plan["terms"], keyword=query["keyword"], hints=plan.get("hints", []),
                exact=plan["tool"] == "exact",
            )
            refill = {key: job[key] for key in ("job_id", "status") if key in job}
        except Exception:
            logger.exception("定向搜索任务提交失败")
            refill = {"status": "failed"}
    elif submitted and not search and details.get("shortage"):
        # 定时补充与默认推荐的缺口只进入后台审核，不向客户端返回公共任务编号。
        cook1cook_service.request_refill()
    logger.info("trace=%s tool=literec reuse=%s refresh=%s total=%d shortage=%s degraded=%s refill=%s job=%s",
                request.environ.get("sncp.trace"), snapshot is not None, refresh, sequence_total,
                details.get("shortage_reason"), details.get("degraded"), (refill or {}).get("status"),
                (refill or {}).get("job_id"))
    # 到末尾按原序从头补满，单批最多一轮。小库只有一批时轮换首位。
    if not sequence_total:
        next_offset = 0
    elif sequence_total <= limit:
        next_offset = sequence_total + (offset + 1) % sequence_total
    else:
        next_offset = offset + limit
    if search and sequence_total:
        next_offset %= sequence_total
    return dict(rows=rows, total=matched_total, offset=offset, next_offset=next_offset, version=version, refill=refill,
                has_more=offset+limit < sequence_total, shortage_reason=details.get("shortage_reason"),
                nutrition=details.get("nutrition"), degraded=details.get("degraded"),
                matching=details["matching"], reused_order=snapshot is not None)


def preview_page(user_id, job_id, agent, profiles, rules, meals, known_covers=()):
    job = cook1cook_service.search_status(job_id, user_id, known_covers)
    if not job:
        return None
    # 复用正式库的禁忌、过敏及营养过滤，但不持久化待审内容，不暴露内部错误和原始指令。
    rows = [dict(item, id=item["review_id"]) for item in job["previews"]]
    previews = []
    if rows:
        payload = dict(recipes=rows, keyword=job["keyword"], profile=profiles.get_profile(user_id) or {},
                       rules=rules.list_rules(), recent_meals=_meals(meals, user_id, get_request_local_date(request), 0))
        safe = set(agent.filter_safe_ids(payload, [row["id"] for row in rows]))
        previews = [dict(row, id=0, source="external") for row in rows if row["id"] in safe]
    message = ""
    if job["status"] == "running":
        message = "正在筛选食谱" if job.get("message") == "正在筛选并送审" else "正在联网远程搜索"
    return dict(status=job["status"], message=message, previews=previews, expires_in=job["expires_in"])
