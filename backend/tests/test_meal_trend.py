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
