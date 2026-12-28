from __future__ import annotations

import importlib.util
import inspect
from unittest.mock import MagicMock, Mock, patch

from flask import Flask

from backend.repository.meal_repository import MealRepository
from backend.repository.profile_repository import ProfileRepository
from backend.repository.recipe_repository import RecipeRepository
from backend.routes import __all__ as route_modules
from backend.routes import recipes as recipes_route
from backend.services import nutrition_service
import backend.db as db_module


AUTH_HEADERS = {"Authorization": "Bearer test-token"}


def _build_app(blueprint, url_prefix: str) -> Flask:
    app = Flask(__name__)
    app.config["TESTING"] = True
    app.register_blueprint(blueprint, url_prefix=url_prefix)
    return app


def _patch_auth_claims():
    return patch(
        "backend.routes.auth.auth_service.parse_access_token",
        return_value={"sub": "00000000-0000-0000-0000-000000000001", "roles": ["admin"]},
    )


def test_dashboard_blueprint_and_cache_removed() -> None:
    assert "dashboard" not in route_modules
    assert importlib.util.find_spec("backend.routes.dashboard") is None
    from backend.services import cache_service

    assert not hasattr(cache_service, "get_dashboard_today_cache")
    assert not hasattr(cache_service, "set_dashboard_today_cache")
    assert not hasattr(cache_service, "_dashboard_today_key")


def test_profile_goals_routes_and_repository_removed() -> None:
    from backend.routes import profile as profile_route

    assert not hasattr(profile_route, "get_goals")
    assert not hasattr(profile_route, "update_goals")
    assert not hasattr(ProfileRepository, "get_goals")
    assert not hasattr(ProfileRepository, "upsert_goals")

    app = _build_app(profile_route.bp, "/api/profile")
    with _patch_auth_claims():
        client = app.test_client()
        assert client.get("/api/profile/goals", headers=AUTH_HEADERS).status_code == 404
        assert client.put("/api/profile/goals", headers=AUTH_HEADERS, json={}).status_code == 404


def test_meal_and_nutrition_goal_helpers_removed() -> None:
    assert not hasattr(MealRepository, "get_meal_items_by_range")
    assert not hasattr(MealRepository, "list_meals_by_date")
    assert not hasattr(MealRepository, "delete_meal")
    assert not hasattr(MealRepository, "list_meals_by_range")
    assert hasattr(MealRepository, "list_recent_meals")

    for name in ("default_goals", "build_goal_checks", "build_suggestions", "compute_rule_score"):
        assert not hasattr(nutrition_service, name)
    for name in ("sum_nutrition", "build_macro_ratio", "build_health_warnings"):
        assert hasattr(nutrition_service, name)


def test_recipe_repository_removed_local_branch_and_scope_signature() -> None:
    assert not hasattr(RecipeRepository, "_list_local_db_recipes")
    signature = inspect.signature(RecipeRepository.list_recipes)
    assert "user_id" not in signature.parameters
    assert "user_id" not in inspect.signature(RecipeRepository.create_recipe).parameters


def test_recipes_api_rejects_local_scope_and_supports_server(monkeypatch) -> None:
    fake_repo = Mock()
    fake_repo.list_recipes.return_value = [{"id": 1, "name": "番茄炒蛋", "cover_url": None}]
    fake_repo.create_recipe.return_value = ({"id": 2, "name": "新食谱", "cover_url": None}, True)
    monkeypatch.setattr(recipes_route, "recipe_repo", fake_repo)
    monkeypatch.setattr(recipes_route, "bump_global_recipe_library_version", lambda: 1)

    app = _build_app(recipes_route.bp, "/api/recipes")
    with _patch_auth_claims():
        client = app.test_client()
        assert client.get("/api/recipes?scope=local", headers=AUTH_HEADERS).status_code == 400
        assert fake_repo.list_recipes.call_count == 0

        ok_get = client.get("/api/recipes?scope=server", headers=AUTH_HEADERS)
        assert ok_get.status_code == 200
        fake_repo.list_recipes.assert_called_once_with(keyword=None, tag=None, scope="server")

        assert client.post(
            "/api/recipes", headers=AUTH_HEADERS, json={"name": "新食谱", "scope": "local"}
        ).status_code == 400
        assert client.put(
            "/api/recipes/2?scope=local", headers=AUTH_HEADERS, json={"name": "新食谱"}
        ).status_code == 400
        assert client.delete("/api/recipes/2?scope=local", headers=AUTH_HEADERS).status_code == 400

        ok_post = client.post(
            "/api/recipes", headers=AUTH_HEADERS, json={"name": "新食谱", "scope": "server"}
        )
        assert ok_post.status_code == 201
        fake_repo.create_recipe.assert_called_once()


def test_ai_analyze_does_not_read_or_return_goal_fields(monkeypatch) -> None:
    from backend.routes import ai as ai_route

    profile_repo = Mock()
    profile_repo.get_profile.return_value = {"chronic_conditions": []}
    rule_repo = Mock()
    rule_repo.list_rules.return_value = []
    ai_service = Mock()
    ai_service.analyze_nutrition.return_value = {"analysis": {}, "provider": "local"}

    monkeypatch.setattr(ai_route, "profile_repo", profile_repo)
    monkeypatch.setattr(ai_route, "rule_repo", rule_repo)
    monkeypatch.setattr(ai_route, "ai_service", ai_service)

    app = _build_app(ai_route.bp, "/api/ai")
    with _patch_auth_claims():
        response = app.test_client().post(
            "/api/ai/analyze",
            headers=AUTH_HEADERS,
            json={"items": [{"food_name": "米饭", "weight_g": 100, "nutrition": {"calories": 116}}]},
        )

    assert response.status_code == 200
    payload = response.get_json()
    assert "goal_checks" not in payload
    assert "suggestions" not in payload
    assert payload["totals"]["calories"] == 116.0
    sent_payload = ai_service.analyze_nutrition.call_args.args[0]
    for key in ("goals", "goal_checks", "suggestions", "rule_score"):
        assert key not in sent_payload


def test_init_db_applies_idempotent_drop_migrations() -> None:
    cursor = MagicMock()
    cursor_cm = MagicMock()
    cursor_cm.__enter__.return_value = cursor
    conn = MagicMock()
    conn.cursor.return_value = cursor_cm
    conn_cm = MagicMock()
    conn_cm.__enter__.return_value = conn

    with patch.object(db_module, "get_connection", return_value=conn_cm):
        db_module.init_db()

    statements = [call.args[0] for call in cursor.execute.call_args_list]
    assert any("DROP TABLE IF EXISTS nutrition_goals" in stmt for stmt in statements)
    assert not any("CREATE TABLE IF NOT EXISTS nutrition_goals" in stmt for stmt in statements)
    assert any("ALTER TABLE recipes DROP COLUMN IF EXISTS user_id" in stmt for stmt in statements)
    assert not any("ADD COLUMN IF NOT EXISTS user_id" in stmt for stmt in statements)
    assert not any("CREATE INDEX IF NOT EXISTS recipes_user_idx" in stmt for stmt in statements)
    conn.commit.assert_called_once()
