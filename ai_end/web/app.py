"""本机菜品识别与营养估算，上传图片仅在内存中处理。"""
import json
import sys
from pathlib import Path
from threading import Lock

from flask import Flask, render_template, request
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
from ai_end.services.dish_nutrition import estimate_by_model_class  # noqa: E402

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 12 * 1024 * 1024
WEIGHTS = ROOT / 'models/full_uec69.pt'
# 只有配了标准配方的类号才做营养换算，映射缺失时页面仅显示检测结果。
RECIPE_CLASSES = {int(k) for k in json.loads((ROOT / 'data/dish_recipes/dish_model_map.json').read_text(encoding='utf-8'))}
lock = Lock()
model = None


@app.get('/')
def index():
    return render_template('index.html')


@app.post('/predict')
def predict():
    global model
    confidence = request.form.get('conf', 0.25, type=float)
    grams = request.form.get('grams', type=float)
    if 'image' not in request.files or not 0.01 <= confidence <= 1 or (grams is not None and grams <= 0):
        return {'error': '请检查图片、阈值和份量'}, 400
    try:
        with Image.open(request.files['image'], formats=['JPEG', 'PNG', 'WEBP']) as source:
            if source.width * source.height > 25000000:
                return {'error': '图片超过 2500 万像素'}, 400
            image = ImageOps.exif_transpose(source).convert('RGB')
    except (ValueError, OSError, Image.DecompressionBombError):
        return {'error': '无法读取图片，请选择 JPG、PNG 或 WebP'}, 400
    if not WEIGHTS.is_file():
        return {'error': '尚未找到训练权重 best.pt'}, 503
    # 复用同一推理实例，避免多个请求同时更改预测参数。
    with lock:
        if model is None:
            from ultralytics import YOLO
            model = YOLO(str(WEIGHTS))
        result = model.predict(image, conf=confidence, device='cpu', verbose=False)[0]
        detections = []
        for cls, score, box in zip(result.boxes.cls.tolist(), result.boxes.conf.tolist(), result.boxes.xyxyn.tolist()):
            cls = int(cls)
            item = dict(name=result.names[cls], score=score, box=box, has_recipe=cls in RECIPE_CLASSES)
            # 只有配了标准配方的菜品才给出营养估算，其余留给用户确认。
            if cls in RECIPE_CLASSES:
                item['nutrition'] = estimate_by_model_class(cls, grams)
            detections.append(item)
    return {'detections': detections}


if __name__ == '__main__':
    app.run(host='127.0.0.1', port=7860)
