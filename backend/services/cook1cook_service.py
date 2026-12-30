"""固定来源的按日采集。数据库保存进度，跨进程只允许一名采集者。"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
from datetime import date, datetime, timedelta

from psycopg.types.json import Jsonb

from ai_end.services.recipe_crawler_service import HONG_KONG, RecipeCrawlerService, published_at
from backend.db import db_session
from backend.repository.recipe_repository import RecipeRepository
from backend.services.ai_gateway_service import AiGatewayService
from backend.services.cook1cook_recipe import normalize_recipe

logger = logging.getLogger(__name__)
SCHEMA_SQL = [
    """CREATE TABLE IF NOT EXISTS cook1cook_jobs (
        id BIGSERIAL PRIMARY KEY, target DATE NOT NULL, trigger_type TEXT NOT NULL,
        started_at TIMESTAMPTZ NOT NULL DEFAULT now(), status TEXT NOT NULL, result JSONB NOT NULL DEFAULT '{}'
    )""",
    """CREATE UNIQUE INDEX IF NOT EXISTS cook1cook_active_target ON cook1cook_jobs(target)
       WHERE status IN ('running','queued')""",
    """CREATE TABLE IF NOT EXISTS cook1cook_catalog (
        external_id TEXT PRIMARY KEY, stamp TEXT NOT NULL, published_at TIMESTAMPTZ,
        digest TEXT, raw_data JSONB NOT NULL, state TEXT NOT NULL, reason TEXT
    )""",
    "ALTER TABLE cook1cook_catalog ADD COLUMN IF NOT EXISTS checked_at TIMESTAMPTZ NOT NULL DEFAULT now()",
]
_WAKE = threading.Event()
# 目录规模远大于每日增量。限制单次详情读取量，后续任务从未核实的条目继续。
DETAIL_LIMIT = 200


def now_hk():
    return datetime.now(HONG_KONG)


def past_day(value: str) -> date:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("请提供 YYYY-MM-DD 格式的历史日期")
    target = date.fromisoformat(value)
    if target >= now_hk().date():
        raise ValueError("只能回拉过去日期，今天请使用当日更新")
    return target


def _job(row):
    return {
        **row["result"], "job_id": row["id"], "status": row["status"],
        "date": row["target"].isoformat(), "checked_at": row["started_at"].astimezone(HONG_KONG).isoformat(),
    }


def get_job(job_id: int) -> dict | None:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM cook1cook_jobs WHERE id=%s", (job_id,)).fetchone()
        return _job(row) if row else None


def _source(conn, *, manual=False):
    # 管理员手动发起的任务与自动调度共用去重和入库逻辑，开关只约束后者。
    return conn.execute(
        "SELECT id FROM recipe_sources WHERE source_type='cook1cook' AND name='Cook1Cook' AND (%s OR enabled)",
        (manual,),
    ).fetchone()


def submit(target: date, trigger: str = "admin") -> dict:
    manual = trigger == "admin"
    with db_session() as conn, conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(39241, %s)", (target.toordinal(),))
        if not _source(conn, manual=manual):
            if manual:
                return {"status": "failed", "errors": ["没有找到 Cook1Cook 来源，请检查数据库初始化状态"]}
            return {"status": "disabled", "message": "自动补库未开启"}
        row = conn.execute(
            "SELECT * FROM cook1cook_jobs WHERE target=%s AND status IN ('queued','running')", (target,)
        ).fetchone()
        if row:
            if manual and row["status"] == "queued":
                conn.execute("UPDATE cook1cook_jobs SET trigger_type='admin' WHERE id=%s", (row["id"],))
                _WAKE.set()
            return _job(row)
        if trigger in ("scheduled", "refill"):
            now = now_hk()
            start = now.replace(hour=now.hour // 6 * 6, minute=0, second=0, microsecond=0)
            if trigger == "scheduled" and target < now.date():
                start = start.replace(hour=0)
            seen = conn.execute(
                "SELECT id FROM cook1cook_jobs WHERE target=%s AND trigger_type=%s AND started_at >= %s LIMIT 1",
                (target, trigger, start),
            ).fetchone()
            if seen:
                return {"status": "cooldown", "message": "当前周期已请求过更新"}
        row = conn.execute(
            "INSERT INTO cook1cook_jobs(target, trigger_type, status) VALUES (%s,%s,'queued') RETURNING *",
            (target, trigger),
        ).fetchone()
    _WAKE.set()
    return _job(row)


def request_refill():
    """用户请求只可建议更新今天，不能指定网址、日期或透传用户数据。"""
    try:
        return submit(now_hk().date(), "refill")
    except Exception:
        logger.exception("后台补库请求失败")
        return {"status": "failed", "message": "补库任务暂不可用"}


def _record(conn, key, stamp, published, digest, raw, state, reason=None):
    conn.execute(
        """INSERT INTO cook1cook_catalog(external_id,stamp,published_at,digest,raw_data,state,reason)
           VALUES (%s,%s,%s,%s,%s,%s,%s)
           ON CONFLICT(external_id) DO UPDATE SET stamp=excluded.stamp,published_at=excluded.published_at,
           digest=excluded.digest,raw_data=excluded.raw_data,state=excluded.state,reason=excluded.reason,checked_at=now()""",
        (key, stamp, published, digest, Jsonb(raw), state, reason),
    )


def _scan(conn, source_id: int, target: date, cutoff: datetime, crawler, repo, gateway, agent,
          *, manual=False, progress=None):
    links, errors = crawler.discover()
    catalog = {
        row["external_id"]: row for row in conn.execute(
            "SELECT external_id, stamp, published_at, digest, state, checked_at FROM cook1cook_catalog"
        )
    }
    requested_days = {row["target"] for row in conn.execute("SELECT DISTINCT target FROM cook1cook_jobs")}
    result = dict(discovered=0, created=0, updated=0, skipped=0, pending=0, errors=errors)
    remaining = DETAIL_LIMIT
    late_days = set()
    prepared = []
    # 修改日期只影响扫描优先级，是否入库始终以详情页发布日期为准。
    def priority(key):
        cached = catalog.get(key, {})
        stamp = links[key][1]
        # 无 lastmod 的链接轮转复核，确保历史链接不会被前一批反复挤出。
        unseen = not cached
        changed = bool(stamp and stamp != cached.get("stamp"))
        checked = cached.get("checked_at")
        try:
            modified = datetime.fromisoformat(stamp)
            if modified.tzinfo is None:
                modified = modified.replace(tzinfo=HONG_KONG)
            distance = abs((modified.astimezone(HONG_KONG).date() - target).days)
        except ValueError:
            distance = 10**9
        published = cached.get("published_at")
        known_day = bool(published and published.astimezone(HONG_KONG).date() == target)
        # 无修改时间时，即便已知它属于目标日，也要先处理未见链接，再按上次检查时间轮转。
        return known_day and bool(stamp), unseen, changed, -checked.timestamp() if checked else 0, -distance, int(key)

    for key in sorted(links, key=priority, reverse=True):
        url, stamp = links[key]
        old = catalog.get(key) or {}
        published = old.get("published_at")
        raw = None
        digest = old.get("digest")
        changed = not old or not stamp or old["stamp"] != stamp or not published
        if changed:
            if remaining <= 0:
                result["pending"] += 1
                continue
            if not manual and not _source(conn):
                raise RuntimeError("采集来源已停用")
            if (DETAIL_LIMIT - remaining) % 10 == 0:
                if prepared:
                    _publish(conn, source_id, prepared, repo, agent, manual, result)
                    prepared.clear()
                if progress:
                    progress(f"已核对 {DETAIL_LIMIT - remaining} 条详情，找到指定日期的食谱 {result['discovered']} 道", result)
            remaining -= 1
            try:
                raw = crawler.detail(url)
                published = published_at(raw)
            except Exception as exc:
                errors.append(f"{key} 详情或日期无法核实 {type(exc).__name__}")
                result["pending"] += 1
                if not old:
                    _record(conn, key, stamp, None, None, raw or {}, "error", errors[-1])
                else:
                    conn.execute("UPDATE cook1cook_catalog SET checked_at=now() WHERE external_id=%s", (key,))
                continue
            # 更新时间、浏览量等元数据变更不应引发重复翻译或重写食谱。
            content = {k: v for k, v in raw.items() if k not in {"dateModified", "aggregateRating", "review"}}
            digest = hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()
        day = published.astimezone(HONG_KONG).date()
        same = old.get("digest") == digest and old.get("state") == "published"
        if day != target or published > cutoff:
            if changed:
                _record(conn, key, stamp, published, digest, raw, "published" if same else "indexed")
                if not same and day != target and day in requested_days and day <= cutoff.date():
                    late_days.add(day)
            continue
        result["discovered"] += 1
        if same:
            if changed:
                _record(conn, key, stamp, published, digest, raw, "published")
            result["skipped"] += 1
            continue
        if raw is None:
            raw = conn.execute("SELECT raw_data FROM cook1cook_catalog WHERE external_id=%s", (key,)).fetchone()["raw_data"]
        try:
            payload = normalize_recipe(raw, key, url, gateway)
            prepared.append((key, stamp, published, digest, raw, payload))
        except Exception as exc:
            reason = str(exc)[:100] if isinstance(exc, ValueError) else type(exc).__name__
            errors.append(f"{key} 待核实 {reason}")
            result["pending"] += 1
            _record(conn, key, stamp, published, digest, raw, "review", reason)

    if prepared:
        _publish(conn, source_id, prepared, repo, agent, manual, result)
    for day in sorted(late_days):
        submit(day, "late")
    return result


def _publish(conn, source_id, prepared, repo, agent, manual, result):
    errors = result["errors"]
    # 索引按语义摘要复用，正式 ID 尚未分配时使用来源编号。失败的菜不进入推荐库。
    if prepared:
        try:
            agent.reindex([dict(payload, id=key) for key, *_, payload in prepared])
        except Exception:
            logger.exception("采集向量构建失败")
            errors.append("向量构建失败，未发布本批食谱")
            result["pending"] += len(prepared)
            for key, stamp, published, digest, raw, _ in prepared:
                _record(conn, key, stamp, published, digest, raw, "review", errors[-1])
            return
    for key, stamp, published, digest, raw, payload in prepared:
        try:
            if not manual and not _source(conn):
                raise RuntimeError("采集来源已停用")
            stored, created = repo.upsert_crawled_recipe(source_id, payload)
            if not stored:
                raise ValueError("同名菜或原文变更需核对")
        except Exception as exc:
            reason = str(exc)[:100] if isinstance(exc, ValueError) else type(exc).__name__
            errors.append(f"{key} 待核实 {reason}")
            result["pending"] += 1
            _record(conn, key, stamp, published, digest, raw, "review", reason)
            continue
        result["created" if created else "updated"] += 1
        _record(conn, key, stamp, published, digest, raw, "published")


def _run(conn, job):
    def progress(message, counters=None):
        state = dict(counters or {}, message=message)
        state["errors"] = state.get("errors", [])[:20]
        conn.execute("UPDATE cook1cook_jobs SET result=%s WHERE id=%s", (Jsonb(state), job["id"]))

    try:
        manual = job["trigger_type"] == "admin"
        source = _source(conn, manual=manual)
        if not source:
            raise ValueError("来源已停用")
        progress("正在读取 Cook1Cook 食谱目录")
        repo = RecipeRepository()
        from backend.services.recommendation_agent import RecommendationAgent
        agent = RecommendationAgent(recipe_repo=repo)
        try:
            result = _scan(conn, source["id"], job["target"], job["started_at"],
                           RecipeCrawlerService(progress), repo, agent.gateway, agent, manual=manual, progress=progress)
        finally:
            agent.index.close()
        status = "partial" if result["pending"] or result["errors"] else "completed"
        result["errors"] = result["errors"][:20]
    except Exception as exc:
        logger.exception("采集任务失败 job=%s", job["id"])
        reason = str(exc)[:120] if isinstance(exc, ValueError) else type(exc).__name__
        status, result = "failed", {"errors": [f"采集未完成 {reason}"]}
    logger.info("job=%s tool=cook1cook date=%s status=%s created=%s updated=%s pending=%s",
                job["id"], job["target"], status, result.get("created"), result.get("updated"), result.get("pending"))
    conn.execute("UPDATE cook1cook_jobs SET status=%s,result=%s WHERE id=%s", (status, Jsonb(result), job["id"]))


def _tick():
    with db_session() as conn:
        # 会话锁跨越网络请求，不能让数据库事务同时处于打开状态。
        conn.autocommit = True
        if not conn.execute("SELECT pg_try_advisory_lock(39241, 0) AS leader").fetchone()["leader"]:
            return
        conn.execute("UPDATE cook1cook_jobs SET status='queued' WHERE status='running'")
        if _source(conn):
            today = now_hk().date()
            submit(today, "scheduled")
            submit(today - timedelta(days=1), "scheduled")
        while True:
            job = conn.execute(
                """UPDATE cook1cook_jobs SET status='running',started_at=now()
                   WHERE id=(SELECT id FROM cook1cook_jobs WHERE status='queued'
                       ORDER BY (trigger_type='admin') DESC, id LIMIT 1)
                   RETURNING *"""
            ).fetchone()
            if not job:
                return
            _run(conn, job)


def init_app(app):
    if "cook1cook_worker" in app.extensions:
        return

    def worker():
        while True:
            _WAKE.clear()
            try:
                with app.app_context():
                    _tick()
            except Exception:
                logger.exception("Cook1Cook 调度失败，稍后重试")
            _WAKE.wait(timeout=60)

    thread = threading.Thread(target=worker, daemon=True, name="cook1cook")
    app.extensions["cook1cook_worker"] = thread
    thread.start()
