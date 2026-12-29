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
        print("迁移检查通过：将创建统一智谱渠道并保存文本/视觉能力部署；传入 --apply 执行。")
        return

    init_db()
    repository = AiPoolRepository()
    service = AiChannelService(config, repository)
    existing = next(
        (
            item for item in repository.list_channels()
            if item["name"] == "智谱渠道" or item["provider_type"] == "zhipu"
        ),
        None,
    )
    if existing:
        channel_id = int(existing["id"])
        service.rotate_credential(channel_id, config.zhipu_api_key, None)
    else:
        channel = service.create_channel(
            {
                "name": "智谱渠道",
                "provider_type": "zhipu",
                "base_url": config.zhipu_base_url,
                "credential": config.zhipu_api_key,
                "enabled": True,
            },
            None,
        )
        channel_id = int(channel["id"])

    current = repository.list_channels()
    channel = next(item for item in current if int(item["id"]) == channel_id)
    rows = [dict(item) for item in channel.get("deployments") or []]
    desired = (
        (config.zhipu_text_model, "text", 10),
        (config.zhipu_vision_model, "vision", 10),
    )
    for upstream_model, capability, priority in desired:
        matched = next((item for item in rows if item["upstream_model"] == upstream_model), None)
        if matched:
            capabilities = list(matched.get("capabilities") or [])
            if capability not in capabilities:
                capabilities.append(capability)
            matched["capabilities"] = capabilities
        else:
            rows.append(
                {
                    "channel_id": channel_id,
                    "upstream_model": upstream_model,
                    "display_name": upstream_model,
                    "capabilities": [capability],
                    "enabled": True,
                    "priority": priority,
                    "weight": 100,
                }
            )
    service.save_channel_deployments(channel_id, rows, None)
    print("智谱渠道迁移完成。测试通过后再将 AI_ROUTER_MODE 切换为 pool。")


if __name__ == "__main__":
    main()
