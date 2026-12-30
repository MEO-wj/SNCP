"""仅在安装 pgserver 时运行，固定使用独立的临时库，禁止测试连接线上数据库。"""
from datetime import datetime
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
        params = {"recommendation_limit": limit}
        if previous:
            params.update(version=previous["version"], offset=previous["offset" if resume else "next_offset"])
        return client.post("/api/ai/recommend", json=params).json

    first = page()
    assert first["matching"]["cold_start"] and first["matching"]["vector_total"] == 0
    assert [r["id"] for r in first["items"]] == [-1, -2, -3]
    assert client.post("/api/recipes/-3/interest").status_code == 200
    middle = page(first)
    assert middle["reused_order"] and middle["offset"] == 3
    last = page(middle)
    assert [r["id"] for r in last["items"]] == [-7, -8, -1]
    assert client.put("/api/recipes/-8/interest").json["favorite"]
    assert page(last, resume=True)["items"] == last["items"]
    updated = page(last)
    assert not updated["matching"]["cold_start"] and updated["matching"]["vector_total"] == 8
    assert not updated["reused_order"] and updated["offset"] == 0
    assert updated["version"] != first["version"]
    assert updated["items"][0]["id"] in (-3, -8)
    assert page(last)["items"] == updated["items"]
    full = page(limit=8)
    assert full["next_offset"] == 9
    rotated = page(full, limit=8)
    assert rotated["reused_order"] and rotated["offset"] == 1
    assert client.delete("/api/recipes/-8/interest").status_code == 200
    refreshed = page(rotated, limit=8)
    assert not refreshed["reused_order"] and refreshed["offset"] == 0
    assert refreshed["items"][0]["id"] == -3
    index.close()


def test_agent_pages_and_favorites(database, monkeypatch):
    app = Flask(__name__)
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
    assert first["items"][0]["recipe_id"] == ids[1]
    assert first["nutrition"]["remaining"]["protein"] == 20
    assert first["matching"]["library_total"] == 10
    assert first["matching"]["vector_total"] == first["total"] == 10
    assert not first["reused_order"]
    page = {"version":first["version"], "offset":1, "recommendation_limit":1}
    with monkeypatch.context() as context:
        context.setattr(ai.recommendation_agent, "recommend", Mock(side_effect=AssertionError("换批不得重算")))
        second = client.post("/api/ai/agent/recommend",json=page).json
        assert second["items"][0]["recipe_id"] == ids[0]
        assert second["matching"] == first["matching"] and second["reused_order"]
        def batch(offset, limit):
            params = {**page, "offset": offset, "recommendation_limit": limit}
            return client.post("/api/ai/recommend", json=params).json

        order = batch(0, 10)["items"]
        assert len({row["id"] for row in order}) == 10
        for offset in (0, 4, 8, 2, 10):
            result = batch(offset, 4)
            assert result["items"] == [order[(offset+i) % 10] for i in range(4)]
            assert result["next_offset"] == offset % 10 + 4
        small = batch(1, 16)
        assert small["items"] == order[1:] + order[:1]
        assert small["next_offset"] == 12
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
    monkeypatch.setattr(sync, "request_refill", refill)
    missing = {"keyword":"没有符合条件的食谱"}
    assert client.post("/api/ai/recommend", json=missing).json["refill"]["job_id"] == 5
    assert client.post("/api/ai/recommend", json={**missing,"after_refill":True}).json["refill"] is None
    refill.assert_called_once_with()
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
    # 手动采集不依赖自动开关。用模拟站点验证真实队列、工作线程入口、入库和任务查询。
    crawler = Mock()
    crawler.discover.return_value = ({"1": ("https://cook1cook.com/zh-hk/recipe/1", "2020-02-03")}, [])
    crawler.detail.return_value = {"name":"测试蒸菜", "recipeIngredient":["豆腐 300克"],
                                  "recipeInstructions":["清蒸"], "datePublished":"2020-02-03T08:00:00+08:00"}
    monkeypatch.setattr(sync, "RecipeCrawlerService", lambda progress: crawler)
    sync._tick()
    completed = client.get(f"{api}/jobs/{history.json['job_id']}").json
    assert completed["status"] == "completed" and completed["created"] == 1
    assert client.get(f"{api}/jobs/{job.json['job_id']}").json["created"] == 0
    crawler.detail.assert_called_once()
    assert client.get("/api/recipes?keyword=测试蒸菜").json["recipes"][0]["name"] == "测试蒸菜"
    assert client.post("/api/admin/recipe_sources/cook1cook/today",json={"url":"bad"}).status_code == 400
    claims["roles"] = []
    assert client.post("/api/admin/recipe_sources/cook1cook/today",json={}).status_code == 403


def test_crawl_once_and_preserve_manual_changes(database, monkeypatch):
    target = sync.now_hk().date()
    crawler = Mock()
    crawler.discover.return_value = ({"7": ("https://cook1cook.com/zh-hk/recipe/7", "v1")}, [])
    crawler.detail.return_value = {"name":"测试番茄炒蛋", "recipeIngredient":["番茄 100克"],"recipeInstructions":["炒熟"],
                                   "datePublished":datetime.combine(target, datetime.min.time(),HONG_KONG).isoformat()}
    with db.db_session() as conn:
        conn.autocommit = True
        source = conn.execute("UPDATE recipe_sources SET enabled=true WHERE name='Cook1Cook' RETURNING id").fetchone()["id"]
        job = sync.submit(target)
        assert job["job_id"] == sync.submit(target)["job_id"]
        repo = RecipeRepository()
        agent = Mock()

        def run():
            return sync._scan(conn, source, target, sync.now_hk(), crawler, repo, Mock(), agent)

        agent.reindex.side_effect = ValueError("模拟向量服务故障")
        assert run()["pending"] == 1
        assert not conn.execute("SELECT id FROM recipes WHERE external_id='7'").fetchone()
        agent.reindex.side_effect = None
        assert run()["created"] == 1
        assert run()["skipped"] == 1
        crawler.detail.assert_called_once()
        assert agent.reindex.call_count == 2
        rid = conn.execute("SELECT id FROM recipes WHERE external_id='7'").fetchone()["id"]
        repo.update_recipe(rid, {"name":"人工确认菜名"})
        crawler.discover.return_value[0]["7"] = (crawler.discover.return_value[0]["7"][0],"v2")
        crawler.detail.return_value["name"] = "被改动的菜名"
        assert run()["pending"] == 1
        assert repo.by_ids([rid])[0]["name"] == "人工确认菜名"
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
        result = sync._scan(conn, source, day, sync.now_hk(), crawler, repo, Mock(), agent, manual=True)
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
        assert response.json["total"] == 10000
        assert response.json["matching"]["vector_total"] == response.json["matching"]["library_total"] >= 10000
        assert response.json["matching"]["vector_mode"] == "local"
        return response.json, elapsed
    first, pages = [], []
    for _ in range(20):
        with db.db_session() as conn:
            conn.execute("UPDATE users SET recommendation_version=recommendation_version+1 WHERE id=%s", (user,))
            conn.commit()
        result, ms = run({})
        first.append(ms)
    seen = {r["id"] for r in result["items"]}
    monkeypatch.setattr(agent, "recommend", Mock(side_effect=AssertionError("换批不得重排")))
    for i in range(1, 21):
        batch, ms = run({"offset": i * 4, "version": result["version"]})
        pages.append(ms)
        ids = {r["id"] for r in batch["items"]}
        assert len(ids) == 4 and seen.isdisjoint(ids)
        seen.update(ids)
    index.close()
    sync.request_refill.assert_not_called()
    gateway.complete_json.assert_not_called()
    gateway.embed_texts.assert_not_called()
    with capsys.disabled():
        print(f"10k 接口 单并发 各20次 P95 首批 {sorted(first)[18]:.1f}ms 换批 {sorted(pages)[18]:.1f}ms 冷启动 {first[0]:.1f}ms")
