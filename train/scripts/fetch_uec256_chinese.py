"""按类拉取 UEC FOOD-256 中餐子集，并整理成 YOLO 训练目录。

数据源是 HuggingFace 镜像上的 dataset256.zip，官方页面已失效。为避免下载 4 GB 整包，
脚本先读 zip 中央目录拿到每个文件的偏移，再用 HTTP Range 只取每类前 N 张图片，
标注从各类的 bb_info.txt 解析后转成 YOLO 格式。

用法：
    python backend/.venv/bin/python train/scripts/fetch_uec256_chinese.py --per-class 20
    python backend/.venv/bin/python train/scripts/fetch_uec256_chinese.py --per-class 30 --out train/data/uec256_chinese_full

输出目录结构（已加入 .gitignore，仅保留 README）：
    <out>/images/{train,val}/   labels/{train,val}/   data.yaml   category_zh.json
"""

from __future__ import annotations

import argparse
import os

import json
import random
import struct
import sys
import time
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

ARCHIVE_URL = os.environ.get(
    "UEC_ARCHIVE_URL",
    "https://hf-mirror.com/datasets/kng-research/uecfood256/resolve/main/dataset256.zip",
)
ARCHIVE_SIZE = 4_229_054_890
CENTRAL_DIR_OFFSET = 4_226_072_774
CENTRAL_DIR_SIZE = 2_982_094
DEFAULT_OUT = PROJECT_ROOT / "train" / "data" / "uec256_chinese_full"
META_DIR = DEFAULT_OUT / "_meta"

# 仅限研究用途，与原数据集声明一致；中餐类号参考 category.txt 人工筛选。
CHINESE_UEC_IDS = [
    1, 8, 9, 24, 25, 26, 42, 51, 59, 63, 64, 66, 68, 71, 73, 74, 79, 81, 91, 92, 99, 109, 111,
    121, 122, 156, 166, 167, 168, 169, 170, 171, 172, 173, 175, 177, 178, 180, 185, 186, 187,
    188, 189, 192, 194, 196, 198, 199, 200, 201, 203, 209, 210, 212, 215, 242, 243, 244, 245,
    246, 247, 248, 249, 251, 252, 253, 254, 255, 256,
]

CATEGORY_ZH = {
    1: "米饭", 8: "海南鸡饭", 9: "炒饭", 24: "牛肉面", 25: "天津面", 26: "炒面", 42: "饺子",
    51: "糖醋排骨", 59: "土豆炖牛肉", 63: "姜炒猪肉", 64: "麻婆豆腐", 66: "卷心菜卷", 68: "煎蛋",
    71: "蛋卷", 73: "青椒肉丝", 74: "红烧肉", 79: "油焖大虾", 81: "烧卖", 91: "中式汤", 92: "牛肉盖饭",
    99: "什锦饭", 109: "米粉", 111: "汤面", 121: "炒杂烩", 122: "回锅肉", 156: "红油抄手", 166: "地三鲜",
    167: "烤鸭", 168: "火锅", 169: "东坡肉", 170: "小笼包", 171: "月饼", 172: "蛋挞", 173: "红烧牛肉面",
    175: "卤肉饭", 177: "蚝烙", 178: "油饭", 180: "臭豆腐", 185: "海南鸡饭（带饭）", 186: "酸菜鱼",
    187: "炒时蔬", 188: "蚝油牛肉", 189: "沙茶肉串", 192: "肉燥拌面", 194: "卤猪脚", 196: "蚵仔煎",
    198: "叉烧饭", 199: "烤鸭饭", 200: "锅巴肉", 201: "馄饨汤", 203: "干烧面", 209: "春卷", 210: "肠粉",
    212: "肉包子", 215: "汤圆", 242: "炒面（粤式）", 243: "炸酱面", 244: "宫保鸡丁", 245: "油条",
    246: "鱼香茄子", 247: "三杯鸡", 248: "家常豆腐", 249: "椒盐虾", 251: "狮子头", 252: "冬瓜汤",
    253: "蒸排骨", 254: "南瓜饼", 255: "八宝饭", 256: "酸辣汤",
}

REQUEST_INTERVAL = 0.6


def _fetch_range(url: str, start: int, end: int, retries: int = 6) -> bytes:
    """按字节区间下载。镜像站有速率限制，请求之间固定间隔，失败时指数退避。"""
    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            request = urllib.request.Request(url, headers={"Range": f"bytes={start}-{end}"})
            with urllib.request.urlopen(request, timeout=60) as response:
                data = response.read()
            time.sleep(REQUEST_INTERVAL)
            return data
        except Exception as exc:  # 网络抖动或 429 时退避后重试，而不是让整个拉取过程前功尽弃
            last_error = exc
            time.sleep(min(60, 5 * 2**attempt))
    raise RuntimeError(f"下载区间失败 [{start}, {end}]: {last_error}")

def _parse_central_directory(raw: bytes) -> dict[str, tuple[int, int, int]]:
    """解析 zip 中央目录，返回 文件名 -> (本地头偏移, 压缩大小, 原始大小)。"""
    entries: dict[str, tuple[int, int, int]] = {}
    position = 0
    while position < len(raw) - 46 and raw[position : position + 4] == b"PK\x01\x02":
        compressed_size, original_size = struct.unpack("<II", raw[position + 20 : position + 28])
        name_length, extra_length, comment_length = struct.unpack("<HHH", raw[position + 28 : position + 34])
        local_header_offset = struct.unpack("<I", raw[position + 42 : position + 46])[0]
        name = raw[position + 46 : position + 46 + name_length].decode("utf-8", "ignore")
        entries[name] = (local_header_offset, compressed_size, original_size)
        position += 46 + name_length + extra_length + comment_length
    return entries

def _load_index(cache: Path) -> dict[str, tuple[int, int, int]]:
    """中央目录缓存在本地，重复运行时不用再下载 3 MB 索引。"""
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    raw = _fetch_range(ARCHIVE_URL, CENTRAL_DIR_OFFSET, ARCHIVE_SIZE - 1)
    entries = _parse_central_directory(raw)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(entries), encoding="utf-8")
    return entries

def _fetch_block(index: dict[str, tuple[int, int, int]], member_names: list[str]) -> dict[str, bytes]:
    """多个成员在 zip 中相邻时，一次 Range 请求读完整个区间再按偏移切分。

    镜像站按请求次数限速，每张图单独请求会跑半小时以上；按批整块拉取并复用区间，
    可以把请求数压缩到十几次。
    """
    offsets = [index[name][0] for name in member_names]
    block_start = min(offsets)
    block_end = max(index[name][0] + 30 + index[name][1] + 512 for name in member_names)
    raw = _fetch_range(ARCHIVE_URL, block_start, block_end)
    members: dict[str, bytes] = {}
    for name in member_names:
        local_offset, compressed_size, _ = index[name]
        header = raw[local_offset - block_start : local_offset - block_start + 30]
        name_length, extra_length = struct.unpack("<HH", header[26:30])
        data_start = local_offset - block_start + 30 + name_length + extra_length
        members[name] = zlib.decompress(raw[data_start : data_start + compressed_size], -15)
    return members


def _read_image_size(data: bytes) -> tuple[int, int]:
    """只解析 JPEG SOF 段拿宽高，避免依赖 Pillow。"""
    position = 2
    while position < len(data):
        if data[position] != 0xFF:
            position += 1
            continue
        marker = data[position + 1]
        if marker in (0xC0, 0xC1, 0xC2):
            height, width = struct.unpack(">HH", data[position + 5 : position + 9])
            return width, height
        segment_length = struct.unpack(">H", data[position + 2 : position + 4])[0]
        position += 2 + segment_length
    raise ValueError("无法解析 JPEG 尺寸")

def _parse_bb_info(text: str) -> dict[int, list[tuple[int, int, int, int]]]:
    """bb_info.txt 每行 `img x1 y1 x2 y2`，同一张图可能有多行。"""
    boxes: dict[int, list[tuple[int, int, int, int]]] = {}
    for line in text.strip().splitlines()[1:]:
        parts = line.split()
        if len(parts) != 5:
            continue
        image_id, x1, y1, x2, y2 = (int(part) for part in parts)
        boxes.setdefault(image_id, []).append((x1, y1, x2, y2))
    return boxes

def _write_yolo_label(path: Path, class_id: int, width: int, height: int,
                      boxes: list[tuple[int, int, int, int]]) -> int:
    """把像素坐标转成归一化中心点格式，越界框会被裁剪到图内。"""
    lines = []
    for x1, y1, x2, y2 in boxes:
        x1, x2 = max(0, x1), min(width, x2)
        y1, y2 = max(0, y1), min(height, y2)
        if x2 <= x1 or y2 <= y1:
            continue
        cx = (x1 + x2) / 2 / width
        cy = (y1 + y2) / 2 / height
        lines.append(f"{class_id} {cx:.6f} {cy:.6f} {(x2 - x1) / width:.6f} {(y2 - y1) / height:.6f}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return len(lines)

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--per-class", type=int, default=20, help="每类拉取图片数，默认 20")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="输出目录")
    parser.add_argument("--val-ratio", type=float, default=0.2, help="验证集占比")
    parser.add_argument("--seed", type=int, default=42, help="训练/验证切分随机种子")
    parser.add_argument("--workers", type=int, default=4, help="并行下载类别数，默认 4")
    args = parser.parse_args()

    out: Path = args.out
    (out / "images" / "train").mkdir(parents=True, exist_ok=True)
    (out / "images" / "val").mkdir(parents=True, exist_ok=True)
    (out / "labels" / "train").mkdir(parents=True, exist_ok=True)
    (out / "labels" / "val").mkdir(parents=True, exist_ok=True)

    index = _load_index(out / "_meta" / "index.json")
    image_names = sorted(
        (name for name in index if name.endswith(".jpg")),
        key=lambda name: int(name.rsplit("/", 1)[-1].split(".")[0]),
    )
    by_category: dict[int, list[str]] = {}
    for name in image_names:
        by_category.setdefault(int(name.split("/")[1]), []).append(name)

    class_ids = {uec_id: position for position, uec_id in enumerate(CHINESE_UEC_IDS)}
    summary: list[tuple[int, int]] = []

    def _done(uec_id: int) -> int:
        return sum(1 for _ in (out / "images" / "train").glob(f"uec{uec_id}_*.jpg")) + sum(
            1 for _ in (out / "images" / "val").glob(f"uec{uec_id}_*.jpg"))

    def _process_class(uec_id: int) -> tuple[int, int]:
        names = by_category.get(uec_id, [])[: args.per_class]
        if not names:
            return uec_id, 0
        member_names = [f"UECFOOD256/{uec_id}/bb_info.txt", *names]
        members = _fetch_block(index, member_names)
        boxes_by_image = _parse_bb_info(members[f"UECFOOD256/{uec_id}/bb_info.txt"].decode("utf-8"))
        class_id = class_ids[uec_id]
        rng = random.Random(args.seed + uec_id)
        written = 0
        for name in names:
            image_id = int(name.rsplit("/", 1)[-1].split(".")[0])
            boxes = boxes_by_image.get(image_id)
            if not boxes:
                continue
            image_bytes = members[name]
            width, height = _read_image_size(image_bytes)
            split = "val" if rng.random() < args.val_ratio else "train"
            stem = f"uec{uec_id}_{image_id}"
            (out / "images" / split / f"{stem}.jpg").write_bytes(image_bytes)
            _write_yolo_label(out / "labels" / split / f"{stem}.txt", class_id, width, height, boxes)
            written += 1
        return uec_id, written

    expected_counts = {uec_id: min(args.per_class, len(by_category.get(uec_id, []))) for uec_id in CHINESE_UEC_IDS}
    pending = [uec_id for uec_id in CHINESE_UEC_IDS if _done(uec_id) < expected_counts[uec_id]]
    skipped = len(CHINESE_UEC_IDS) - len(pending)
    if skipped:
        print(f"[续传] 已完成 {skipped} 类，剩余 {len(pending)} 类", flush=True)
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(_process_class, uec_id) for uec_id in pending]
        for future in as_completed(futures):
            uec_id, written = future.result()
            summary.append((uec_id, written))
            print(f"[完成] {uec_id:>3} {CATEGORY_ZH[uec_id]:<8} {written} 张", flush=True)
    summary.sort()

    names = [CATEGORY_ZH[uec_id] for uec_id in CHINESE_UEC_IDS]
    yaml_text = (
        f"path: {out.resolve()}\n"
        "train: images/train\n"
        "val: images/val\n"
        f"nc: {len(names)}\n"
        "names:\n" + "\n".join(f"  {i}: {name}" for i, name in enumerate(names)) + "\n"
    )
    (out / "data.yaml").write_text(yaml_text, encoding="utf-8")
    (out / "category_zh.json").write_text(
        json.dumps({str(class_ids[uec_id]): CATEGORY_ZH[uec_id] for uec_id in CHINESE_UEC_IDS}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    total = sum(count for _, count in summary)
    print(f"\n共 {len(summary)} 类 {total} 张，输出到 {out}")

if __name__ == "__main__":
    main()
