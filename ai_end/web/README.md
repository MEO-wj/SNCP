# 本地菜品识别测试

在仓库根目录运行 `backend/.venv/bin/python ai_end/web/app.py`，打开 http://127.0.0.1:7860 。需要 Flask、Pillow 和 Ultralytics，可在 backend 下用 `uv sync --frozen --extra yolo` 安装 CPU 环境。该命令会把手动安装的 GPU 版 PyTorch 换回 CPU 版，已有训练环境时直接启动即可。

选择 11 MB 以内、最多 2500 万像素的 JPG、PNG 或 WebP，点击开始识别。默认阈值 25%，调节后重新识别。可从 `train/data/uec256_chinese_full/images/val/` 选择验证图，再用自己拍的餐食照片比较。

服务仅监听本机，使用 CPU 和 `ai_end/models/full_uec69.pt`，图片不落盘。首次推理加载权重，换模型后按 Ctrl+C 停止并重新启动。仅加载自己训练或可信来源的权重。
