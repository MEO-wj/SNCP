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
    def item(hour, meal, weight):
        return dict(meal_id=meal, eaten_at=datetime(2026, 1, 1, hour, tzinfo=timezone.utc),
                    weight_g=weight, nutrition={"calories": 80, "protein": 2, "carbs": 8, "fat": 1})

    with patch.object(meals.meal_repo, "trend_items", return_value=[
        item(15, 1, 100), item(16, 2, 50), item(16, 2, 100), item(18, 3, 200),
    ]) as query:
        response = client.get("/api/meals/trend?user_id=99", headers={"X-Client-Timezone": "Asia/Shanghai"})
        query.assert_called_once_with(UUID(int=1), datetime(2025, 12, 26, 16, tzinfo=timezone.utc),
                                     datetime(2026, 1, 2, 16, tzinfo=timezone.utc))
    days = response.get_json()["days"]
    assert len(days) == 7
    assert days[0] == {"date": "2025-12-27", "totals": None, "meals": 0}
    assert days[-2]["totals"]["calories"] == 80
    assert days[-1] == {"date": "2026-01-02", "meals": 2,
                        "totals": {"calories": 280, "protein": 7, "fat": 3.5, "carbs": 28}}


def test_trend_previous_week(client):
    with patch.object(meals.meal_repo, "trend_items", return_value=[]):
        days = client.get("/api/meals/trend?week=1").get_json()["days"]
    assert days[0]["date"] == "2025-12-20"
    assert days[-1]["date"] == "2025-12-26"
    assert all(day["totals"] is None for day in days)


@pytest.mark.parametrize("week", ["-1", "abc", "99999999999"])
def test_trend_rejects_bad_week(client, week):
    assert client.get("/api/meals/trend?week=" + week).status_code == 400
