from datetime import date, datetime, timezone
from unittest.mock import patch
from uuid import UUID

import pytest
from flask import Flask

from backend.routes import meals


@pytest.fixture
def client():
    app = Flask(__name__)
    app.register_blueprint(meals.bp, url_prefix="/api/meals")
    with patch("backend.routes.auth.auth_service.parse_access_token", return_value={"sub": str(UUID(int=1))}), \
         patch.object(meals, "get_request_local_date", return_value=date(2026, 1, 2)):
        yield app.test_client()


def test_trend_requires_login():
    app = Flask(__name__)
    app.register_blueprint(meals.bp, url_prefix="/api/meals")
    assert app.test_client().get("/api/meals/trend").status_code == 401


def test_trend_groups_local_dates_and_scales_portions(client):
    def item(hour, meal, weight, name):
        return dict(meal_id=meal, meal_type="lunch", eaten_at=datetime(2026, 1, 1, hour, tzinfo=timezone.utc),
                    note="测试餐次", food_name=name, food_category="菜品", weight_g=weight, source="manual",
                    nutrition={"calories": 80, "protein": 2, "carbs": 8, "fat": 1})

    with patch.object(meals.meal_repo, "trend_items", return_value=[
        item(15, 1, 100, "米饭"), item(16, 2, 50, "鸡蛋"), item(16, 2, 100, "青菜"), item(18, 3, 200, "牛肉面"),
    ]) as query:
        response = client.get("/api/meals/trend?user_id=99", headers={"X-Client-Timezone": "Asia/Shanghai"})
        query.assert_called_once_with(UUID(int=1), datetime(2025, 12, 26, 16, tzinfo=timezone.utc),
                                     datetime(2026, 1, 2, 16, tzinfo=timezone.utc))
    days = response.get_json()["days"]
    assert len(days) == 7
    assert days[0] == {"date": "2025-12-27", "totals": None, "meals": 0, "records": []}
    assert days[-2]["date"] == "2026-01-01"
    assert days[-2]["meals"] == 1
    assert days[-2]["totals"] == {"calories": 80, "protein": 2, "fat": 1, "carbs": 8}
    assert len(days[-2]["records"]) == 1
    assert days[-2]["records"][0]["meal_id"] == 1
    assert days[-2]["records"][0]["eaten_at"] == "2026-01-01T15:00:00+00:00"
    assert days[-2]["records"][0]["local_time"] == "23:00"
    assert days[-2]["records"][0]["totals"] == {"calories": 80, "protein": 2, "fat": 1, "carbs": 8}
    assert days[-2]["records"][0]["items"][0]["food_name"] == "米饭"
    # 跨日边界：UTC 15 点属于本地 1 日，UTC 16 点归入本地次日，同一餐的多条食物不能拆散计数。
    assert days[-1]["date"] == "2026-01-02"
    assert days[-1]["meals"] == 2
    assert days[-1]["totals"] == {"calories": 280, "protein": 7, "fat": 3.5, "carbs": 28}
    assert [record["meal_id"] for record in days[-1]["records"]] == [2, 3]
    assert len(days[-1]["records"][0]["items"]) == 2
    assert days[-1]["records"][0]["eaten_at"] == "2026-01-01T16:00:00+00:00"
    assert days[-1]["records"][0]["local_time"] == "00:00"
    assert days[-1]["records"][0]["totals"] == {"calories": 120, "protein": 3, "fat": 1.5, "carbs": 12}
    assert days[-1]["records"][1]["meal_id"] == 3
    assert days[-1]["records"][1]["eaten_at"] == "2026-01-01T18:00:00+00:00"
    assert days[-1]["records"][1]["local_time"] == "02:00"
    assert days[-1]["records"][1]["totals"] == {"calories": 160, "protein": 4, "fat": 2, "carbs": 16}
    assert sum(len(day["records"]) for day in days) == 3


def test_trend_previous_week(client):
    with patch.object(meals.meal_repo, "trend_items", return_value=[]):
        days = client.get("/api/meals/trend?week=1").get_json()["days"]
    assert days[0]["date"] == "2025-12-20"
    assert days[-1]["date"] == "2025-12-26"
    assert all(day["totals"] is None for day in days)
    assert all(day["records"] == [] for day in days)


@pytest.mark.parametrize("week", ["-1", "abc", "99999999999"])
def test_trend_rejects_bad_week(client, week):
    assert client.get("/api/meals/trend?week=" + week).status_code == 400


@pytest.mark.parametrize("kind", ["breakfast", "lunch", "dinner", "snack"])
def test_save_preserves_explicit_type_even_in_evening(client, kind):
    with patch.object(meals.meal_repo, "create_meal", return_value=(42, True)) as create, \
         patch.object(meals, "bump_user_state_version"):
        response = client.post("/api/meals", json={
            "meal_type": kind, "eaten_at": "2026-01-02T11:00:00Z",
            "items": [{"food_name": "米饭", "weight_g": 150}],
        }, headers={"X-Client-Timezone": "Asia/Shanghai"})
    assert response.status_code == 201
    assert create.call_args.kwargs["meal_type"] == kind


def test_only_infer_meal_type_for_legacy_clients(client):
    with patch.object(meals.meal_repo, "create_meal", return_value=(42, True)) as create, \
         patch.object(meals, "bump_user_state_version"):
        response = client.post("/api/meals", json={
            "eaten_at": "2026-01-02T11:00:00Z", "items": [{"food_name": "饺子"}],
        }, headers={"X-Client-Timezone": "Asia/Shanghai"})
        assert response.status_code == 201
        assert create.call_args.kwargs["meal_type"] == "dinner"
        assert client.post("/api/meals", json={"meal_type": "unknown"}).status_code == 400
        assert create.call_count == 1


def test_delete_requires_login():
    app = Flask(__name__)
    app.register_blueprint(meals.bp, url_prefix="/api/meals")
    assert app.test_client().delete("/api/meals", json={"meal_ids": [8]}).status_code == 401


@pytest.mark.parametrize("ids", [None, [], 1, "4", [True], [0], [-2], [1, "2"], [1.2], [2**63]])
def test_delete_rejects_invalid_ids(client, ids):
    with patch.object(meals.meal_repo, "delete_meals") as delete:
        assert client.delete("/api/meals", json={"meal_ids": ids}).status_code == 400
        delete.assert_not_called()


@pytest.mark.parametrize("matched", [1, 2])
def test_delete_uses_authenticated_owner_and_rolls_back_partial_matches(client, matched):
    with patch("backend.repository.meal_repository.db_session") as db, \
         patch.object(meals, "bump_user_state_version") as invalidate:
        conn = db.return_value.__enter__.return_value
        cursor = conn.cursor.return_value.__enter__.return_value
        cursor.rowcount = matched
        response = client.delete("/api/meals", json={
            "user_id": str(UUID(int=9)), "meal_ids": [8, 5, 8],
        })
        sql, args = cursor.execute.call_args.args
        assert "WHERE user_id = %s AND id = ANY(%s)" in sql
        assert args == (UUID(int=1), [5, 8])
        if matched == 2:
            assert response.get_json() == {"deleted": 2}
            conn.commit.assert_called_once()
            invalidate.assert_called_once_with(UUID(int=1))
        else:
            assert response.status_code == 409
            conn.rollback.assert_called_once()
            conn.commit.assert_not_called()
            invalidate.assert_not_called()
