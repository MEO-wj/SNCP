"""生成采集 Agent 课程报告的矢量插图（nature-scivis-studio 引擎 B）。

按期刊物理尺寸绘制：单位 mm，字号 pt，色板取自 svg_kit.ROLES。
输出 SVG 后经 render_svg.py 统一渲染为 PDF 与 300 dpi PNG。
"""

from __future__ import annotations

import sys
from pathlib import Path

SKILL_DIR = Path.home() / ".claude" / "skills" / "nature-scivis-studio"
sys.path.insert(0, str(SKILL_DIR / "scripts"))

from render_svg import render_svg_to_pub  # noqa: E402
import svg_kit  # noqa: E402
from svg_kit import MUTED, ROLES, SvgFigure, text_width  # noqa: E402

# 报告为中文图，优先使用系统已安装的 Noto Sans CJK SC；cairosvg 不做逐字回退。
svg_kit.FONT_STACK = "Noto Sans CJK SC, 'Liberation Sans', Arial, sans-serif"

OUT_DIR = Path(__file__).resolve().parent
FONT_HEADER = "#334155"


def _stage_header(f: SvgFigure, box, title: str, fill: str = "#E2E8F0") -> None:
    """在阶段容器顶部绘制居中的标题条，宽度按文字自适应。"""
    pad = 1.6
    tw = text_width(title, f.pt(6.5), True)
    w = min(box.w - 3.0, tw + 2 * pad)
    x = box.x + (box.w - w) / 2
    y = box.y + 1.8
    f.rect(x, y, w, 5.2, fill=fill, stroke="none", sw_pt=0, rx=2.4)
    f.text(x + w / 2, y + 2.6, title, size_pt=6.5, weight="bold",
           anchor="middle", color=FONT_HEADER, valign="middle")


def build_fig1(path: Path) -> dict:
    """图 1：四阶段融合架构图（136 mm 宽，适配正文 158 mm 版心）。"""
    f = SvgFigure(136, 90)
    stages = [
        ("需求与意图", [
            ("管理员指令", "自然语言 · 最多 500 字", "teal"),
            ("日期与定时", "今天/昨天 · 历史回拉", "teal"),
            ("推荐缺口", "搜索不足 · 自动补库", "teal"),
            ("应用层校验", "日期 · 数量 · 网址", "amber"),
        ]),
        ("Agent 编排", [
            ("意图与规划", "cook1cook_tools", "coral"),
            ("受限工具调用", "白名单 · 参数核对", "coral"),
            ("任务入队去重", "咨询锁 · 唯一索引", "blue"),
            ("双队列调度", "管理员 / 用户搜索", "blue"),
        ]),
        ("采集与加工", [
            ("检索策略", "分类 · 专题 · 翻页", "blue"),
            ("爬虫执行", "白名单 · 限速 · 详情", "blue"),
            ("内容加工", "繁转简 · 翻译 · 校验", "blue"),
            ("模型路由", "号池 · 重试 · 日志", "lavender"),
        ]),
        ("治理与发布", [
            ("待审暂存", "去重 · 摘要比对", "lavender"),
            ("人工审批", "编辑 · 通过/驳回", "amber"),
            ("正式食谱库", "封面落盘", "teal"),
            ("向量与推荐", "按最终内容建索引", "teal"),
        ]),
    ]
    x0, stage_w, gap = 2.0, 30.0, 4.0
    y0, stage_h = 3.0, 79.5
    boxes = []
    for i, (title, cards) in enumerate(stages):
        x = x0 + i * (stage_w + gap)
        box = f.stage(x, y0, stage_w, stage_h)
        _stage_header(f, box, title)
        boxes.append(box)
        card_h, card_gap = 15.0, 2.5
        cy = y0 + 9.5
        for name, desc, role in cards:
            f.card(x + 2.0, cy, stage_w - 4.0, card_h, name, desc,
                   role=role, title_pt=6.5, sub_pt=5.5, pad=1.3)
            cy += card_h + card_gap

    mid_y = y0 + stage_h / 2
    for i in range(3):
        xs = boxes[i].x + boxes[i].w + 0.15
        xe = boxes[i + 1].x - 0.35
        f.arrow([(xs, mid_y), (xe, mid_y)], sw_pt=0.9, head_mm=1.5)

    f.text(2.0, 86.5, "示意图：模型只负责意图解析与内容辅助；数量、日期、审批与发布由应用层规则约束。",
           size_pt=5.5, color=MUTED)
    svg = f.save(path.with_suffix(".svg"))
    return render_svg_to_pub(svg, out_stem=path)


def build_fig2(path: Path) -> dict:
    """图 2：任务状态迁移与统一治理（双面板 a / b）。"""
    f = SvgFigure(136, 106)
    f.panel_label("a", 2.0, 1.0)
    f.text(6.5, 1.2, "任务状态迁移（主路径）", size_pt=6.5, weight="bold", valign="top", color=FONT_HEADER)

    f.card(50, 7, 32, 11, "排队 queued", "任务已入队", role="gray",
           title_pt=6.5, sub_pt=5.5)
    f.card(50, 26, 32, 12, "运行 running", "主队列单消费者", role="blue",
           title_pt=6.5, sub_pt=5.5)
    f.card(10, 26, 30, 12, "暂停 paused", "可恢复", role="amber",
           title_pt=6.5, sub_pt=5.5)
    f.card(96, 26, 32, 12, "停止 stopped", "不可恢复", role="gray",
           title_pt=6.5, sub_pt=5.5)
    f.card(10, 48, 30, 11, "完成 completed", "达到目标", role="teal",
           title_pt=6.5, sub_pt=5.5)
    f.card(50, 48, 32, 11, "部分完成 partial", "待核实 / 错误", role="lavender",
           title_pt=6.5, sub_pt=5.5)
    f.card(96, 48, 30, 11, "失败 failed", "来源或模型异常", role="coral",
           title_pt=6.5, sub_pt=5.5)

    f.arrow([(66, 18.05), (66, 25.55)], sw_pt=0.8)
    f.text(68.0, 20.6, "调度消费", size_pt=5.5, color=MUTED, valign="middle")

    f.arrow([(49.95, 32), (40.4, 32)], sw_pt=0.8)
    f.text(45.0, 28.6, "暂停", size_pt=5.5, anchor="middle", color=MUTED, valign="middle")

    f.arrow([(25, 25.95), (25, 12.5), (49.55, 12.5)], sw_pt=0.8)
    f.text(37.0, 9.7, "继续", size_pt=5.5, anchor="middle", color=MUTED, valign="middle")

    f.arrow([(82.05, 32), (95.55, 32)], sw_pt=0.8)
    f.text(88.5, 28.6, "停止", size_pt=5.5, anchor="middle", color=MUTED, valign="middle")

    f.arrow([(62, 38.05), (25, 47.55)], sw_pt=0.8)
    f.arrow([(66, 38.05), (66, 47.55)], sw_pt=0.8)
    f.arrow([(70, 38.05), (111, 47.55)], sw_pt=0.8)

    f.text(4.0, 62.0,
           "注：queued 也可暂停进入 paused；queued、running、paused 均可被停止进入 stopped；",
           size_pt=5.2, color=MUTED)
    f.text(4.0, 64.8,
           "进程重启时 running 回退 queued；驳回记录按摘要避免重复采集。",
           size_pt=5.2, color=MUTED)

    f.panel_label("b", 2.0, 68.0)
    f.text(6.5, 68.2, "统一治理：所有采集路径只进入待审区，人工审批后才发布",
           size_pt=6.5, weight="bold", valign="top", color=FONT_HEADER)
    f.rect(2.0, 72.5, 132.0, 31.5, fill="#F8FAFC", stroke="#94A3B8",
           sw_pt=0.6, rx=2.0, dash="1.4 1.0")
    pending = f.card(8, 81.5, 30, 13, "待审暂存", "pending · 私有图片", role="lavender",
                     title_pt=6.5, sub_pt=5.5, pad=1.3)
    review = f.card(46, 81.5, 32, 13, "人工审核", "编辑 · 通过 / 驳回", role="amber",
                    title_pt=6.5, sub_pt=5.5, pad=1.3)
    approve = f.card(88, 75.0, 36, 12, "通过发布", "按最终内容建向量", role="teal",
                     title_pt=6.5, sub_pt=5.5, pad=1.3)
    reject = f.card(88, 90.0, 36, 12, "驳回留痕", "摘要比对 · 不再重抓", role="gray",
                    title_pt=6.5, sub_pt=5.5, pad=1.3)
    f.arrow([(pending.x + pending.w + 0.15, 88.0), (review.x - 0.4, 88.0)], sw_pt=0.8, head_mm=1.3)
    f.arrow([(review.x + review.w + 0.15, 88.0), (82.0, 88.0), (82.0, 81.0), (approve.x - 0.4, 81.0)],
            sw_pt=0.8, head_mm=1.3)
    f.arrow([(review.x + review.w + 0.15, 88.0), (82.0, 88.0), (82.0, 96.0), (reject.x - 0.4, 96.0)],
            sw_pt=0.8, head_mm=1.3)

    svg = f.save(path.with_suffix(".svg"))
    return render_svg_to_pub(svg, out_stem=path)


if __name__ == "__main__":
    for name, build in (("fig1_agent_architecture", build_fig1),
                        ("fig2_task_governance", build_fig2)):
        result = build(OUT_DIR / name)
        print(name, {k: v for k, v in result.items() if k != "lint"})
