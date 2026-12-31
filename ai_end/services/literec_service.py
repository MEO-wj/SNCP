"""LiteRec 的内容索引。SQLite 持久化归一化向量，按内容和模型版本复用。"""

from __future__ import annotations

import hashlib
import math
import sqlite3
import threading
from array import array
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable

EmbedFn = Callable[[list[str]], list[list[float]]]
DEFAULT_DIM = 256
TEMPLATE_VERSION = "recipe-interest-v3"
_DEFAULT_DB = Path(__file__).resolve().parents[1] / "data" / "recipe_index.sqlite"


def terms(value: Any) -> list[str]:
    if not isinstance(value, (list, tuple)):
        value = [value]
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]


def build_recipe_doc(recipe: dict[str, Any]) -> str:
    """仅将语义字段交给向量服务，数量、过敏限制和营养值留给本地计算。"""
    main, sides = [], []
    for ingredient in recipe.get("ingredients") or []:
        if isinstance(ingredient, dict):
            group = sides if ingredient.get("role") in ("other", "side", "auxiliary") else main
            group.extend(terms(ingredient.get("name")))
        else:
            main.extend(terms(ingredient))
    fields = [
        ("", recipe.get("name")), ("又名", recipe.get("aliases")),
        ("", recipe.get("cuisine")), ("", recipe.get("food_category")),
        ("主料为", main), ("辅料为", sides),
        ("做法为", recipe.get("cooking_methods")), ("口味", recipe.get("flavors")),
        ("口感", recipe.get("textures")), ("适合", recipe.get("meal_types")),
        ("简介", [s.rstrip("。！？") for s in terms(recipe.get("summary"))]),
    ]
    return "".join(prefix + "、".join(values) + "。" for prefix, field in fields if (values := terms(field)))


@lru_cache(maxsize=16384)
def _bucket(token: str, dim: int) -> tuple[int, int]:
    digest = hashlib.sha256(token.encode()).digest()
    return int.from_bytes(digest[:4], "big") % dim, 1 if digest[4] % 2 == 0 else -1


def _unit(vector) -> array:
    norm = math.sqrt(sum(x * x for x in vector))
    if not norm or not math.isfinite(norm):
        raise ValueError("向量非有限值或为零")
    return array("f", (v / norm for v in vector))


def fallback_embed(text: str, dim: int = DEFAULT_DIM) -> list[float]:
    """无在线配置时，复用项目的本地字符二元组检索。"""
    vector = [0.0] * dim
    normalized = "".join(text.lower().split())
    for i in range(max(len(normalized) - 1, 1)):
        index, sign = _bucket(normalized[i:i + 2], dim)
        vector[index] += sign
    if not any(vector):
        vector[0] = 1
    return list(vector)


class RecipeVectorIndex:
    def __init__(self, db_path: str | Path | None = None, dim: int = DEFAULT_DIM) -> None:
        self.db_path = Path(db_path or _DEFAULT_DB)
        self.dim = dim
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._lock = threading.RLock()
        # 历史表没有模型标识，不能将其数据作为新索引的输入。
        with self._conn:
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS semantic_vectors ("
                "space TEXT, digest BLOB, dim INTEGER NOT NULL, vector BLOB NOT NULL,"
                "PRIMARY KEY(space, digest))"
            )
        self._space = ""
        self._vectors: dict[bytes, array] = {}

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _load(self, space: str, digests: list[bytes]) -> dict[bytes, array]:
        with self._lock:
            if space != self._space:
                self._vectors.clear()
                self._space = space
            missing = [digest for digest in digests if digest not in self._vectors]
            for i in range(0, len(missing), 500):
                batch = missing[i:i + 500]
                placeholders = ",".join("?" for _ in batch)
                rows = self._conn.execute(
                    "SELECT digest, dim, vector FROM semantic_vectors "
                    f"WHERE space=? AND digest IN ({placeholders})", [space, *batch],
                )
                for digest, dim, raw in rows:
                    if dim > 0 and len(raw) == dim * array("f").itemsize:
                        self._vectors[digest] = array("f", raw)
            return {key: self._vectors[key] for key in digests if key in self._vectors}

    def _encode(self, docs: list[str], embed_fn: EmbedFn | None, model: str) -> list[array]:
        if not docs:
            return []
        if embed_fn and not model:
            raise ValueError("在线索引需要指定模型版本")
        space = TEMPLATE_VERSION + "/" + (model if embed_fn else f"local-bigrams-{self.dim}")
        keys = [hashlib.sha256(text.encode()).digest() for text in docs]
        unique = dict(zip(keys, docs))
        vectors = self._load(space, list(unique))
        pending = [key for key in unique if key not in vectors]
        dimensions = {len(v) for v in vectors.values()}
        # 分批构建，网关调用期间不持有 SQLite 锁。完整校验通过才能参与本次匹配。
        for i in range(0, len(pending), 16):
            batch = pending[i:i + 16]
            texts = [unique[key] for key in batch]
            rows = embed_fn(texts) if embed_fn else [fallback_embed(t, self.dim) for t in texts]
            if len(rows) != len(batch):
                raise ValueError("向量数量不匹配")
            normalized = {key: _unit(row) for key, row in zip(batch, rows)}
            dimensions.update(len(v) for v in normalized.values())
            if len(dimensions) != 1:
                raise ValueError("向量维度不一致，请检查模型版本")
            vectors.update(normalized)
        if len(dimensions) != 1:
            raise ValueError("索引存在不兼容的向量维度")
        if pending:
            with self._lock, self._conn:
                self._conn.executemany(
                    "INSERT OR REPLACE INTO semantic_vectors VALUES(?,?,?,?)",
                    ((space, key, len(vectors[key]), vectors[key].tobytes()) for key in pending),
                )
                if self._space == space:
                    if len(self._vectors) > 20000:
                        self._vectors.clear()
                    self._vectors.update(vectors)
        return [vectors[key] for key in keys]

    def sync(self, recipes: list[dict], embed_fn: EmbedFn | None = None, *, model: str = "") -> int:
        docs = [build_recipe_doc(item) for item in recipes if item.get("id") is not None]
        return len(self._encode(docs, embed_fn, model))

    def similarities(
        self, query: str, documents: dict[int, str], embed_fn: EmbedFn | None = None, *,
        model: str = "", weights: dict[int, float] | None = None,
    ) -> dict[int, float]:
        """在同一向量空间聚合行为和饮食特征，浏览与收藏只复用已编码的食谱。"""
        if not documents or not (query or weights):
            return {}
        texts = list(documents.values())
        if query:
            texts.append(query)
        vectors = self._encode(texts, embed_fn, model)
        query_vector = vectors.pop() if query else None
        if weights:
            selected = [(weights[rid], v) for rid, v in zip(documents, vectors) if rid in weights]
            if selected:
                # 先求加权均值，避免累计行为数量淹没用户明确偏好和餐次。
                total = sum(weight for weight, _ in selected)
                center = [0.0] * len(vectors[0])
                for weight, vector in selected:
                    for i, value in enumerate(vector):
                        center[i] += weight * value
                if query_vector is not None:
                    center = [v + total * q for v, q in zip(center, query_vector)]
                if any(center):
                    query_vector = _unit(center)
        if query_vector is None:
            return {}
        return {
            recipe_id: round(sum(a * b for a, b in zip(query_vector, vector)), 6)
            for recipe_id, vector in zip(documents, vectors)
        }

    def search(
        self, query: str, recipes: list[dict], embed_fn: EmbedFn | None = None, limit: int = 16,
        *, model: str = "",
    ) -> list[dict]:
        documents = {r["id"]: build_recipe_doc(r) for r in recipes}
        scores = self.similarities(query, documents, embed_fn, model=model)
        ranked = sorted(scores, key=lambda k: (-scores[k], k))
        return [{"recipe_id": str(k), "score": scores[k]} for k in ranked[:max(0, limit)]]
