"""固定来源采集。按用户搜索和后台任务分队列，所有合格候选只进入待审核区。"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
from datetime import date, datetime, timedelta

import click
from psycopg.types.json import Jsonb

from ai_end.services.recipe_crawler_service import HONG_KONG, RecipeCrawlerService, published_at
from backend.db import db_session
from backend.repository.recipe_repository import RecipeRepository
from backend.services.ai_gateway_service import AiGatewayService
from backend.services.cook1cook_recipe import fetch_cover, normalize_recipe
from backend.services import cook1cook_review as review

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
    "ALTER TABLE cook1cook_jobs ALTER COLUMN target DROP NOT NULL",
    "ALTER TABLE cook1cook_jobs ADD COLUMN IF NOT EXISTS plan JSONB NOT NULL DEFAULT '{}'",
    "ALTER TABLE cook1cook_jobs ADD COLUMN IF NOT EXISTS owner_id UUID REFERENCES users(id) ON DELETE CASCADE",
    "CREATE INDEX IF NOT EXISTS cook1cook_owner ON cook1cook_jobs(owner_id) WHERE owner_id IS NOT NULL",
    *review.SCHEMA_SQL,
]
_SEARCH_WAKE = threading.Event()
_WAKE = threading.Event()
# 目录规模远大于每日增量。限制单次详情读取量，后续任务从未核实的条目继续。
DETAIL_LIMIT = 200
IMPORT_VERSION = "simplified-cover-summary-v1:"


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
        "date": row["target"].isoformat() if row["target"] else None,
        "instruction": row["plan"].get("instruction", ""), "checked_at": row["started_at"].astimezone(HONG_KONG).isoformat(),
    }


def get_job(job_id: int) -> dict | None:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM cook1cook_jobs WHERE id=%s AND owner_id IS NULL", (job_id,)).fetchone()
        return _job(row) if row else None


def latest_job():
    with db_session() as conn:
        row = conn.execute("""
            SELECT * FROM cook1cook_jobs WHERE trigger_type='admin'
            ORDER BY (status IN ('running','queued','paused')) DESC,id DESC LIMIT 1
        """).fetchone()
        return _job(row) if row else None


def control(job_id, action):
    transitions = {"pause": (["queued", "running"], "paused"),
                   "resume": (["paused"], "queued"),
                   "stop": (["paused", "queued", "running"], "stopped")}
    if not isinstance(action, str) or action not in transitions:
        raise ValueError("采集操作无效")
    before, after = transitions[action]
    with db_session() as conn, conn.transaction():
        row = conn.execute("""
            UPDATE cook1cook_jobs SET status=%s WHERE id=%s AND trigger_type='admin'
            AND status=ANY(%s) RETURNING *
        """, (after, job_id, before)).fetchone()
        if not row:
            raise ValueError("任务当前状态不支持该操作")
    _WAKE.set()
    return _job(row)


def _enqueue(conn, plan, goal, user_id=None):
    result = dict(goal=goal, collected=0, skipped=0, failed=0, checked=0, errors=[])
    if not goal:
        result["message"] = "现有食谱与待审核新增候选已覆盖目标数量"
    row = conn.execute("""
        INSERT INTO cook1cook_jobs(trigger_type, owner_id, plan, result, status)
        VALUES (%s,%s,%s,%s,%s) RETURNING *
    """, ("search" if user_id else "admin", user_id, Jsonb(plan), Jsonb(result),
          "queued" if goal else "completed")).fetchone()
    return _job(row)


def submit_plan(instruction, count, mode, terms, exclude):
    plan = dict(instruction=instruction, terms=terms, exclude=exclude, count=count, mode=mode)
    with db_session() as conn, conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(39241,-2)")
        active = conn.execute("""
            SELECT * FROM cook1cook_jobs WHERE trigger_type='admin' AND status IN ('running','queued','paused')
            ORDER BY id DESC LIMIT 1
        """).fetchone()
        if active:
            if active["plan"].get("instruction") == instruction:
                return _job(active)
            raise ValueError("请先完成或停止当前管理员任务")
        goal = count
        if mode == "total":
            # 已送审但尚未通过的新增候选占用目标名额。驳回后可再次按差额补齐。
            pending = conn.execute("""
                SELECT count(*) FROM cook1cook_reviews r WHERE status='pending' AND NOT EXISTS (
                    SELECT FROM recipes WHERE source_site_id=r.source_id AND external_id=r.external_id)
            """).fetchone()["count"]
            goal = max(0, count - len(RecipeRepository().list_recipes(scope="server")) - pending)
        result = _enqueue(conn, plan, goal)
    _WAKE.set()
    return result


def request_search(user_id, terms, *, keyword="", hints=(), exact=False):
    """仅保留检索词与本地复核所需的排除条件，公开站点只接收分类编号或专题名称。"""
    if not user_id or not terms or not all(isinstance(t, str) and t.strip() for t in terms):
        return {"status": "disabled"}
    from backend.services.recommendation_agent import excluded_phrases
    plan = dict(terms=terms[:8], keyword=excluded_phrases(keyword), hints=list(hints)[:3], exact=exact)
    with db_session() as conn, conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(39241,hashtext(%s))", (str(user_id),))
        old = conn.execute("""
            SELECT * FROM cook1cook_jobs WHERE owner_id=%s AND status IN ('queued','running')
        """, (user_id,)).fetchone()
        if old and old["plan"] == plan:
            return _job(old)
        if old:
            conn.execute("UPDATE cook1cook_jobs SET status='stopped' WHERE id=%s AND status IN ('queued','running')",
                         (old["id"],))
        result = _enqueue(conn, plan, 6, user_id)
    _SEARCH_WAKE.set()
    return result


def search_status(job_id, user_id, known_covers=()):
    with db_session() as conn:
        row = conn.execute("""
            SELECT *, extract(epoch FROM started_at + interval '30 minutes' - now())::int AS expires_in
            FROM cook1cook_jobs WHERE id=%s AND owner_id=%s AND trigger_type='search'
              AND status<>'stopped' AND started_at > now()-interval '30 minutes'
        """, (job_id, user_id)).fetchone()
        if not row:
            return None
        items = conn.execute("""
            SELECT r.id, r.payload, r.submitted_at,
                   CASE WHEN r.id=ANY(%s::bigint[]) THEN NULL ELSE r.cover END AS cover
            FROM cook1cook_reviews r JOIN cook1cook_job_reviews j ON j.review_id=r.id
            WHERE j.job_id=%s AND r.status='pending' ORDER BY r.id
        """, (list(known_covers), job_id))
        return dict(_job(row), expires_in=row["expires_in"], keyword=row["plan"]["keyword"],
                    previews=[review.preview(item) for item in items])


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
            "SELECT * FROM cook1cook_jobs WHERE target=%s AND status IN ('queued','running','paused')", (target,)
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


def _digest(raw):
    content = {k: v for k, v in raw.items() if k not in {"dateModified", "aggregateRating", "review"}}
    return IMPORT_VERSION + hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


def _prepare(conn, crawler, gateway, prepared, result, key, url, stamp, published, raw):
    digest = _digest(raw)
    try:
        # 先验证图片，避免为无图或失效图片的食谱消耗文本和向量调用。
        cover = fetch_cover(raw, crawler)
        payload = normalize_recipe(raw, key, url, gateway)
        prepared.append((key, stamp, published, digest, raw, cover, payload))
    except Exception as exc:
        reason = str(exc)[:100] if isinstance(exc, ValueError) else type(exc).__name__
        if len(result["errors"]) < 20:
            result["errors"].append(f"{key} 待核实 {reason}")
        result["pending"] += 1
        _record(conn, key, stamp, published, digest, raw, "review", reason)


def _scan(conn, source_id: int, target: date, cutoff: datetime, crawler, gateway,
          *, manual=False, progress=None, job_id=None):
    links, errors = crawler.discover()
    catalog = {
        row["external_id"]: row for row in conn.execute(
            "SELECT external_id, stamp, published_at, digest, state, checked_at FROM cook1cook_catalog"
        )
    }
    requested_days = {row["target"] for row in conn.execute("SELECT DISTINCT target FROM cook1cook_jobs")}
    result = dict(discovered=0, checked=0, collected=0, skipped=0, pending=0, errors=errors)
    if job_id:
        result["collected"] = conn.execute("SELECT count(*) FROM cook1cook_job_reviews WHERE job_id=%s",
                                           (job_id,)).fetchone()["count"]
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
                    _stage(conn, source_id, prepared, manual, result, job_id)
                    prepared.clear()
                if progress:
                    progress(f"已核对 {DETAIL_LIMIT - remaining} 条详情，找到指定日期的食谱 {result['discovered']} 道", result)
            remaining -= 1
            result["checked"] += 1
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
            digest = _digest(raw)
        day = published.astimezone(HONG_KONG).date()
        same = (old.get("digest") == digest and old.get("state") in ("published", "pending", "rejected")
                and (digest or "").startswith(IMPORT_VERSION))
        if day != target or published > cutoff:
            if changed:
                _record(conn, key, stamp, published, digest, raw, old["state"] if same else "indexed")
                if not same and day != target and day in requested_days and day <= cutoff.date():
                    late_days.add(day)
            continue
        result["discovered"] += 1
        if same:
            if changed:
                _record(conn, key, stamp, published, digest, raw, old["state"])
            result["skipped"] += 1
            continue
        if raw is None:
            raw = conn.execute("SELECT raw_data FROM cook1cook_catalog WHERE external_id=%s", (key,)).fetchone()["raw_data"]
        _prepare(conn, crawler, gateway, prepared, result, key, url, stamp, published, raw)
        if len(prepared) >= 10:
            _stage(conn, source_id, prepared, manual, result, job_id)
            prepared.clear()

    if prepared:
        _stage(conn, source_id, prepared, manual, result, job_id)
    for day in sorted(late_days):
        submit(day, "late")
    return result


class _Interrupted(Exception):
    """任务暂停、停止或被更新的用户意图替代。"""


def _lock_active(conn, job_id):
    if not conn.execute("SELECT 1 FROM cook1cook_jobs WHERE id=%s AND status='running' FOR UPDATE",
                        (job_id,)).fetchone():
        raise _Interrupted()


def _stage(conn, source_id, prepared, manual, result, job_id=None):
    for key, stamp, published, digest, raw, cover, payload in prepared:
        with conn.transaction():
            if job_id:
                _lock_active(conn, job_id)
            if not manual and not _source(conn):
                raise RuntimeError("采集来源已停用")
            review_id = review.stage(conn, source_id, payload, digest, cover)
            if not review_id:
                result["skipped"] += 1
                continue
            _record(conn, key, stamp, published, digest, raw, "pending")
            if job_id:
                conn.execute("INSERT INTO cook1cook_job_reviews VALUES (%s,%s)", (job_id, review_id))
            result["collected"] += 1


def _targeted(conn, job, source_id, crawler, gateway, progress):
    from ai_end.services.recipe_search import search_remote
    plan, result = job["plan"], job["result"]
    goal, job_id = result["goal"], job["id"]
    # 重启或暂停后以已保存的任务关联为准，不重复占用配额。
    result["collected"] = conn.execute("SELECT count(*) FROM cook1cook_job_reviews WHERE job_id=%s",
                                       (job_id,)).fetchone()["count"]
    if result["collected"] >= goal:
        return result
    search = job["trigger_type"] == "search"
    result["pending"] = 0
    # 已经收录的条目不应耗尽补差任务的候选数。按需读取，达到送审目标立即停。
    attempts = 0
    limit = 16 if search else 50000
    progress("正在联网远程搜索", result)
    candidates = search_remote(crawler, plan["terms"], limit, hints=plan.get("hints", []),
                               exact=plan.get("exact", False))
    for key, url, _title in candidates:
        progress("正在联网远程搜索", result)
        result["checked"] += 1
        existing = conn.execute("""
            SELECT id,status FROM cook1cook_reviews WHERE source_id=%s AND external_id=%s ORDER BY id DESC LIMIT 1
        """, (source_id, key)).fetchone()
        if existing:
            if search and existing["status"] == "pending":
                linked = conn.execute("""
                    INSERT INTO cook1cook_job_reviews VALUES (%s,%s) ON CONFLICT DO NOTHING
                """, (job_id, existing["id"])).rowcount
                result["collected"] += linked
            else:
                result["skipped"] += 1
        elif conn.execute("SELECT 1 FROM recipes WHERE source_site_id=%s AND external_id=%s",
                          (source_id, key)).fetchone():
            result["skipped"] += 1
        else:
            attempts += 1
            if attempts > max(20, goal * 5):
                break
            if attempts == 1 and not gateway.is_available("text"):
                raise ValueError("请先在 AI 号池配置食谱简介文本模型")
            try:
                raw = crawler.detail(url)
                published = published_at(raw)
            except Exception as exc:
                result["failed"] += 1
                if len(result["errors"]) < 20:
                    result["errors"].append(f"{key} 详情读取失败 {type(exc).__name__}")
                continue
            progress("正在筛选并送审", result)
            prepared = []
            _prepare(conn, crawler, gateway, prepared, result, key, url, "", published, raw)
            if prepared:
                payload = prepared[0][-1]
                fields = ("name", "ingredients", "tags", "food_category", "cuisine", "meal_types")
                text = " ".join(str(payload.get(field, "")) for field in fields)
                if any(word in text for word in plan.get("exclude", [])):
                    result["skipped"] += 1
                else:
                    _stage(conn, source_id, prepared, True, result, job_id)
            else:
                result["failed"] += 1
        progress("正在筛选并送审", result)
        if result["collected"] >= goal:
            break
    if result["collected"] >= goal:
        result["message"] = "已达到目标，等待管理员审核"
    elif attempts > max(20, goal * 5):
        result["message"] = "本次核对已达上限，请检查失败记录后再补充"
    else:
        result["message"] = "本次检索候选不足，未达到目标数量"
    return result


def repair_legacy(conn, source_id, crawler, gateway, limit):
    """复用目录原文，只处理旧版已采集且未经人工编辑的食谱。"""
    rows = conn.execute("""
        SELECT c.external_id, c.stamp, c.published_at, c.raw_data, r.source_url
        FROM recipes r JOIN cook1cook_catalog c ON r.external_id=c.external_id
        WHERE r.source_site_id=%s AND NOT r.manually_edited AND c.published_at IS NOT NULL
          AND c.state NOT IN ('pending','rejected')
          AND (c.digest NOT LIKE %s OR c.state <> 'published' OR r.cover_url IS NULL
               OR r.cover_url NOT LIKE '/static/uploads/recipe-covers/%%'
               OR COALESCE(r.features->>'summary','')='')
        ORDER BY c.checked_at, r.id LIMIT %s
    """, (source_id, IMPORT_VERSION + "%", limit)).fetchall()
    result = dict(discovered=len(rows), collected=0, skipped=0, pending=0, errors=[])
    prepared = []
    for row in rows:
        _prepare(conn, crawler, gateway, prepared, result, row["external_id"],
                 row["source_url"], row["stamp"], row["published_at"], row["raw_data"])
        if len(prepared) >= 10:
            _stage(conn, source_id, prepared, True, result)
            prepared.clear()
    if prepared:
        _stage(conn, source_id, prepared, True, result)
    return result


def _run(conn, job):
    result = job["result"]

    def progress(message, counters=None):
        if counters is not None:
            result.update(counters)
        state = dict(result, message=message)
        state["errors"] = state.get("errors", [])[:20]
        if not conn.execute("UPDATE cook1cook_jobs SET result=%s WHERE id=%s AND status='running'",
                            (Jsonb(state), job["id"])).rowcount:
            raise _Interrupted()

    try:
        manual = job["trigger_type"] in ("admin", "search")
        source = _source(conn, manual=manual)
        if not source:
            raise ValueError("来源已停用")
        crawler = RecipeCrawlerService(progress)
        if job["plan"]:
            result = _targeted(conn, job, source["id"], crawler, AiGatewayService(), progress)
            status = "completed" if result["collected"] >= result["goal"] else "partial"
        else:
            result = _scan(conn, source["id"], job["target"], job["started_at"],
                           crawler, AiGatewayService(), manual=manual, progress=progress, job_id=job["id"])
            status = "partial" if result["pending"] or result["errors"] else "completed"
        result["errors"] = result["errors"][:20]
    except _Interrupted:
        return
    except Exception as exc:
        logger.exception("采集任务失败 job=%s", job["id"])
        reason = str(exc)[:120] if isinstance(exc, ValueError) else type(exc).__name__
        status = "failed"
        result.update(errors=[f"采集未完成 {reason}"], message="采集未完成")
    logger.info("采集 job=%s status=%s collected=%s", job["id"], status, result.get("collected"))
    conn.execute("UPDATE cook1cook_jobs SET status=%s,result=%s WHERE id=%s AND status='running'",
                 (status, Jsonb(result), job["id"]))


def _tick(search=False):
    with db_session() as conn:
        # 用户搜索独立取队，避免长时间批量采集阻塞在线用户。各队列只允许一个进程消费。
        conn.autocommit = True
        if not conn.execute("SELECT pg_try_advisory_lock(39241, %s) AS leader", (-1 if search else 0,)).fetchone()["leader"]:
            return
        conn.execute("UPDATE cook1cook_jobs SET status='queued' WHERE status='running' AND (trigger_type='search')=%s",
                     (search,))
        if not search and _source(conn):
            today = now_hk().date()
            submit(today, "scheduled")
            submit(today - timedelta(days=1), "scheduled")
        while True:
            job = conn.execute(
                """UPDATE cook1cook_jobs SET status='running',started_at=now()
                   WHERE id=(SELECT id FROM cook1cook_jobs WHERE status='queued' AND (trigger_type='search')=%s
                       ORDER BY (trigger_type='admin') DESC, id LIMIT 1 FOR UPDATE)
                   RETURNING *""", (search,)
            ).fetchone()
            if not job:
                return
            _run(conn, job)


def init_app(app):
    if "cook1cook_worker" in app.extensions:
        return

    @app.cli.command("repair-cook1cook")
    @click.option("--limit", type=click.IntRange(1, 10000), default=100, show_default=True)
    def repair_command(limit):
        """从已采集的原文生成修复候选，人工审核后生效。"""
        with db_session() as conn:
            conn.autocommit = True
            if not conn.execute("SELECT pg_try_advisory_lock(39241, 0) AS leader").fetchone()["leader"]:
                raise click.ClickException("采集任务正在执行，请稍后重试")
            source = _source(conn, manual=True)
            if not source:
                raise click.ClickException("找不到 Cook1Cook 来源")
            result = repair_legacy(conn, source["id"], RecipeCrawlerService(), AiGatewayService(), limit)
            click.echo(json.dumps(result, ensure_ascii=False))

    def worker(search, wake):
        while True:
            wake.clear()
            try:
                with app.app_context():
                    _tick(search)
            except Exception:
                logger.exception("Cook1Cook 调度失败，稍后重试")
            wake.wait(timeout=5 if search else 60)

    for name, search, wake in (("cook1cook_worker", False, _WAKE), ("cook1cook_search", True, _SEARCH_WAKE)):
        thread = threading.Thread(target=worker, args=(search, wake), daemon=True, name=name)
        app.extensions[name] = thread
        thread.start()
