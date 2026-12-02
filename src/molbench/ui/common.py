"""common.py —— UI 公共工具：能力调用、数值格式化、卡片与提示组件

职责：把"调能力 + 兜异常 + 格式化 + 选项拼装"收敛到一处，页面只做渲染。
依赖：dash / dash_bootstrap_components / molbench.ui.theme。
说明：MBError 通过 ``user_text()`` 协议识别，UI 层不 import core（遵守 L7）。
对应：04 §2.6 页面与能力组合、§5.3 交互规范。
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from dash import dcc, html

from molbench.ui.theme import (
    CATEGORICAL,
    THEME,
    banner_style,
    card_body_style,
    card_header_style,
    card_style,
    muted_style,
    table_style,
    td_style,
    th_style,
)

EMPTY = "—"
DIGITS = 3
EMPTY_PAGE_HINT = "先到数据导入页完成导入，再回到本页选择数据集。"


# ------------------------------------------------------------------ 能力调用
def call_cap(
    app: Any, cap_id: str, payload: dict[str, Any] | None = None
) -> dict[str, Any]:
    """调用一个原子能力（唯一入口见 04 §2.3）。

    Args:
        app: ``AppContext``，提供 ``caps`` 与 ``cap_ctx``。
        cap_id: 能力 ID，例如 ``CAP-IMP-03``。
        payload: 入参字典；缺省为空字典。

    Returns:
        能力出参字典，含注册表附加的 ``_cap`` 与 ``_ms``。

    Raises:
        Exception: 原样抛出 ``MBError``，由页面转成用户提示，不暴露堆栈。
    """
    return app.caps.invoke(cap_id, payload or {}, app.cap_ctx)


def user_message(exc: BaseException) -> str:
    """取用户可读文案：MBError 走 ``user_text()``，其它异常给通用提示。"""
    render = getattr(exc, "user_text", None)
    if callable(render):
        try:
            return str(render())
        except Exception:  # noqa: BLE001 - 文案生成失败时退回通用提示
            return "操作失败，请查看日志后重试。"
    return "操作失败，请查看日志后重试。"


# ------------------------------------------------------------------ 数值格式
def fmt(value: Any, digits: int = DIGITS) -> str:
    """格式化数值：测量值保留 3 位小数，空值显示破折号，计数按整数。"""
    if value is None or value == "":
        return EMPTY
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            return EMPTY
        return f"{value:.{digits}f}"
    return str(value)


def fmt_ci(low: Any, high: Any, digits: int = DIGITS) -> str:
    """格式化置信区间；两端都缺失时只显示破折号。"""
    if low is None and high is None:
        return EMPTY
    return f"[{fmt(low, digits)}, {fmt(high, digits)}]"


def fmt_pct(value: Any, digits: int = DIGITS) -> str:
    """比率转百分比文案（0.8732 → 87.320%）。"""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return EMPTY
    return f"{value * 100:.{digits}f}%"


def short_text(text: Any, limit: int = 42) -> str:
    """超长文本截断，避免表格被单行撑破。"""
    raw = "" if text is None else str(text)
    return raw if len(raw) <= limit else raw[: limit - 1] + "…"


# ------------------------------------------------------------------ 组件
def loading(children: Any, label: str = "") -> dcc.Loading:
    """给耗时操作加转圈态（04 §5.3：>300ms 的操作必须有 loading）。

    Args:
        children: 被包裹的组件；其 id 是回调的输出目标。
        label: 预留的提示文案，显示在转圈下方（Dash 默认不显示，占位备查）。
    """
    del label  # Dash 的 Loading 不支持自定义文案，保留参数以标注语义
    return dcc.Loading(
        children=children,
        type="circle",
        color=THEME["primary"],
        style={"minHeight": "48px"},
    )


def columns(*children: Any, widths: Sequence[str] | None = None) -> html.Div:
    """分栏容器：不依赖 Bootstrap 栅格，窗口变窄时自动堆叠。

    Args:
        children: 各栏内容。
        widths: 各栏的 ``grid-template-columns`` 片段，缺省等宽。

    Returns:
        使用 CSS Grid 的容器组件。
    """
    template = " ".join(widths or ["minmax(320px, 1fr)"] * len(children))
    return html.Div(
        list(children),
        style={
            "display": "grid",
            "gridTemplateColumns": template,
            "gap": THEME["gap"],
            "alignItems": "start",
        },
    )


def card(title: str, body: Any, note: str | None = None) -> html.Div:
    """带标题栏的内容卡片；note 显示为标题右侧的灰色说明。"""
    header = html.Div(
        [
            html.Span(title),
            html.Span(note or "", style={"marginLeft": "8px", "fontWeight": "400"}),
        ],
        style=dict(card_header_style(), fontSize=THEME["font_size"]),
    )
    return html.Div(
        [header, html.Div(body, style=card_body_style())], style=card_style()
    )


def empty_hint(text: str = EMPTY_PAGE_HINT) -> html.Div:
    """空态提示：不报错，只告诉用户下一步去哪。"""
    return html.Div(text, style=dict(muted_style(), padding="8px 0"))


def alert(text: str, level: str = "danger") -> html.Div:
    """错误 / 提示横幅；文案来自 ``MBError.user_text()``。"""
    return html.Div(str(text), style=banner_style(level))


def banner(text: Any, level: str = "info") -> html.Div:
    """普通信息横幅，接受组件或字符串。"""
    body = text if isinstance(text, str) else html.Div(text)
    return html.Div(body, style=banner_style(level))


def badge(text: str, level: str = "primary") -> html.Span:
    """小标签，用于状态与计数。"""
    palette = {
        "success": (THEME["success_soft"], THEME["success"]),
        "warning": (THEME["warning_soft"], THEME["warning"]),
        "danger": (THEME["danger_soft"], THEME["danger"]),
    }
    background, color = palette.get(level, (THEME["primary_soft"], THEME["primary"]))
    return html.Span(
        text,
        style={
            "display": "inline-block",
            "padding": "1px 8px",
            "marginRight": "6px",
            "borderRadius": "10px",
            "background": background,
            "color": color,
            "fontSize": THEME["small_size"],
            "fontWeight": "600",
        },
    )


def data_table(
    headers: Sequence[str],
    rows: Sequence[Sequence[Any]],
    empty_text: str = "暂无数据",
) -> html.Div:
    """朴素表格：表头 + 数据行；空行时给一句提示而不是空白。"""
    if not rows:
        return empty_hint(empty_text)
    head = html.Thead(
        html.Tr([html.Th(str(name), style=th_style()) for name in headers])
    )
    body = html.Tbody(
        [
            html.Tr(
                [html.Td(cell, style=td_style()) for cell in row],
                style={"background": "#FFFFFF" if index % 2 == 0 else "#FAFBFD"},
            )
            for index, row in enumerate(rows)
        ]
    )
    return html.Div(
        html.Table([head, body], style=table_style()),
        style={"overflowX": "auto"},
    )


def kv_rows(pairs: Sequence[tuple[str, Any]]) -> html.Div:
    """两列键值表，用于摘要信息（编码、有效率、路径等）。"""
    rows = [
        [html.Span(key, style={"color": THEME["muted"]}), value] for key, value in pairs
    ]
    return data_table(["项目", "值"], rows)


def svg_block(svg: str, width: int = 260) -> html.Div:
    """把 RDKit 生成的 SVG 字符串嵌入页面（Dash 4 用 Markdown 承载原始 HTML）。

    Dash 4.5 起 ``html.Div`` 不再支持 ``dangerously_allow_html``，因此改用
    ``dcc.Markdown`` 的对应开关渲染 ``<svg>`` 片段，并去掉 XML 声明。
    """
    body = (svg or "").strip()
    if body.startswith("<?xml"):
        body = body.split("?>", 1)[-1].strip()
    if not body:
        return empty_hint("没有可显示的结构")
    if not body.startswith("<"):
        return html.Div(body, style=muted_style())
    return html.Div(
        dcc.Markdown(body, dangerously_allow_html=True),
        style={"width": f"{width}px", "maxWidth": "100%"},
    )


# ------------------------------------------------------------------ 选项拼装
def pick(options: Sequence[dict[str, Any]], current: Any) -> Any:
    """保留仍有效的当前选项，否则退回第一个。"""
    values = [item.get("value") for item in options]
    if current in values:
        return current
    return values[0] if values else None


def dataset_options(
    app: Any, project_id: Any, session: Sequence[dict[str, Any]] | None
) -> list[dict[str, Any]]:
    """拼装数据集下拉项。

    能力清单里没有"列数据集"能力（CAP-ARC-02 列项目、CAP-ARC-04 列批次），
    因此这里合并两个真实来源：本会话中经 CAP-IMP-04 登记过的数据集，
    以及本项目中已被批次引用过的数据集（CAP-ARC-04）。不构造假数据。

    Args:
        app: ``AppContext``。
        project_id: 当前项目 ID；为 None 时只回放会话内数据集。
        session: ``mb-datasets`` 存储的数据集条目。

    Returns:
        形如 ``[{"label": ..., "value": dataset_id}]`` 的选项列表。
    """
    items: dict[int, dict[str, Any]] = {}
    if project_id is not None:
        # 优先用 CAP-IMP-07 列出项目下的全部数据集（跨会话可靠）
        try:
            listed_ds = call_cap(app, "CAP-IMP-07", {"project_id": int(project_id)})
        except Exception:  # noqa: BLE001 - 列举失败不阻塞页面
            listed_ds = {"datasets": []}
        for row in listed_ds.get("datasets", []):
            dataset_id = int(row.get("dataset_id") or 0)
            if dataset_id <= 0:
                continue
            role = "参考集" if row.get("role") == "reference" else "生成集"
            label = str(row.get("label") or "数据集")
            items[dataset_id] = {
                "label": f"{label}（{role} #{dataset_id}，{row.get('n_valid', 0)} 有效）",
                "value": dataset_id,
            }
    for entry in session or []:
        if not isinstance(entry, dict):
            continue
        if project_id is not None and entry.get("project_id") not in (None, project_id):
            continue
        dataset_id = entry.get("id")
        if dataset_id is None:
            continue
        label = str(entry.get("label") or "数据集")
        items[int(dataset_id)] = {
            "label": f"{label}（#{int(dataset_id)}）",
            "value": int(dataset_id),
        }
    if project_id is not None:
        try:
            listed = call_cap(app, "CAP-ARC-04", {"project_id": int(project_id)})
        except Exception:  # noqa: BLE001 - 列举失败不阻塞页面，主操作仍会报错
            listed = {"runs": []}
        for run in listed.get("runs", []):
            dataset_id = int(run.get("dataset_id") or 0)
            if dataset_id <= 0 or dataset_id in items:
                continue
            name = str(run.get("model_label") or "模型")
            items[dataset_id] = {
                "label": f"{name}（数据集 #{dataset_id}）",
                "value": dataset_id,
            }
    return [items[key] for key in sorted(items)]


def run_options(app: Any, project_id: Any) -> list[dict[str, Any]]:
    """拼装批次下拉项（数据来自 CAP-ARC-04）。"""
    if project_id is None:
        return []
    try:
        listed = call_cap(app, "CAP-ARC-04", {"project_id": int(project_id)})
    except Exception:  # noqa: BLE001 - 同上，选项失败不抛到界面
        return []
    options: list[dict[str, Any]] = []
    for run in listed.get("runs", []):
        run_id = int(run.get("run_id") or 0)
        name = str(run.get("model_label") or "模型")
        status = str(run.get("status") or "")
        options.append(
            {
                "label": f"{name} · 批次 #{run_id}（{status}）",
                "value": run_id,
            }
        )
    return options


def series_color(index: int) -> str:
    """按固定顺序取多序列配色，保证同一次对比里颜色稳定。"""
    return CATEGORICAL[index % len(CATEGORICAL)]
