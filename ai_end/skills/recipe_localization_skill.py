"""食谱中文化约束：把外部抓取的食谱转换为完整中文字段后再入库。"""

from __future__ import annotations

import json
from typing import Any


def build_recipe_localization_messages(recipe: dict[str, Any]) -> list[dict[str, str]]:
    payload = {
        "name": recipe.get("name") or "",
        "cuisine": recipe.get("cuisine") or "",
        "tags": recipe.get("tags") or [],
        "ingredients": recipe.get("ingredients") or [],
        "steps": recipe.get("steps") or [],
        "suitable_for": recipe.get("suitable_for") or [],
    }
    return [
        {
            "role": "system",
            "content": (
                "你是食谱中文化转换器。把输入的外部食谱转换为简体中文。"
                "硬性约束：name、cuisine、tags、ingredients[].name、ingredients[].amount、steps、suitable_for "
                "必须全部是中文（数字、计量符号可以保留），不得出现任何英文字母；无法确认含义的食材写成“其他食材”。"
                "只返回 JSON 对象，字段与输入保持一致。"
            ),
        },
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]


__all__ = ["build_recipe_localization_messages"]
