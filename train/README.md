# Train

本目录仅存放模型训练相关的数据、脚本和产物，与 `ai_end/` 服务代码分离。数据集与训练权重不提交 git。

## 目录结构

```text
train/
├── data/uec256_chinese_full/    # UEC FOOD-256 中餐 69 类数据集
├── models/yolov8n.pt            # 训练用 COCO 预训练基础权重
├── scripts/
│   ├── fetch_uec256_chinese.py  # 从 HuggingFace 拉取并转换数据集
│   └── train_yolo_food.py       # 数据校验、分层切分、训练与指标汇总
├── runs/full_uec69/             # 全量训练产物与权重
├── tests/test_train_yolo_food.py
└── docs/                        # 阶段二训练报告
```

## 常用命令

在仓库根目录执行：

```bash
python backend/.venv/bin/python train/scripts/train_yolo_food.py --check-only
python backend/.venv/bin/python train/scripts/train_yolo_food.py
cd backend && .venv/bin/python -m pytest ../train/tests -q
```

训练完成后，将 `train/runs/full_uec69/weights/best.pt` 复制到 `ai_end/models/full_uec69.pt` 供服务使用。
