"""仅由已通过管理员鉴权的后台入口调用，工具参数与普通业务隔离。"""

from __future__ import annotations

import json
import logging
import re
from datetime import date, timedelta

from backend.services import cook1cook_service as sync
from backend.services.ai_gateway_service import AiGatewayService

logger = logging.getLogger(__name__)
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "cook1cook_backfill", "description": "回拉指定香港历史日期发布的食谱。",
            "parameters": {
                "type": "object", "properties": {"date": {"type": "string", "format": "date"}},
                "required": ["date"], "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cook1cook_update_today", "description": "更新香港时间今天发布的食谱。",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
]


def dispatch(name, arguments):
    if not isinstance(arguments, dict):
        raise ValueError("工具参数必须为对象")
    if name == "cook1cook_backfill" and set(arguments) == {"date"}:
        return sync.submit(sync.past_day(arguments["date"]))
    if name == "cook1cook_update_today" and not arguments:
        return sync.submit(sync.now_hk().date())
    raise ValueError("工具名或参数无效。仅可更新今天或传入 date 回拉历史日期")


def assistant(message, gateway: AiGatewayService):
    if not isinstance(message, str) or not message.strip() or len(message) > 500:
        raise ValueError("请提供不超过 500 字的采集指令")
    if not sync.enabled():
        return {"status": "disabled", "message": "Cook1Cook 采集未启用"}
    # 日期必须可以从管理员原话独立核对，拒绝模型自行补全或换日。
    today = sync.now_hk().date()
    dates = {date(int(y), int(m), int(d)) for y, m, d in
             re.findall(r"(?<!\d)(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})(?!\d)", message)}
    for word, days in (("今天", 0), ("今日", 0), ("昨天", 1), ("昨日", 1), ("前天", 2)):
        if word in message:
            dates.add(today - timedelta(days=days))
    clarify = {"status": "clarify", "message": "请指定一个回拉日期（YYYY-MM-DD）或明确要求更新今天。"}
    if len(dates) != 1:
        return clarify
    target = dates.pop()
    if target > today:
        raise ValueError("不能采集未来日期")
    messages = [
        {"role": "system", "content": (
            f"今天为香港时间 {today}。只响应明确的食谱采集指令，每次只调用一个工具。"
            "回拉历史食谱而日期不明确时必须询问日期，不猜测，不调用工具。不得编造任务结果。"
        )},
        {"role": "user", "content": message},
    ]
    reply = gateway.complete_json(messages, pool_kind="text", max_tokens=512, tools=TOOLS)
    calls = reply["tool_calls"]
    if not calls:
        return clarify
    if not isinstance(calls, list) or len(calls) != 1 or not isinstance(calls[0], dict):
        raise ValueError("一次只能请求一个采集操作")
    call = calls[0]
    function = call.get("function")
    if call.get("type") != "function" or not isinstance(call.get("id"), str) or not call["id"] or not isinstance(function, dict):
        raise ValueError("无效的工具调用")
    if not isinstance(function.get("arguments"), str):
        raise ValueError("工具调用缺少参数")
    arguments = json.loads(function["arguments"])
    expected = "cook1cook_update_today" if target == today else "cook1cook_backfill"
    if function.get("name") != expected or arguments != ({} if target == today else {"date": target.isoformat()}):
        raise ValueError("工具与指定日期不一致，请重新指定日期")
    result = dispatch(expected, arguments)
    messages.extend([
        {"role": "assistant", "content": None, "tool_calls": calls},
        {"role": "tool", "tool_call_id": call["id"], "content": json.dumps(result, ensure_ascii=False)},
        {"role": "user", "content": '仅返回 JSON {"ack":true} 确认收到任务状态。'},
    ])
    # 第二轮禁用工具。即使模型回传失败，前端仍拿到真实任务编号，不会因重试重复入队。
    try:
        gateway.complete_json(messages, pool_kind="text", max_tokens=64, response_format_type="json_object")
    except Exception:
        logger.warning("采集结果回传失败 job=%s", result.get("job_id"))
    return {**result, "tool_call_id": call["id"], "tool": function["name"]}
