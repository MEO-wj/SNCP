from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any

from ai_end.data.food_catalog import FOOD_CATALOG, FOOD_CATEGORY_LABELS


def normalize_food_text(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", value.lower())


def _entry_aliases(entry: dict[str, Any]) -> list[str]:
    names = [entry.get("id") or "", entry.get("name") or "", *(entry.get("aliases") or [])]
    aliases: list[str] = []
    for name in names:
        normalized = normalize_food_text(str(name))
        if normalized and normalized not in aliases:
            aliases.append(normalized)
    return aliases


def get_catalog_prompt_lines() -> list[str]:
    lines: list[str] = []
    for entry in FOOD_CATALOG:
        alias_preview = ", ".join((entry.get("aliases") or [])[:4])
        lines.append(
            f'- {entry["id"]}: {entry["name"]} / {FOOD_CATEGORY_LABELS.get(entry["category"], entry["category"])}'
            f' / aliases: {alias_preview or entry["name"]} / default: {entry["default_weight_g"]}g'
        )
    return lines


def match_food_entry(value: str | None) -> dict[str, Any] | None:
    normalized = normalize_food_text(value)
    if not normalized:
        return None

    best_match: dict[str, Any] | None = None
    best_score = 0.0

    for entry in FOOD_CATALOG:
        aliases = _entry_aliases(entry)
        if normalized in aliases:
            return entry
        if any(alias and (alias in normalized or normalized in alias) for alias in aliases):
            return entry
        for alias in aliases:
            score = SequenceMatcher(None, normalized, alias).ratio()
            if score > best_score:
                best_match = entry
                best_score = score

    return best_match if best_score >= 0.62 else None


def build_catalog_meal_item(
    entry: dict[str, Any],
    *,
    weight_g: float | int | None = None,
    confidence: float | None = None,
    source: str = "catalog",
    display_name: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    resolved_weight = float(weight_g) if weight_g not in (None, "") else float(entry["default_weight_g"])
    resolved_weight = max(1.0, min(1200.0, resolved_weight))
    return {
        "name": entry["name"],
        "food_name": entry["name"],
        "canonical_name": entry["id"],
        "display_name": display_name or entry["name"],
        "category": entry["category"],
        "food_category": FOOD_CATEGORY_LABELS.get(entry["category"]),
        "weight_g": round(resolved_weight, 1),
        "confidence": round(float(confidence), 3) if confidence is not None else None,
        "source": source,
        "nutrition": entry["nutrition"],
        "matched": True,
        "notes": notes,
    }


# 先匹配完整名称，避免“糙米饭”同时命中“米饭”。
_FOOD_NAMES = {
    name.lower(): entry
    for entry in FOOD_CATALOG
    for name in [entry["name"], entry["id"], *entry.get("aliases", [])]
}
def exact_food_id(name: str) -> str | None:
    """仅在完整名称或登记别名匹配时关联食材，避免模糊命中改变过敏判断。"""
    return _FOOD_NAMES.get(name.strip().lower(), {}).get("id")


_FOOD_PATTERN = re.compile("|".join(re.escape(name) for name in sorted(_FOOD_NAMES, key=len, reverse=True)), re.I)
_GRAMS = re.compile(r"(\d+(?:\.\d+)?)\s*(?:克|g)", re.I)
_COUNT = re.compile(r"(\d+|[半一二两三四五六七八九十])\s*(?:个|颗|碗|份)")
_NUMBERS = dict(zip("半一二两三四五六七八九十", (0.5, 1, 2, 2, 3, 4, 5, 6, 7, 8, 9, 10)))


def build_local_hint_matches(hint_text: str | None) -> list[dict[str, Any]]:
    """按分句提取食物，明确克重优先，碗、份等按目录默认值估算。"""
    matches = []
    for phrase in re.split(r"[,，、;；。\n和及加]+", hint_text or ""):
        foods = list(_FOOD_PATTERN.finditer(phrase))
        for food in foods:
            entry = _FOOD_NAMES[food.group().lower()]
            weight = float(entry["default_weight_g"])
            if len(foods) == 1:
                grams = _GRAMS.search(phrase)
                count = _COUNT.search(phrase)
                if grams:
                    weight = float(grams[1])
                elif count:
                    unit_count = count[1]
                    weight *= int(unit_count) if unit_count.isdigit() else _NUMBERS[unit_count]
            if weight > 0:
                matches.append(build_catalog_meal_item(entry, weight_g=weight, source="local-hint"))
    return matches


__all__ = [
    "build_catalog_meal_item",
    "build_local_hint_matches",
    "get_catalog_prompt_lines",
    "match_food_entry",
    "normalize_food_text",
]
