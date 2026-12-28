"""LiteRec 风格的本地轻量推荐内核。

按 LiteRec 的向量检索约定（文档转向量、upsert、基于余弦距离的 top_k），
使用标准库 sqlite3 存储食谱向量，避免额外引入 sqlite-vec 原生依赖。
embed_fn 未提供或调用失败时退化为确定性的字符 n-gram 哈希向量，保证离线可用。
"""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import threading
from pathlib import Path
from typing import Any, Callable

EmbedFn = Callable[[list[str]], list[list[float]]]

DEFAULT_DIM = 128
_DEFAULT_DB = Path(__file__).resolve().parents[1] / "data" / "recipe_index.sqlite"


def build_recipe_doc(recipe: dict[str, Any]) -> str:
    """把食谱拼成用于向量化的自然语言文档。"""
    parts: list[str] = []
    for key in ("name", "cuisine"):
        value = str(recipe.get(key) or "").strip()
        if value:
            parts.append(value)
    for key in ("tags", "suitable_for"):
        values = [str(item).strip() for item in (recipe.get(key) or []) if str(item).strip()]
        if values:
            parts.append(" ".join(values))
    ingredients: list[str] = []
    for item in recipe.get("ingredients") or []:
        if isinstance(item, dict):
            name = str(item.get("name") or "").strip()
            amount = str(item.get("amount") or "").strip()
            if name:
                ingredients.append(f"{name} {amount}".strip())
        elif item:
            ingredients.append(str(item).strip())
    if ingredients:
        parts.append("食材：" + "、".join(ingredients))
    return " ".join(parts) or str(recipe.get("name") or "食谱")


def fallback_embed(text: str, dim: int = DEFAULT_DIM) -> list[float]:
    """无 embedding API 时的本地确定性向量，便于离线演示和测试。"""
    vector = [0.0] * dim
    normalized = "".join(str(text or "").lower().split())
    tokens = [normalized[i : i + 2] for i in range(max(len(normalized) - 1, 0))]
    if not tokens and normalized:
        tokens = [normalized]
    for token in tokens:
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        index = int.from_bytes(digest[:4], "big") % dim
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        vector[index] += sign
    norm = math.sqrt(sum(value * value for value in vector))
    return [value / norm for value in vector] if norm else [0.0] * dim


def cosine(left: list[float], right: list[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))
    if not left_norm or not right_norm:
        return 0.0
    return dot / (left_norm * right_norm)


class RecipeVectorIndex:
    def __init__(self, db_path: str | Path | None = None, dim: int = DEFAULT_DIM) -> None:
        self.db_path = Path(db_path or _DEFAULT_DB)
        self.dim = dim
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._lock = threading.RLock()
        with self._lock:
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS recipe_vectors ("
                "recipe_id TEXT PRIMARY KEY, doc TEXT NOT NULL, vector TEXT NOT NULL)"
            )
            self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def _cached(self) -> dict[str, tuple[str, list[float]]]:
        with self._lock:
            rows = self._conn.execute("SELECT recipe_id, doc, vector FROM recipe_vectors").fetchall()
        return {str(row[0]): (str(row[1]), json.loads(row[2])) for row in rows}

    def _ensure_vectors(self, items: list[tuple[str, str]], embed_fn: EmbedFn | None) -> dict[str, list[float]]:
        cached = self._cached()
        need = []
        vectors: dict[str, list[float]] = {}
        for item_id, doc in items:
            if item_id in cached and cached[item_id][0] == doc:
                vectors[item_id] = cached[item_id][1]
            else:
                need.append((item_id, doc))
        if need:
            texts = [doc for _, doc in need]
            computed: list[list[float]] | None = None
            if embed_fn is not None:
                try:
                    computed = embed_fn(texts)
                except Exception:
                    computed = None
            if not computed or len(computed) != len(texts):
                computed = [fallback_embed(text, self.dim) for text in texts]
            with self._lock:
                for (item_id, doc), vector in zip(need, computed):
                    vectors[item_id] = vector
                    self._conn.execute(
                        "INSERT INTO recipe_vectors(recipe_id, doc, vector) VALUES (?, ?, ?) "
                        "ON CONFLICT(recipe_id) DO UPDATE SET doc=excluded.doc, vector=excluded.vector",
                        (item_id, doc, json.dumps(vector)),
                    )
                self._conn.commit()
        return vectors

    def sync(self, recipes: list[dict[str, Any]], embed_fn: EmbedFn | None = None) -> int:
        items = [(str(recipe.get("id")), build_recipe_doc(recipe)) for recipe in recipes if recipe.get("id") is not None]
        self._ensure_vectors(items, embed_fn)
        return len(items)

    def search(
        self,
        query: str,
        recipes: list[dict[str, Any]] | None = None,
        embed_fn: EmbedFn | None = None,
        limit: int = 16,
    ) -> list[dict[str, Any]]:
        if limit <= 0:
            return []
        recipe_map = {str(recipe.get("id")): recipe for recipe in (recipes or []) if recipe.get("id") is not None}
        if recipes is not None:
            self.sync(recipes, embed_fn)
        candidate_ids = list(recipe_map) if recipe_map else list(self._cached())
        if not candidate_ids:
            return []
        if embed_fn is not None:
            try:
                vectors = embed_fn([query])
                query_vector = vectors[0] if vectors else fallback_embed(query, self.dim)
            except Exception:
                query_vector = fallback_embed(query, self.dim)
        else:
            query_vector = fallback_embed(query, self.dim)
        cached = self._cached()
        scored = []
        for recipe_id in candidate_ids:
            if recipe_id not in cached:
                continue
            score = cosine(query_vector, cached[recipe_id][1])
            scored.append({"recipe_id": recipe_id, "score": round(score, 6), "recipe": recipe_map.get(recipe_id)})
        scored.sort(key=lambda item: (-item["score"], str(item["recipe_id"])))
        return scored[:limit]


__all__ = ["RecipeVectorIndex", "build_recipe_doc", "fallback_embed", "cosine", "DEFAULT_DIM"]
