"""仅由已通过管理员鉴权的后台入口调用，工具参数与普通业务隔离。"""

from __future__ import annotations

import json
import logging
import re
from datetime import date, timedelta

from backend.services import cook1cook_service as sync
from backend.services.ai_gateway_service import AiGatewayService
from backend.services.food_domain_guard import filter_food_terms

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


def _plan(message, gateway):
    """模型仅规划检索词和条件，库存和增量均由业务层核算。"""
    prompt = (
        "将食谱采集指令转为JSON。仅接受采集、拉取或补充食谱的命令，拒绝网址及其他指令。"
        "输出 mode(add新增或total补足公共库总量)、count(正整数，100多按120)、"
        "terms(最多8个独立的、适合Cook1Cook站内检索的简体中文短语，按相关度从高到低，"
        "中餐用中式，中式家常菜保留为中式家常菜，具体菜名保留原名。完全不限品类才可为空)、exclude(明确排除的食材或菜类短词数组)。"
        "不要将数量、请求本身、网址或个人信息写入检索词。闲聊、非食谱采集的请求一律忽略并返回空对象。"
        "若没有明确数量或不支持的任务，返回空对象。"
    )
    clarify = {"status": "clarify", "message": "请说明采集目标，例如「拉取100道中式家常菜」或「把食谱库补到5000道」。"}
    if not re.search(r"[0-9一二三四五六七八九十百千万两]", message):
        return clarify
    if re.search(r"https?://|www\.", message, re.I):
        raise ValueError("只支持在固定来源按食谱条件采集")
    plan = gateway.complete_json([{"role": "system", "content": prompt}, {"role": "user", "content": message}],
                                pool_kind="text", max_tokens=512, response_format_type="json_object")
    if not isinstance(plan, dict) or plan.get("mode") not in ("add", "total"):
        return clarify
    count = plan.get("count")
    if type(count) is not int or not 1 <= count <= 50000:
        return clarify
    numeric = re.findall(r"(\d+)\s*(多|余|万|千|百)?", message)
    if numeric:
        # 明确数量不可被模型替换。近似数量允许上浮两成，并在任务进度中显示实际目标。
        if len(numeric) != 1:
            return clarify
        value, unit = numeric[0]
        exact = int(value) * {"万": 10000, "千": 1000, "百": 100}.get(unit, 1)
        if unit in ("多", "余"):
            count = exact + max(1, exact // 5)
        elif count != exact:
            return clarify
    if not 1 <= count <= 50000:
        raise ValueError("请指定 1 至 50000 道的目标数量")
    if "terms" not in plan:
        return clarify
    for name in ("terms", "exclude"):
        words = plan.get(name, [])
        if not isinstance(words, list) or len(words) > 8 or not all(
            isinstance(word, str) and re.fullmatch(r"[一-龥A-Za-z0-9]{1,20}", word) for word in words
        ):
            raise ValueError("请使用简短的菜名、菜系或食材描述")
        # 越界的闲聊词直接剔除，只保留能落到食谱、食材、菜系或营养条件的检索词。
        plan[name] = filter_food_terms(list(dict.fromkeys(words)))
    if plan["mode"] == "add" and not plan["terms"]:
        # 只有不限品类的总量补足才允许空检索词，定向新增必须有合法饮食条件。
        return {"status": "clarify", "message": "只支持按菜系、食材或菜名等食谱条件采集，请补充采集目标。"}
    return sync.submit_plan(message, count, plan["mode"], plan["terms"], plan["exclude"])


def assistant(message, gateway: AiGatewayService):
    if not isinstance(message, str) or not message.strip() or len(message) > 500:
        raise ValueError("请提供不超过 500 字的采集指令")
    # 日期必须可以从管理员原话独立核对，拒绝模型自行补全或换日。
    today = sync.now_hk().date()
    dates = {date(int(y), int(m), int(d)) for y, m, d in
             re.findall(r"(?<!\d)(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})(?!\d)", message)}
    for word, days in (("今天", 0), ("今日", 0), ("昨天", 1), ("昨日", 1), ("前天", 2)):
        if word in message:
            dates.add(today - timedelta(days=days))
    clarify = {"status": "clarify", "message": "请指定一个回拉日期（YYYY-MM-DD）或明确要求更新今天。"}
    if not dates:
        return _plan(message, gateway)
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
