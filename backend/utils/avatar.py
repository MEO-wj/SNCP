"""用注册时随机生成的 UUID 选定头像，同一账号在各端使用同一张图片。"""

from base64 import b64encode
from functools import lru_cache
from pathlib import Path
from uuid import UUID

_AVATARS = Path(__file__).resolve().parents[1] / "assets" / "avatars"
_GROUPS = {"男": "male", "女": "female", "male": "male", "female": "female"}


@lru_cache(maxsize=9)
def _portrait(group: str, index: int) -> str:
    source = (_AVATARS / f"{group}-{index}.jpg").read_bytes()
    return "data:image/jpeg;base64," + b64encode(source).decode("ascii")


def resolve_avatar(user_id: UUID | str, gender: str | None, uploaded: str | None) -> str:
    if uploaded:
        return uploaded
    group = _GROUPS.get(str(gender).strip().lower(), "neutral")
    return _portrait(group, UUID(str(user_id)).int % 3)
