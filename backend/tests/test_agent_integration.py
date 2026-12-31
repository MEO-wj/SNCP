"""仅在安装 pgserver 时运行，固定使用独立的临时库，禁止测试连接线上数据库。"""
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

from flask import Flask
import pytest

from backend import db
from backend.routes import ai, auth, meals, profile, recipes, admin
from backend.services import cook1cook_service as sync
from backend.repository.recipe_repository import RecipeRepository
from ai_end.services.recipe_crawler_service import HONG_KONG


@pytest.fixture(scope="module")
def database():
    pgserver = pytest.importorskip("pgserver")
    import tempfile
    with tempfile.TemporaryDirectory() as directory:
        server = pgserver.get_server(directory)
        previous = db.cfg.database_url
        db.cfg.database_url = server.get_uri()
        try:
            db.init_db()
            db.init_db()
            yield
        finally:
            db.cfg.database_url = previous
            server.cleanup()


def test_cold_start_and_round_boundary(database, monkeypatch, tmp_path):
    from ai_end.services.literec_service import RecipeVectorIndex
    from backend.services.recommendation_agent import RecommendationAgent

    app = Flask(__name__)
    app.testing = True
    for module in (ai, recipes):
        app.register_blueprint(module.bp, url_prefix=f"/api/{module.bp.name}")
    client = app.test_client()
    user = uuid4()
    monkeypatch.setattr(auth.auth_service, "parse_access_token", lambda *a, **kw: {"sub": str(user)})
    with db.db_session() as conn:
        conn.execute("INSERT INTO users(id,phone,display_name,password_hash,password_algo,password_cost) VALUES(%s,'03','新用户','x','x',1)", (user,))
        conn.commit()
    gateway = Mock()
    gateway.pool_enabled.return_value = False
    index = RecipeVectorIndex(tmp_path / "cold.sqlite")
    agent = RecommendationAgent(gateway=gateway, index=index)
    monkeypatch.setattr(ai, "recommendation_agent", agent)

    def page(previous=None, resume=False, limit=3):
        params = {"recommendation_limit": limit, "resume": resume}
        if previous:
            params.update(version=previous["version"], offset=previous["offset" if resume else "next_offset"])
        return client.post("/api/ai/recommend", json=params).json

    first = page()
    assert first["matching"]["cold_start"] and first["matching"]["vector_total"] == 0
    # 默认推荐 total 为全部合格候选数，生成序列按 3 批抽样且批内不重复。
    assert first["total"] == 8
    assert first["offset"] == 0 and first["next_offset"] == 3
    assert len(first["items"]) == 3 and len({r["id"] for r in first["items"]}) == 3
    assert not first["reused_order"]
    assert client.post("/api/recipes/-3/interest").status_code == 200
    middle = page(first)
    assert middle["reused_order"] and middle["offset"] == first["next_offset"]
    assert middle["version"] == first["version"] and middle["total"] == first["total"]
    assert len(middle["items"]) == 3 and len({r["id"] for r in middle["items"]}) == 3
    last = page(middle)
    assert last["reused_order"] and last["offset"] == middle["next_offset"]
    assert last["version"] == first["version"] and last["total"] == first["total"]
    assert len(last["items"]) == 3 and len({r["id"] for r in last["items"]}) == 3
    assert client.put("/api/recipes/-8/interest").json["favorite"]
    # resume 即使遇到收藏变更也返回同一批且不重排。
    assert page(last, resume=True)["items"] == last["items"]
    # 收藏变更立即重排，重新生成一轮序列。
    refreshed = client.post("/api/ai/recommend", json={
        "recommendation_limit": 3, "version": last["version"], "offset": last["offset"],
    }).json
    assert not refreshed["reused_order"] and refreshed["version"] != first["version"]
    assert not refreshed["matching"]["cold_start"] and refreshed["matching"]["vector_total"] == 8
    assert refreshed["total"] == 8
    assert len(refreshed["items"]) == 3 and len({r["id"] for r in refreshed["items"]}) == 3
    # 收藏移除同样触发重排。
    assert client.delete("/api/recipes/-8/interest").status_code == 200
    removed = client.post("/api/ai/recommend", json={
        "recommendation_limit": 3, "version": refreshed["version"], "offset": 0,
    }).json
    assert not removed["reused_order"] and removed["version"] != refreshed["version"]
    assert removed["total"] == 8 and len(removed["items"]) == 3
    assert len({r["id"] for r in removed["items"]}) == 3

    # 两道不同食谱和重复点击不触发重排，第三道不同点击触发 clicks 重排。
    user = uuid4()
    with db.db_session() as conn:
        conn.execute("INSERT INTO users(id,phone,display_name,password_hash,password_algo,password_cost) VALUES(%s,'04','点击用户','x','x',1)", (user,))
        conn.commit()
    start = page(limit=2)
    assert not start["reused_order"] and start["offset"] == 0
    assert start["total"] == 8 and start["next_offset"] == 2
    assert len(start["items"]) == 2 and len({r["id"] for r in start["items"]}) == 2
    for rid in (-1, -1, -2):
        assert client.post(f"/api/recipes/{rid}/interest").status_code == 200
    second = page(start, limit=2)
    assert second["reused_order"] and second["version"] == start["version"]
    assert second["offset"] == start["next_offset"] and second["total"] == 8
    assert len(second["items"]) == 2 and len({r["id"] for r in second["items"]}) == 2
    assert client.post("/api/recipes/-4/interest").status_code == 200
    third = client.post("/api/ai/recommend", json={
        "recommendation_limit": 2, "version": second["version"], "offset": second["next_offset"],
    }).json
    assert not third["reused_order"] and third["version"] != start["version"]
    assert third["total"] == 8
    assert len(third["items"]) == 2 and len({r["id"] for r in third["items"]}) == 2
    index.close()


def test_agent_pages_and_favorites(database, monkeypatch, tmp_path):
    from backend.services import recipe_cover_service as covers

    app = Flask(__name__, static_folder=str(tmp_path / "static"))
    monkeypatch.setattr(covers, "UPLOAD_DIR", tmp_path / "static/uploads/recipe-covers")
    app.testing = True
    for module in (ai, profile, meals, recipes, admin):
        app.register_blueprint(module.bp, url_prefix=f"/api/{module.bp.name}")
    client = app.test_client()
    user = uuid4()
    claims = {"sub": str(user), "roles": ["admin"]}
    monkeypatch.setattr(auth.auth_service, "parse_access_token", lambda *a, **kw: claims)
    with db.db_session() as conn:
        conn.execute("INSERT INTO users(id,phone,display_name,password_hash,password_algo,password_cost) VALUES(%s,'01','测试','x','x',1)", (user,))
        conn.commit()
    body = {"nutrition_targets": {"protein": 30}, "taste_preferences": ["清淡"], "blocked_foods": ["苦瓜"]}
    assert client.put("/api/profile", json=body).status_code == 200
    ids = []
    for name, protein in [("甲菜", 5), ("乙菜", 15)]:
        data = dict(name=name, ingredients=[dict(name="豆腐")], nutrition_basis="per_serving",
                    nutrition_source="本地测试", nutrition={"protein": protein}, allergens_verified=True)
        response = client.post("/api/recipes", json=data)
        ids.append(response.json["recipe"]["id"])
    assert client.put(f"/api/recipes/{ids[0]}", json={"summary":"仅编辑简介"}).json["recipe"]["nutrition"]["protein"] == 5
    link = f"/api/recipes/{ids[0]}/interest"
    assert client.put(link).json["favorite"]
    assert client.post(link).json["favorite"]
    assert client.post(link).json["favorite"]
    assert len(client.get("/api/recipes/favorites").json["recipes"]) == 1
    with db.db_session() as conn:
        assert conn.execute("SELECT click_count FROM recipe_interactions WHERE user_id=%s",(user,)).fetchone()["click_count"] == 1
    claims["sub"] = str(uuid4())
    assert not client.get("/api/recipes/favorites").json["recipes"]
    claims["sub"] = str(user)
    record = client.post("/api/meals", json={"items":[{"food_name":"鸡蛋","weight_g":50,"nutrition":{"protein":20}}]})
    assert record.status_code == 201
    first = client.post("/api/ai/recommend", json={"recommendation_limit":1, "ai_enhance":True}).json
    assert first["nutrition"]["remaining"]["protein"] == 20
    assert first["matching"]["library_total"] == 10
    # total 为全部合格候选数；默认推荐每轮生成 3 批序列，分页只在生成序列内推进。
    assert first["matching"]["vector_total"] == first["total"] == 10
    assert len(first["items"]) == 1 and not first["reused_order"]
    assert first["offset"] == 0 and first["next_offset"] == 1
    page = {"version":first["version"], "offset":1, "recommendation_limit":1}
    with monkeypatch.context() as context:
        context.setattr(ai.recommendation_agent, "recommend", Mock(side_effect=AssertionError("换批不得重算")))
        second = client.post("/api/ai/agent/recommend",json=page).json
        assert len(second["items"]) == 1
        assert second["matching"] == first["matching"] and second["reused_order"]
        assert second["version"] == first["version"]
        assert second["offset"] == 1 and second["next_offset"] == 2
        assert second["total"] == 10
        third = client.post("/api/ai/agent/recommend", json={**page, "offset": second["next_offset"]}).json
        assert third["reused_order"] and third["version"] == first["version"]
        assert third["offset"] == 2 and third["next_offset"] == 3
        assert third["total"] == 10 and len(third["items"]) == 1
    # offset 达到本轮生成序列长度（limit=1 时为 3 批共 3 张）触发 round 重排。
    rotated = client.post("/api/ai/recommend", json={**page, "offset": third["next_offset"]}).json
    assert not rotated["reused_order"]
    assert rotated["offset"] == 0 and rotated["next_offset"] == 1
    assert rotated["total"] == 10 and len(rotated["items"]) == 1
    assert not client.delete(link).json["favorite"]
    assert client.put("/api/profile",json={**body,"allergies":["豆腐"]}).status_code == 200
    partial = client.put("/api/profile", json={"nutrition_targets":{"protein":15}})
    assert partial.json["profile"]["allergies"] == ["豆腐"]
    assert partial.json["profile"]["blocked_foods"] == ["苦瓜"]
    assert client.put("/api/profile", json={"nutrition_limits":{"protein":1}}).status_code == 400
    assert client.put(f"/api/recipes/{ids[0]}", json={"nutrition":{"protein":-1}}).status_code == 400
    new = client.post("/api/ai/recommend",json=page).json
    assert new["version"] != page["version"] and not new["items"]
    assert new["offset"] == new["next_offset"] == 0
    empty = client.post("/api/ai/recommend", json={**page, "version": new["version"]}).json
    assert not empty["items"] and empty["next_offset"] == 0
    assert client.get("/api/recipes/-1").json["recipe"]["id"] == -1
    assert client.get(f"/api/recipes/{ids[0]}").json["recipe"]["id"] == ids[0]
    assert client.delete("/api/meals", json={"meal_ids":[record.json["meal_id"]]}).status_code == 200
    assert not client.post("/api/ai/recommend", json=page).json["nutrition"]["has_records"]
    refill = Mock(return_value={"status":"queued", "job_id":5})
    monkeypatch.setattr(sync, "request_search", refill)
    missing = {"keyword":"宫保鸡丁"}
    assert client.post("/api/ai/recommend", json=missing).json["refill"]["job_id"] == 5
    assert client.post("/api/ai/recommend", json={**missing,"after_refill":True}).json["refill"] is None
    refill.assert_called_once_with(user, ["宫保鸡丁"], keyword="宫保鸡丁", hints=[], exact=True)
    claims["aud"] = "app"
    assert client.post("/api/admin/recipe_sources/cook1cook/today",json={}).status_code == 403
    claims["aud"] = "admin"
    assert sync.submit(sync.now_hk().date(), "refill")["status"] == "disabled"
    api = "/api/admin/recipe_sources/cook1cook"
    job = client.post(api + "/today", json={})
    assert job.status_code == 202 and job.json["status"] == "queued"
    assert client.post(api + "/today", json={}).json["job_id"] == job.json["job_id"]
    history = client.post(api + "/backfill", json={"date": "2020-02-03"})
    assert history.status_code == 202
    # 手动采集不依赖自动开关。用模拟站点验证真实队列、工作线程入口、待审核隔离和手动批准。
    crawler = Mock()
    crawler.cover.return_value = (Path(__file__).parents[1] / "static/recipe-covers/default-1.png").read_bytes()
    monkeypatch.setattr(sync.AiGatewayService, "is_available", lambda *a: True)
    monkeypatch.setattr(sync.AiGatewayService, "complete_json", lambda *a, **kw: {
        "summary": "豆腐清蒸後口感嫩滑，可補充蛋白質。"})
    crawler.discover.return_value = ({"1": ("https://cook1cook.com/zh-hk/recipe/1", "2020-02-03")}, [])
    crawler.detail.return_value = {"name":"测试蒸菜", "recipeIngredient":["豆腐 300克"],
                                  "image":"https://img.cook1cook.com/test.jpg", "nutrition":{"proteinContent":"8g"},
                                  "recipeInstructions":["清蒸"], "datePublished":"2020-02-03T08:00:00+08:00"}
    monkeypatch.setattr(sync, "RecipeCrawlerService", lambda progress: crawler)
    sync._tick()
    completed = client.get(f"{api}/jobs/{history.json['job_id']}").json
    assert completed["status"] == "completed" and completed["collected"] == 1
    assert client.get(f"{api}/jobs/{job.json['job_id']}").json["collected"] == 0
    crawler.detail.assert_called_once()
    assert not client.get("/api/recipes?keyword=测试蒸菜").json["recipes"]
    assert client.get(api + "/reviews?limit=0").json == {"items": [], "total": 1}
    review = client.get(api + "/reviews").json["items"][0]
    assert review["cover_url"].startswith("data:image/jpeg;base64,")
    review_id = review["review_id"]
    assert client.patch(f"{api}/reviews/{review_id}", json={"tags": ["清蒸"]}).json["recipe"]["tags"] == ["清蒸"]
    action = {"action": "approve", "ids": [review_id]}
    claims["aud"] = "app"
    assert client.get(api + "/reviews").status_code == 403
    assert client.post(api + "/reviews", json=action).status_code == 403
    claims["aud"] = "admin"
    assert client.post(api + "/reviews", json=action).json["count"] == 1
    assert client.post(api + "/reviews", json=action).status_code == 400
    stored = client.get("/api/recipes?keyword=测试蒸菜").json["recipes"][0]
    assert stored["name"] == "测试蒸菜" and "蛋白质" in stored["summary"]
    assert stored["cover_url"].startswith(covers.UPLOAD_PATH)
    image = client.get(stored["cover_url"])
    assert image.status_code == 200 and image.mimetype == "image/jpeg"
    with app.test_request_context("/api/ai/recommend"):
        assert ai._normalize_recipe_cover_item(stored)["cover_url"] == stored["cover_url"]
    assert client.post("/api/admin/recipe_sources/cook1cook/today",json={"url":"bad"}).status_code == 400
    claims["roles"] = []
    assert client.post("/api/admin/recipe_sources/cook1cook/today",json={}).status_code == 403


def test_crawl_once_and_preserve_manual_changes(database, monkeypatch, tmp_path):
    from backend.services import recipe_cover_service as covers

    monkeypatch.setattr(covers, "UPLOAD_DIR", tmp_path)
    target = sync.now_hk().date()
    crawler = Mock()
    crawler.cover.return_value = (Path(__file__).parents[1] / "static/recipe-covers/default-2.jpg").read_bytes()
    crawler.discover.return_value = ({"7": ("https://cook1cook.com/zh-hk/recipe/7", "v1")}, [])
    crawler.detail.return_value = {"name":"测试番茄炒蛋", "recipeIngredient":["番茄 100克"],"recipeInstructions":["炒熟"],
                                   "image":["https://img.cook1cook.com/test.jpg"], "nutrition":{"fiberContent":"2g"},
                                   "datePublished":datetime.combine(target, datetime.min.time(),HONG_KONG).isoformat()}
    with db.db_session() as conn:
        conn.autocommit = True
        source = conn.execute("UPDATE recipe_sources SET enabled=true WHERE name='Cook1Cook' RETURNING id").fetchone()["id"]
        job = sync.submit(target)
        assert job["job_id"] == sync.submit(target)["job_id"]
        repo = RecipeRepository()
        agent = Mock()
        agent.gateway.complete_json.return_value = {"summary": "番茄炒熟后口感軟嫩，可以補充膳食纖維。"}

        def run():
            return sync._scan(conn, source, target, sync.now_hk(), crawler, agent.gateway)

        assert run()["collected"] == 1
        assert run()["skipped"] == 1
        crawler.detail.assert_called_once()
        assert not conn.execute("SELECT id FROM recipes WHERE external_id='7'").fetchone()
        assert not list(tmp_path.iterdir())
        review_id = sync.review.page(1, 0)["items"][0]["review_id"]
        edited = sync.review.edit(review_id, {"tags": ["營養", "家常菜"]})
        assert edited["tags"] == ["营养", "家常菜"]
        with monkeypatch.context() as context:
            context.setattr(sync.review, "RecommendationAgent", lambda: agent)
            agent.reindex.return_value = 0
            with pytest.raises(ValueError, match="向量构建失败"):
                sync.review.decide("approve", [review_id], uuid4())
            assert agent.reindex.call_args.args[0][0]["summary"] == edited["summary"]
            assert not list(tmp_path.iterdir())
            assert not conn.execute("SELECT id FROM recipes WHERE external_id='7'").fetchone()
            assert sync.review.page(1, 0)["items"][0]["review_id"] == review_id
        sync.review.decide("approve", [review_id], uuid4())
        rid = conn.execute("SELECT id FROM recipes WHERE external_id='7'").fetchone()["id"]
        stored = repo.by_ids([rid])[0]
        assert stored["summary"] == "番茄炒熟后口感软嫩，可以补充膳食纤维。"
        assert stored["cover_url"].startswith(covers.UPLOAD_PATH)
        assert (tmp_path / Path(stored["cover_url"]).name).is_file()
        conn.execute("UPDATE recipes SET cover_url='https://img.cook1cook.com/test.jpg' WHERE id=%s", (rid,))
        conn.execute("UPDATE cook1cook_catalog SET digest='legacy' WHERE external_id='7'")
        assert repo.by_ids([rid])[0]["cover_url"] is None
        assert sync.repair_legacy(conn, source, crawler, agent.gateway, 10)["collected"] == 1
        review_id = sync.review.page(1, 0)["items"][0]["review_id"]
        sync.review.decide("approve", [review_id], uuid4())
        assert repo.by_ids([rid])[0]["cover_url"] == stored["cover_url"]
        assert sync.repair_legacy(conn, source, crawler, agent.gateway, 10)["discovered"] == 0
        repo.update_recipe(rid, {"name":"人工确认菜名"})
        crawler.discover.return_value[0]["7"] = (crawler.discover.return_value[0]["7"][0],"v2")
        crawler.detail.return_value["name"] = "被改动的菜名"
        assert run()["collected"] == 1
        review_id = sync.review.page(1, 0)["items"][0]["review_id"]
        with pytest.raises(ValueError, match="人工编辑"):
            sync.review.decide("approve", [review_id], uuid4())
        sync.review.decide("reject", [review_id], uuid4())
        assert repo.by_ids([rid])[0]["name"] == "人工确认菜名"
        assert sync.repair_legacy(conn, source, crawler, agent.gateway, 10)["discovered"] == 0
        crawler.discover.return_value = ({"9": ("https://cook1cook.com/recipe/9", "v1")}, [])
        crawler.detail.return_value.pop("image")
        agent.gateway.complete_json.reset_mock()
        agent.reindex.reset_mock()
        assert run()["pending"] == 1
        agent.gateway.complete_json.assert_not_called()
        agent.reindex.assert_not_called()
        assert not conn.execute("SELECT id FROM recipes WHERE external_id='9'").fetchone()
        crawler.detail.return_value["image"] = ["https://img.cook1cook.com/test.jpg"]
        monkeypatch.setattr(sync, "DETAIL_LIMIT", 1)
        crawler.discover.return_value = ({str(i): (f"https://cook1cook.com/recipe/{i}", "") for i in (11,12)}, [])
        crawler.detail.reset_mock()
        assert run()["pending"] >= 1
        run()
        assert len({call.args[0] for call in crawler.detail.call_args_list}) == 2
        crawler.discover.return_value = ({
            "21": ("https://cook1cook.com/recipe/21", "2020-02-03T05:30:00+08:00"),
            "22": ("https://cook1cook.com/recipe/22", "2025-02-03T06:00:00+08:00")
        }, [])
        # 历史回拉应优先核实请求日附近的记录，但不能按修改时间强行入库。
        day = datetime(2020, 2, 3).date()
        crawler.detail.reset_mock()
        result = sync._scan(conn, source, day, sync.now_hk(), crawler, Mock(), manual=True)
        crawler.detail.assert_called_once_with("https://cook1cook.com/recipe/21")
        assert result["discovered"] == 0 and result["pending"] == 1


def test_rank_and_page_10k(database, monkeypatch, tmp_path, capsys):
    """固定本地语料，计入接口、数据库查询和快照落库，隔离线上模型及向量文件。"""
    from time import perf_counter
    from ai_end.services.literec_service import RecipeVectorIndex
    from backend.services.recommendation_agent import RecommendationAgent

    app = Flask(__name__)
    app.testing = True
    app.register_blueprint(ai.bp, url_prefix="/api/ai")
    user = uuid4()
    monkeypatch.setattr(auth.auth_service, "parse_access_token", lambda *a, **kw: {"sub": str(user)})
    with db.db_session() as conn:
        conn.execute("INSERT INTO users(id,phone,display_name,password_hash,password_algo,password_cost) VALUES(%s,'02','性能','x','x',1)", (user,))
        conn.execute("INSERT INTO health_profiles(user_id,taste_preferences,nutrition_targets) VALUES(%s,ARRAY['清淡'],'{\"protein\":80}')", (user,))
        meal = conn.execute("INSERT INTO meals(user_id,meal_type,eaten_at) VALUES(%s,'lunch',now()) RETURNING id", (user,)).fetchone()
        conn.execute("""INSERT INTO meal_items(meal_id,food_name,weight_g,nutrition)
                      VALUES(%s,'鸡蛋',50,'{"protein":20}')""", (meal["id"],))
        conn.execute("""INSERT INTO recipes(name,tags,ingredients,nutrition,features)
            SELECT '测试菜'||i, ARRAY['万条测试'], '[{"name":"豆腐"}]'::jsonb,
                   jsonb_build_object('protein',i % 30),
                   '{"nutrition_source":"本地样本","nutrition_basis":"per_serving","flavors":["清淡"]}'::jsonb
            FROM generate_series(1,10000) i""")
        conn.commit()
    gateway = Mock()
    gateway.pool_enabled.return_value = False
    index = RecipeVectorIndex(tmp_path / "benchmark.sqlite")
    agent = RecommendationAgent(gateway=gateway, index=index)
    monkeypatch.setattr(ai, "recommendation_agent", agent)
    monkeypatch.setattr(sync, "request_refill", Mock(side_effect=AssertionError("不应补库")))
    client = app.test_client()
    params = {"tag": "万条测试", "recommendation_limit": 4}
    def run(extra):
        start = perf_counter()
        response = client.post("/api/ai/recommend", json={**params, **extra})
        elapsed = (perf_counter() - start) * 1000
        assert response.status_code == 200
        # 标签搜索保持确定性完整分页，total 始终等于全部合格候选数。
        assert response.json["total"] == response.json["matching"]["eligible_total"] >= 10000
        assert response.json["matching"]["vector_total"] == response.json["matching"]["library_total"] >= 10000
        assert response.json["matching"]["vector_mode"] == "local"
        return response.json, elapsed
    first, pages, order = [], [], None
    for _ in range(20):
        with db.db_session() as conn:
            conn.execute("UPDATE users SET recommendation_version=recommendation_version+1 WHERE id=%s", (user,))
            conn.commit()
        result, ms = run({})
        first.append(ms)
        current = [row["id"] for row in result["items"]]
        if order is None:
            order = current
        else:
            assert current == order
    seen = set(order)
    monkeypatch.setattr(agent, "recommend", Mock(side_effect=AssertionError("换批不得重排")))
    for i in range(1, 21):
        batch, ms = run({"offset": i * 4, "version": result["version"]})
        pages.append(ms)
        expected = order[i * 4:i * 4 + 4]
        assert [row["id"] for row in batch["items"]] == expected
        ids = set(expected)
        assert len(ids) == 4 and seen.isdisjoint(ids)
        seen.update(ids)
    index.close()
    sync.request_refill.assert_not_called()
    gateway.complete_json.assert_not_called()
    gateway.embed_texts.assert_not_called()
    with capsys.disabled():
        print(f"10k 接口 单并发 各20次 P95 首批 {sorted(first)[18]:.1f}ms 换批 {sorted(pages)[18]:.1f}ms 冷启动 {first[0]:.1f}ms")


def test_targeted_search_and_review_visibility(database, monkeypatch, tmp_path):
    from backend.repository.recommendation_repository import interests
    from backend.services import recipe_cover_service as covers

    app = Flask(__name__)
    app.testing = True
    for module in (ai, profile, recipes, admin):
        app.register_blueprint(module.bp, url_prefix=f"/api/{module.bp.name}")
    client = app.test_client()
    user, other = uuid4(), uuid4()
    claims = {"sub": str(user), "aud": "app"}
    monkeypatch.setattr(auth.auth_service, "parse_access_token", lambda *a, **kw: claims)
    monkeypatch.setattr(covers, "UPLOAD_DIR", tmp_path)
    with db.db_session() as conn, conn.transaction():
        for phone, uid in (("81", user), ("82", other)):
            conn.execute("INSERT INTO users(id,phone,display_name,password_hash,password_algo,password_cost) VALUES(%s,%s,'搜索用户','x','x',1)", (uid, phone))
    crawler = Mock()
    crawler.categories.return_value = [("307", "四川菜")]
    crawler.category_page.return_value = ([{"id": "80001", "title": "测试宮保雞丁"},
                                          {"id": "80002", "title": "川味拌面"}], 2)
    crawler.cover.return_value = (Path(__file__).parents[1] / "static/recipe-covers/default-2.jpg").read_bytes()
    crawler.detail.return_value = {"name": "测试宮保雞丁", "recipeIngredient": ["鸡肉 100克"],
                                   "recipeInstructions": ["将鸡肉炒熟"], "image": "https://img.cook1cook.com/test.jpg",
                                   "nutrition": {"proteinContent": "10g"}, "datePublished": "2024-05-12T09:00:00+08:00"}
    monkeypatch.setattr(sync, "RecipeCrawlerService", lambda progress: crawler)
    monkeypatch.setattr(sync.AiGatewayService, "pool_enabled", lambda *a: False)
    monkeypatch.setattr(sync.AiGatewayService, "is_available", lambda *a: True)
    monkeypatch.setattr(sync.AiGatewayService, "complete_json", lambda *a, **kw: {"summary": "鸡肉炒熟后鲜香，可补充蛋白质。"})
    monkeypatch.setattr(sync, "request_refill", Mock(side_effect=AssertionError("不可按日期搜索")))
    search = client.post("/api/ai/recommend", json={"keyword": "测试宫保鸡丁"}).json
    assert search["matching"]["tool"] == "exact" and not search["items"]
    job = search["refill"]["job_id"]
    endpoint = f"/api/recipes/refill/{job}"
    assert client.get(endpoint).json["status"] == "queued"
    sync._tick(search=True)
    result = client.get(endpoint)
    assert result.status_code == 200 and result.cache_control.no_store
    assert len(result.json["previews"]) == 1
    preview = result.json["previews"][0]
    assert preview["name"] == "测试宫保鸡丁" and preview["id"] == 0
    cached = client.get(endpoint, query_string={"cover": preview["review_id"]}).json
    assert "cover_url" not in cached["previews"][0] and 0 < cached["expires_in"] <= 1800
    assert preview["cover_url"].startswith("data:image/jpeg;base64,") and not list(tmp_path.iterdir())
    assert not client.get("/api/recipes?keyword=测试宫保鸡丁").json["recipes"]
    crawler.detail.assert_called_once_with("https://cook1cook.com/zh-hk/recipe/80001")
    claims["sub"] = str(other)
    assert client.get(endpoint).status_code == 404
    claims["sub"] = str(user)
    assert client.put("/api/profile", json={"blocked_foods": ["鸡肉"]}).status_code == 200
    assert not client.get(endpoint).json["previews"]
    assert client.put("/api/profile", json={"blocked_foods": []}).status_code == 200
    assert client.get(endpoint).json["previews"]
    sync.review.decide("reject", [preview["review_id"]], other)
    assert not client.get(endpoint).json["previews"]
    assert not client.get("/api/recipes?keyword=测试宫保鸡丁").json["recipes"]
    assert interests(user)["search_preferences"] == []
    fuzzy = {"keyword": "最近想吃清淡的，最好有肉"}
    response = client.post("/api/ai/recommend", json=fuzzy).json
    assert response["matching"]["tool"] == "semantic"
    assert set(interests(user)["search_preferences"]) == {"清淡", "肉类"}
    assert not interests(other)["search_preferences"]
    again = client.post("/api/ai/recommend", json={**fuzzy, "resume": True, "version": response["version"]}).json
    assert again["refill"] is None and again["reused_order"]
    with db.db_session() as conn:
        assert conn.execute("SELECT max(hits) FROM recipe_search_interests WHERE user_id=%s", (user,)).fetchone()["max"] == 1


def test_admin_goal_and_task_control(database):
    with db.db_session() as conn, conn.transaction():
        conn.execute("UPDATE cook1cook_jobs SET status='stopped' WHERE trigger_type='admin' AND status='queued'")
    count = len(RecipeRepository().list_recipes(scope="server")) + sync.review.page(1, 0)["total"]
    task = sync.submit_plan("按差额补齐", count + 3, "total", [], [])
    assert task["goal"] == 3
    job_id = task["job_id"]
    assert sync.control(job_id, "pause")["status"] == "paused"
    assert sync.control(job_id, "resume")["status"] == "queued"
    assert sync.control(job_id, "stop")["status"] == "stopped"
    with pytest.raises(ValueError):
        sync.control(job_id, "resume")
    assert sync.submit_plan("无需新增", count, "total", [], [])["status"] == "completed"


def test_admin_directed_collection_replaces_skips_and_approves_batch(database, monkeypatch, tmp_path):
    from backend.services import recipe_cover_service as covers

    monkeypatch.setattr(covers, "UPLOAD_DIR", tmp_path)
    with db.db_session() as conn, conn.transaction():
        conn.execute("UPDATE recipe_sources SET enabled=false WHERE name='Cook1Cook'")
    crawler = Mock()
    crawler.categories.return_value = [("307", "四川菜")]
    crawler.category_page.return_value = ([
        {"id": str(i), "title": name} for i, name in enumerate(
            ["川味豆腐甲", "川味豆腐甲", "川味豆腐甜品", "失效菜", "川味豆腐乙", "多余菜"], 81001)
    ], 6)
    crawler.cover.return_value = (Path(__file__).parents[1] / "static/recipe-covers/default-1.png").read_bytes()
    def detail(url):
        i = int(url.split("/")[-1]) - 81001
        if i == 3:
            raise ValueError("详情未找到")
        return {"name": crawler.category_page.return_value[0][i]["title"], "recipeIngredient": ["豆腐 200克"],
                "image": "https://img.cook1cook.com/test.jpg", "nutrition": {"proteinContent": "8g"},
                "recipeInstructions": ["清蒸"], "datePublished": "2024-03-03T08:00:00+08:00"}

    crawler.detail.side_effect = detail
    monkeypatch.setattr(sync, "RecipeCrawlerService", lambda progress: crawler)
    monkeypatch.setattr(sync.AiGatewayService, "is_available", lambda *a: True)
    monkeypatch.setattr(sync.AiGatewayService, "complete_json", lambda *a, **kw: {
        "summary": "清蒸豆腐细嫩入味，可以补充蛋白质。"})
    job = sync.submit_plan("采集两道川菜，排除甜品", 2, "add", ["川菜"], ["甜品"])
    sync._tick()
    result = sync.get_job(job["job_id"])
    assert result["status"] == "completed" and result["collected"] == 2
    assert result["checked"] == 5 and result["failed"] == 1 and result["skipped"] == 2
    assert not list(tmp_path.iterdir())
    reviews = [row["review_id"] for row in sync.review.page(10, 0)["items"] if row["name"].startswith("川味豆腐")]
    assert len(reviews) == 2 and not RecipeRepository().list_recipes(keyword="川味豆腐")
    assert sync.review.decide("approve", reviews, uuid4()) == {"count": 2}
    assert len(RecipeRepository().list_recipes(keyword="川味豆腐")) == 2
