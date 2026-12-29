from io import BytesIO

from PIL import Image

from ai_end.services import local_dish_recognition as recognition


class _FakeTensor:
    """模拟 ultralytics 张量的 cpu().tolist() 调用链。"""

    def __init__(self, values):
        self._values = values

    def cpu(self):
        return self

    def tolist(self):
        return self._values


class _FakeBoxes:
    def __init__(self, cls, conf, xyxyn):
        self.cls = _FakeTensor(cls)
        self.conf = _FakeTensor(conf)
        self.xyxyn = _FakeTensor(xyxyn)

    def __len__(self):
        return len(self.cls.tolist())


class _FakeResult:
    def __init__(self, boxes):
        self.boxes = boxes


class _FakeModel:
    def __init__(self, result):
        self._result = result

    def predict(self, **kwargs):
        return [self._result]


def _image(width=640, height=480):
    with Image.open(BytesIO(_bytes_of(Image.new("RGB", (width, height), "white")))) as img:
        return img.convert("RGB")


def _bytes_of(image):
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _run_recognize(monkeypatch, boxes, image=None):
    monkeypatch.setattr(recognition, "_decode_image", lambda *_: image or _image())
    monkeypatch.setattr(recognition, "_load_model", lambda: _FakeModel(_FakeResult(boxes)))
    return recognition.recognize(image_base64="ignored")


def test_recognize_returns_sorted_items_with_bbox_and_image_size(monkeypatch):
    boxes = _FakeBoxes(
        cls=[1, 0],
        conf=[0.4, 0.9],
        xyxyn=[[0.1, 0.2, 0.3, 0.4], [0.123456, 0.987654, 0.5, 0.75]],
    )

    result = _run_recognize(monkeypatch, boxes)

    assert result["image_width"] == 640
    assert result["image_height"] == 480
    assert [item["confidence"] for item in result["items"]] == [0.9, 0.4]
    assert result["items"][0]["bbox"] == [0.1235, 0.9877, 0.5, 0.75]
    assert result["items"][1]["bbox"] == [0.1, 0.2, 0.3, 0.4]
    assert "scene_summary" in result


def test_recognize_without_detection_keeps_image_size(monkeypatch):
    result = _run_recognize(monkeypatch, _FakeBoxes([], [], []), image=_image(320, 200))

    assert result["items"] == []
    assert result["image_width"] == 320
    assert result["image_height"] == 200
    assert "scene_summary" in result


def test_recognize_skips_unknown_class_but_keeps_dimensions(monkeypatch):
    boxes = _FakeBoxes(cls=[9999], conf=[0.8], xyxyn=[[0.1, 0.1, 0.5, 0.5]])

    result = _run_recognize(monkeypatch, boxes)

    assert result["items"] == []
    assert result["image_width"] == 640
    assert result["image_height"] == 480
