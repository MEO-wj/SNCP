from __future__ import annotations

import argparse
import csv
import hashlib
import random
import shutil
from collections import defaultdict
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

DEFAULT_DATA = PROJECT_ROOT / "train" / "data" / "uec256_chinese_full" / "data.yaml"
DEFAULT_MODEL = PROJECT_ROOT / "train" / "models" / "yolov8n.pt"
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def _parse_yaml_fallback(text: str) -> dict[str, Any]:
    """在 PyYAML 不可用时解析本项目 data.yaml 的固定结构。"""
    result: dict[str, Any] = {"names": {}}
    in_names = False
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if in_names and stripped.partition(":")[0].isdigit():
            key, value = stripped.split(":", 1)
            result["names"][int(key)] = value.strip().strip("'\"")
            continue
        in_names = stripped == "names:"
        if ":" in stripped and not in_names:
            key, value = stripped.split(":", 1)
            result[key.strip()] = value.strip().strip("'\"")
    if "nc" in result:
        result["nc"] = int(result["nc"])
    return result


def load_dataset_yaml(path: Path) -> dict[str, Any]:
    """读取 data.yaml，优先使用 PyYAML，失败时走本项目固定结构的回退解析。"""
    text = path.read_text(encoding="utf-8")
    try:
        import yaml  # type: ignore

        data = yaml.safe_load(text)
    except ImportError:
        data = _parse_yaml_fallback(text)
    names = data.get("names") or {}
    if isinstance(names, list):
        names = {index: name for index, name in enumerate(names)}
    data["names"] = {int(key): str(value) for key, value in names.items()}
    data["nc"] = int(data.get("nc", len(data["names"])))
    return data


def _resolve_root(data_path: Path, data_cfg: dict[str, Any]) -> Path:
    raw_root = Path(str(data_cfg.get("path") or data_path.parent))
    if raw_root.is_absolute():
        return raw_root
    candidate = PROJECT_ROOT / raw_root
    if candidate.exists():
        return candidate
    return (data_path.parent / raw_root).resolve()


def _label_dir_for(image_dir: Path) -> Path:
    parts = list(image_dir.parts)
    for position in range(len(parts) - 1, -1, -1):
        if parts[position] == "images":
            parts[position] = "labels"
            return Path(*parts)
    return image_dir.parent / "labels" / image_dir.name


def validate_dataset(data_path: Path) -> dict[str, Any]:
    """检查图片与标注一一对应、类别编号和归一化坐标合法，返回汇总信息。"""
    data_cfg = load_dataset_yaml(data_path)
    root = _resolve_root(data_path, data_cfg)
    names: dict[int, str] = data_cfg["names"]
    nc = data_cfg["nc"]
    errors: list[str] = []
    if nc <= 0 or set(names) != set(range(nc)):
        errors.append(f"nc={nc} 与 names 数量 {len(names)} 不一致")

    splits: dict[str, dict[str, Any]] = {}
    class_counts = {class_id: 0 for class_id in range(nc)}
    for split in ("train", "val"):
        split_rel = data_cfg.get(split)
        if not split_rel:
            errors.append(f"data.yaml 缺少 {split} 路径")
            continue
        image_dir = (root / str(split_rel)).resolve()
        label_dir = _label_dir_for(image_dir)
        images = sorted(p for p in image_dir.glob("*") if p.suffix.lower() in IMAGE_SUFFIXES)
        labels = sorted(label_dir.glob("*.txt"))
        image_stems = {p.stem for p in images}
        label_stems = {p.stem for p in labels}
        for missing in sorted(image_stems - label_stems):
            errors.append(f"[{split}] 图片缺少标注: {missing}")
        for orphan in sorted(label_stems - image_stems):
            errors.append(f"[{split}] 标注缺少图片: {orphan}")

        if not images or len(images) != len(image_stems):
            errors.append(f"{split} 图片目录为空或存在同名图片")
        boxes = 0
        for label_path in labels:
            text = label_path.read_text(encoding="utf-8")
            if not text.strip():
                errors.append(f"空标注 {label_path}")
            for line_no, line in enumerate(text.splitlines(), 1):
                stripped = line.strip()
                if not stripped:
                    continue
                fields = stripped.split()
                where = f"[{split}] {label_path.name}:{line_no}"
                if len(fields) != 5:
                    errors.append(f"{where} 字段数不是 5: {stripped}")
                    continue
                try:
                    class_id = int(fields[0])
                    coords = [float(value) for value in fields[1:]]
                except ValueError:
                    errors.append(f"{where} 存在非数字字段: {stripped}")
                    continue
                if class_id < 0 or class_id >= nc:
                    errors.append(f"{where} class_id={class_id} 越界（0..{nc - 1}）")
                    continue
                if not all(0 <= v <= 1 for v in coords) or min(coords[2:]) <= 0:
                    errors.append(f"{where} 坐标超出 0..1: {coords}")
                    continue
                x, y, w, h = coords
                if min(x - w/2, y - h/2, 1 - x - w/2, 1 - y - h/2) < -1e-6:
                    errors.append(f"{where} 框超出图片边界")
                    continue
                boxes += 1
                class_counts[class_id] += 1
        splits[split] = {"images": len(images), "labels": len(labels), "boxes": boxes}

    empty_classes = [names.get(i, str(i)) for i, count in class_counts.items() if not count]
    if empty_classes:
        errors.append(f"缺少样本 {empty_classes}")
    summary = {
        "data_yaml": str(data_path),
        "root": str(root),
        "nc": nc,
        "splits": splits,
        "boxes": sum(item["boxes"] for item in splits.values()),
        "class_counts": class_counts,
        "empty_classes": empty_classes,
        "errors": errors,
    }
    return summary


def print_summary(summary: dict[str, Any]) -> None:
    print(f"数据集: {summary['data_yaml']}")
    print(f"根目录: {summary['root']}")
    print(f"类别数: {summary['nc']}")
    for split, stats in summary["splits"].items():
        print(f"  {split}: 图片 {stats['images']} 张，标注 {stats['labels']} 个，框 {stats['boxes']} 个")
    print(f"标注框总数: {summary['boxes']}")
    if summary["empty_classes"]:
        print(f"无标注类别: {summary['empty_classes']}")
    if summary["errors"]:
        print(f"校验失败，共 {len(summary['errors'])} 个问题:")
        for message in summary["errors"][:20]:
            print(f"  - {message}")
    else:
        print("校验通过")


def parse_results(run_dir: Path) -> dict[str, Any]:
    """从 Ultralytics 生成的 results.csv 提取最后一轮与最优轮真实指标。"""
    results_csv = run_dir / "results.csv"
    if not results_csv.exists():
        raise FileNotFoundError(f"未找到训练结果文件: {results_csv}")

    rows: list[dict[str, str]] = []
    with results_csv.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for raw_row in reader:
            cleaned = {key.strip(): (value or "").strip() for key, value in raw_row.items() if key}
            if any(cleaned.values()):
                rows.append(cleaned)

    metric_keys = {
        "map50": "metrics/mAP50(B)",
        "map50_95": "metrics/mAP50-95(B)",
        "precision": "metrics/precision(B)",
        "recall": "metrics/recall(B)",
    }
    if not rows:
        raise ValueError("results.csv 没有有效数据行")
    missing = [key for key in metric_keys.values() if key not in rows[0]]
    if missing:
        raise ValueError(f"results.csv 缺少列: {missing}")

    def _extract(row: dict[str, str]) -> dict[str, Any]:
        epoch = int(row['epoch'])
        item: dict[str, Any] = {"epoch": epoch}
        for name, key in metric_keys.items():
            item[name] = float(row[key])
        if "time" in row:
            item["time"] = float(row['time'])
        return item

    parsed = [_extract(row) for row in rows]
    best = max(parsed, key=lambda item: item["map50_95"])
    return {"total_epochs": len(parsed), "last": parsed[-1], "best": best}


def prepare_split(run_dir: Path, data_path: Path, summary: dict[str, Any]) -> Path:
    """按图片内容合并同一餐的多个框，仅用单类别图片分层抽取验证集。"""
    cfg = load_dataset_yaml(data_path)
    root = Path(summary['root'])
    dataset = run_dir / 'dataset'
    groups = defaultdict(set)
    sources = {}
    for split in ('train', 'val'):
        folder = root / cfg[split]
        for image in sorted(folder.iterdir()):
            if image.suffix.lower() not in IMAGE_SUFFIXES:
                continue
            key = hashlib.sha256(image.read_bytes()).hexdigest()
            sources[key] = image
            label = _label_dir_for(folder) / (image.stem + '.txt')
            groups[key].update(line.strip() for line in label.read_text().splitlines() if line.strip())
    rng = random.Random(42)
    validation = set()
    for i, count in summary['class_counts'].items():
        candidates = sorted(k for k, lines in groups.items() if {int(line.split()[0]) for line in lines} == {i})
        size = max(1, round(count * 0.2))
        if len(candidates) <= size:
            raise ValueError(f'类别 {i} 单类图片不足以独立划分')
        validation.update(rng.sample(candidates, size))
    for key, image in sources.items():
        split = 'val' if key in validation else 'train'
        images = dataset / 'images' / split
        labels = dataset / 'labels' / split
        images.mkdir(parents=True, exist_ok=True)
        labels.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(image, images / (key + image.suffix))
        (labels / (key + '.txt')).write_text('\n'.join(sorted(groups[key])) + '\n')
    cfg.update(path=str(dataset), train='images/train', val='images/val')
    import yaml
    runtime = run_dir / 'data.yaml'
    runtime.write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding='utf-8')
    return runtime


def train(args: argparse.Namespace, summary: dict[str, Any]) -> None:
    from ultralytics import YOLO  # 仅训练阶段需要 torch/ultralytics，自检模式保持纯标准库

    run_dir = (args.project / args.name).resolve()
    run_dir.mkdir(parents=True, exist_ok=False)
    runtime_yaml = prepare_split(run_dir, args.data.resolve(), summary)
    summary = validate_dataset(runtime_yaml)
    print_summary(summary)
    if summary['errors']:
        raise ValueError(summary['errors'])
    model_path = Path(args.model)
    if not model_path.is_absolute():
        model_path = (PROJECT_ROOT / model_path).resolve()

    model = YOLO(str(model_path))
    model.train(
        data=str(runtime_yaml),
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
        device=args.device,
        project=str(args.project.resolve()),
        name=args.name,
        exist_ok=True,
        seed=42,
        workers=4,
        amp=False,
    )

    metrics = parse_results(run_dir)
    weights = run_dir / "weights" / "best.pt"
    result = {
        "config": {
            "data_yaml": str(args.data),
            "model": str(model_path),
            "epochs": args.epochs,
            "imgsz": args.imgsz,
            "batch": args.batch,
            "device": args.device,
            "name": args.name,
        },
        "dataset": summary,
        "metrics": metrics,
        "best_weights": str(weights),
    }
    summary_path = run_dir / "metrics_summary.json"
    summary_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"训练完成，best 指标: epoch={metrics['best']['epoch']} "
          f"mAP50={metrics['best']['map50']:.4f} mAP50-95={metrics['best']['map50_95']:.4f}")
    print(f"权重: {weights}")
    print(f"指标汇总: {summary_path}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="训练 UEC FOOD-256 中餐子集的 YOLOv8 检测模型")
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA, help="数据集 data.yaml 路径")
    parser.add_argument("--model", default=str(DEFAULT_MODEL), help="预训练权重或模型配置路径")
    parser.add_argument("--epochs", type=int, default=80, help="训练轮数")
    parser.add_argument("--imgsz", type=int, default=640, help="输入图片尺寸")
    parser.add_argument("--batch", type=int, default=16, help="批大小")
    parser.add_argument("--device", default="0", help="训练设备，0 表示第一块 GPU")
    parser.add_argument("--project", type=Path, default=PROJECT_ROOT / "ai_end" / "runs", help="输出根目录")
    parser.add_argument("--name", default="baseline_uec69", help="运行名称")
    parser.add_argument("--check-only", action="store_true", help="只做数据集校验，不启动训练")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if not args.data.exists():
        print(f"数据集配置不存在: {args.data}")
        return 2
    summary = validate_dataset(args.data)
    print_summary(summary)
    if summary["errors"]:
        return 1
    if args.check_only:
        return 0
    train(args, summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
