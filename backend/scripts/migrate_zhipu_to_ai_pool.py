from __future__ import annotations

import argparse

from backend.config import Config
from backend.db import init_db
from backend.repository.ai_pool_repository import AiPoolRepository
from backend.services.ai_channel_service import AiChannelService


def main() -> None:
    parser = argparse.ArgumentParser(description="把现有 ZHIPU_* 配置迁移到数据库 AI 号池")
    parser.add_argument("--apply", action="store_true", help="实际写入；不传时仅检查迁移条件")
    args = parser.parse_args()

    config = Config()
    if not config.zhipu_api_key:
        raise SystemExit("未检测到 ZHIPU_API_KEY，无需迁移")
    if not config.ai_channel_master_key:
        raise SystemExit("AI_CHANNEL_MASTER_KEY 未配置，拒绝迁移明文密钥")

    if not args.apply:
        print("迁移检查通过：将创建智谱渠道及 GLM 文本/视觉部署；传入 --apply 执行。")
        return

    init_db()
    repository = AiPoolRepository()
    service = AiChannelService(config, repository)
    channel_ids: dict[str, int] = {}
    for pool_kind, name in (("text", "智谱文本渠道"), ("vision", "智谱视觉渠道")):
        existing = next(
            (
                item for item in repository.list_channels()
                if item["provider_type"] == "zhipu" and item["pool_kind"] == pool_kind
            ),
            None,
        )
        if existing:
            channel_id = int(existing["id"])
            service.rotate_credential(channel_id, config.zhipu_api_key, None)
        else:
            channel = service.create_channel(
                {
                    "name": name,
                    "pool_kind": pool_kind,
                    "provider_type": "zhipu",
                    "base_url": config.zhipu_base_url,
                    "credential": config.zhipu_api_key,
                    "enabled": True,
                },
                None,
            )
            channel_id = int(channel["id"])
        channel_ids[pool_kind] = channel_id

    current = repository.list_channels()
    deployments = [item for channel in current for item in channel.get("deployments") or []]
    text_rows = [item for item in deployments if item["pool_kind"] == "text"]
    vision_rows = [item for item in deployments if item["pool_kind"] == "vision"]
    if not any(int(item["channel_id"]) == channel_ids["text"] and item["upstream_model"] == config.zhipu_text_model for item in text_rows):
        text_rows.append({"channel_id": channel_ids["text"], "upstream_model": config.zhipu_text_model, "display_name": config.zhipu_text_model, "enabled": True, "priority": 10, "weight": 100})
    if not any(int(item["channel_id"]) == channel_ids["vision"] and item["upstream_model"] == config.zhipu_vision_model for item in vision_rows):
        vision_rows.append({"channel_id": channel_ids["vision"], "upstream_model": config.zhipu_vision_model, "display_name": config.zhipu_vision_model, "enabled": True, "priority": 10, "weight": 100})
    service.save_pool("text", text_rows, None)
    service.save_pool("vision", vision_rows, None)
    print("智谱渠道迁移完成。测试通过后再将 AI_ROUTER_MODE 切换为 pool。")


if __name__ == "__main__":
    main()
