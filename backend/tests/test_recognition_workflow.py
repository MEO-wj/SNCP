"""识图编排回归测试，使用模拟的检测和模型输出，不需要权重或远程调用。"""

from unittest.mock import Mock, patch

import pytest
import requests
from flask import Flask

from ai_end.services import local_dish_recognition
from ai_end.services.ai_service import AIService
from backend.config import Config
from backend.services.ai_gateway_service import AiGatewayService


def dish(confidence=0.97):
    return {
        "name": "番茄炒蛋",
        "matched": True,
        "confidence": confidence,
        "nutrition": {"calories": 100},
    }


@pytest.fixture
def workflow(monkeypatch):
    service = AIService()
    service.config.yolo_food_conf = 0.55
    local = Mock(return_value={"items": [dish()], "provider": "local-yolo"})
    model = Mock(return_value={"items": [{"canonical_name": "egg", "weight_g": 50}]})
    monkeypatch.setattr(local_dish_recognition, "recognize", local)
    monkeypatch.setattr(service, "_ai_available", Mock(return_value=True))
    monkeypatch.setattr(service, "_zhipu_chat_completion", model)
    return service, local, model


def test_confident_initial_only_runs_local_model(workflow):
    service, local, model = workflow
    result = service.recognize_foods("photo", hint_text=" ")
    assert result["recognition_path"] == "yolo"
    assert result["items"] == [dish()]
    local.assert_called_once()
    service._ai_available.assert_not_called()
    model.assert_not_called()


@pytest.mark.parametrize("local_items,hint,reason", [
    ([], None, "empty"),
    ([{"matched": False}], None, "empty"),
    ([dish(0.4)], None, "low_confidence"),
    ([dish()], "还有一个鸡蛋", "hint"),
    ([], "鸡蛋", "hint"),
    ([dish(0.3)], "只吃了一半", "hint"),
])
def test_single_vision_review_replaces_whole_dish(workflow, local_items, hint, reason):
    service, local, model = workflow
    local.return_value = {"items": local_items}
    result = service.recognize_foods("photo", hint_text=hint)
    assert result["review_reason"] == reason
    assert result["recognition_path"] == "vision"
    assert [x["canonical_name"] for x in result["items"]] == ["egg"]
    local.assert_called_once()
    model.assert_called_once()
    assert model.call_args.kwargs["model_kind"] == "image"
    content = model.call_args.args[0][1]["content"]
    assert content[1]["image_url"]["url"].endswith("photo")
    if hint:
        assert hint in content[0]["text"]
    if local_items and local_items[0].get("matched"):
        assert "番茄炒蛋" in content[0]["text"]


def test_retry_direct_to_vision(workflow):
    service, local, model = workflow
    result = service.recognize_foods("photo", hint_text="纠正", mode="retry")
    assert result["review_reason"] == "retry"
    local.assert_not_called()
    model.assert_called_once()


def test_yolo_exception_still_runs_review(workflow):
    service, local, model = workflow
    local.side_effect = RuntimeError("推理失败")
    result = service.recognize_foods("photo")
    assert result["review_reason"] == "yolo_error"
    model.assert_called_once()


@pytest.mark.parametrize("outcome", [TimeoutError(), {"items": []}, {"items": [{"canonical_name": "invalid"}]}])
def test_failed_review_preserves_initial_results(workflow, outcome):
    service, _, model = workflow
    model.side_effect = [outcome]
    result = service.recognize_foods("photo", hint_text="还有其他菜")
    assert result["recognition_path"] == "review_failed"
    assert result["items"] == [dish()]
    model.assert_called_once()


def test_plain_text_local_portions(workflow):
    service, local, model = workflow
    result = service.recognize_foods(hint_text="半碗糙米饭，两个鸡蛋，鸡胸肉150克")
    assert [(i["name"], i["weight_g"]) for i in result["items"]] == [
        ("糙米饭", 75), ("鸡蛋", 100), ("鸡胸肉", 150)
    ]
    local.assert_not_called()
    model.assert_not_called()


def test_text_negation_is_not_a_positive_food_match(workflow):
    service, local, model = workflow
    result = service.recognize_foods(hint_text="没吃米饭，只吃了一个蛋")
    assert result["recognition_path"] == "text"
    local.assert_not_called()
    assert model.call_args.kwargs["model_kind"] == "text"


def test_review_timeout_does_not_retry_another_deployment(monkeypatch):
    service = AIService()
    config = Config()
    config.ai_router_mode = "pool"
    repository = Mock()
    repository.get_candidates.return_value = [
        {"id": n, "channel_id": n, "priority": n, "channel_name": "测试", "upstream_model": "vision",
         "max_retries": 3, "weight": 1} for n in [1, 2]
    ]
    gateway = AiGatewayService(config, repository, Mock())
    request = Mock(side_effect=requests.Timeout())
    monkeypatch.setattr(gateway, "_request", request)
    service.ai_gateway = gateway
    assert service.recognize_foods("photo", mode="retry")["recognition_path"] == "review_failed"
    request.assert_called_once()


def test_retry_requires_image():
    from backend.routes import ai
    app = Flask(__name__)
    app.register_blueprint(ai.bp, url_prefix="/api/ai")
    with patch("backend.routes.auth.auth_service.parse_access_token", return_value={
        "sub": "00000000-0000-0000-0000-000000000001",
    }), patch.object(ai.ai_service, "recognize_foods") as recognize:
        response = app.test_client().post("/api/ai/recognize", headers={"Authorization": "Bearer test"},
                                          json={"mode": "retry", "hint_text": "还有一个鸡蛋"})
    assert response.status_code == 400
    recognize.assert_not_called()
