"""compare_page.py —— 页面四：多模型对比

职责：CAP-CMP-01 公平性 → CAP-CMP-05 归一化 → 雷达图 → CAP-CMP-04 矩阵 → CMP-06 结论。
依赖：dash、dash_bootstrap_components、plotly.graph_objects、molbench.ui.common。
对应：04 §2.6 页面四、§11 F-11 ~ F-13。
"""

from __future__ import annotations

from typing import Any

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import Input, Output, State, dcc, html, no_update

from molbench.ui.common import (
    alert,
    banner,
    call_cap,
    card,
    columns,
    data_table,
    empty_hint,
    fmt,
    fmt_ci,
    loading,
    pick,
    run_options,
    series_color,
    user_message,
)
from molbench.ui.theme import THEME, muted_style, plotly_layout

MAX_RADAR_AXES = 8


def _run_label(options: list[dict[str, Any]] | None, run_id: int) -> str:
    """从下拉项里取简称（去掉状态后缀）。"""
    for item in options or []:
        if item.get("value") == run_id:
            return str(item.get("label", "")).split(" ·")[0]
    return f"#{run_id}"


def layout() -> html.Div:
    """页面四根组件。"""
    selector = html.Div(
        [
            html.Div(
                [
                    html.Div(
                        "选择批次（可多选）",
                        style={
                            "fontSize": THEME["small_size"],
                            "fontWeight": "500",
                            "marginBottom": "4px",
                        },
                    ),
                    dcc.Dropdown(
                        id="cmp-runs",
                        options=[],
                        value=[],
                        multi=True,
                        placeholder="选择 2 个以上批次",
                        clearable=False,
                    ),
                ],
                style={"flex": "1 1 460px", "minWidth": "320px"},
            ),
            html.Div(
                [
                    dbc.Button(
                        "开始对比",
                        id="cmp-compare",
                        color="primary",
                        n_clicks=0,
                        style={"marginRight": "8px"},
                    ),
                    dbc.Button(
                        "等量抽样", id="cmp-align", color="secondary", n_clicks=0
                    ),
                ],
                style={"marginTop": "18px"},
            ),
        ],
        style={
            "display": "flex",
            "gap": "12px",
            "flexWrap": "wrap",
            "alignItems": "flex-start",
        },
    )

    delta_controls = html.Div(
        [
            dcc.Dropdown(
                id="cmp-delta-a",
                options=[],
                value=None,
                placeholder="批次 A",
                clearable=False,
                style={"width": "200px"},
            ),
            dcc.Dropdown(
                id="cmp-delta-b",
                options=[],
                value=None,
                placeholder="批次 B",
                clearable=False,
                style={"width": "200px"},
            ),
            dbc.Button("计算差值", id="cmp-delta-run", color="secondary", n_clicks=0),
        ],
        style={"display": "flex", "gap": "8px", "flexWrap": "wrap"},
    )

    return html.Div(
        [
            html.Div(
                [
                    html.H2(
                        "四 多模型对比",
                        style={"margin": "0 0 8px", "fontSize": THEME["display_size"], "fontWeight": "500", "letterSpacing": "-0.01em", "lineHeight": "1.1"},
                    ),
                    html.Div(
                        "先看公平性提示，再看归一化矩阵与显著性矩阵；"
                        "指标口径由 CAP-CMP-05 按方向归一化。",
                        style=muted_style(),
                    ),
                ],
                style={"marginBottom": THEME["gap"]},
            ),
            card("对比对象", selector, note="CAP-ARC-04 列批次 / CAP-CMP-02 等量抽样"),
            html.Div(id="cmp-status", style={"marginBottom": "8px"}),
            html.Div(id="cmp-align-status", style={"marginBottom": "8px"}),
            html.Div(id="cmp-fairness", style={"marginBottom": "8px"}),
            columns(
                card(
                    "归一化指标矩阵",
                    loading(html.Div(id="cmp-norm", children=empty_hint())),
                    note="括号内为原始值",
                ),
                card(
                    "雷达图",
                    loading(
                        html.Div(
                            dcc.Graph(
                                id="cmp-radar",
                                figure=go.Figure(layout=plotly_layout(460)),
                                config={"displaylogo": False},
                            )
                        )
                    ),
                    note="CAP-CMP-05 归一化后绘图",
                ),
                widths=("minmax(360px, 1fr)", "minmax(360px, 1fr)"),
            ),
            card(
                "显著性矩阵",
                html.Div(
                    [
                        dcc.Dropdown(
                            id="cmp-metric",
                            options=[],
                            value=None,
                            placeholder="选择指标",
                            clearable=False,
                            style={"maxWidth": "320px", "marginBottom": "12px"},
                        ),
                        loading(html.Div(id="cmp-significance", children=empty_hint())),
                    ]
                ),
                note="CAP-CMP-04；≈ 表示差异不显著，> / < 表示方向",
            ),
            card(
                "差值显著性",
                html.Div(
                    [
                        delta_controls,
                        html.Div(
                            id="cmp-delta",
                            children=empty_hint("选择两个批次后计算 Δ 与置信区间。"),
                            style={"marginTop": "12px"},
                        ),
                    ]
                ),
                note="CAP-CMP-03",
            ),
            card(
                "对比结论",
                loading(
                    html.Div(
                        id="cmp-conclusion",
                        children=empty_hint("执行对比后生成 3–5 句结论。"),
                    )
                ),
                note="CAP-CMP-06",
            ),
            dcc.Store(id="cmp-matrix", data={}),
        ]
    )


def _fairness_view(result: dict[str, Any]) -> Any:
    """公平性横幅：样本量差异过大时给出明确警示。"""
    sizes = result.get("sizes") or {}
    detail = "；".join(f"#{key}: {fmt(value)} 条" for key, value in sizes.items())
    if result.get("comparable"):
        return banner(
            f"公平性检查通过：样本量差异 {fmt(result.get('ratio'))}，"
            f"未超过 20% 阈值。{detail}",
            "success",
        )
    warnings = result.get("warnings") or ["样本量差异超过阈值"]
    return banner(
        html.Div(
            [
                html.Div("公平性提示", style={"fontWeight": "500"}),
                html.Ul([html.Li(str(item)) for item in warnings]),
                html.Div(detail, style={"color": THEME["muted"]}),
            ]
        ),
        "warning",
    )


def _norm_view(result: dict[str, Any], runs: list[int], options: Any) -> Any:
    """归一化矩阵：单元格为 归一化值（原始值）。"""
    norm = result.get("norm") or {}
    raw = result.get("raw") or {}
    metrics = list(norm)
    if not metrics:
        return empty_hint("所选批次没有落库指标，无法归一化。")
    headers = ["指标"] + [_run_label(options, run_id) for run_id in runs]
    rows: list[list[Any]] = []
    for metric in metrics:
        row: list[Any] = [metric]
        for run_id in runs:
            key = str(run_id)
            value = (norm.get(metric) or {}).get(key)
            original = (raw.get(metric) or {}).get(key)
            row.append(f"{fmt(value)}（{fmt(original)}）")
        rows.append(row)
    return data_table(headers, rows)


def _radar_figure(result: dict[str, Any], runs: list[int], options: Any) -> go.Figure:
    """雷达图：每个批次一条封闭折线，取前 8 个指标避免标签拥挤。"""
    norm = result.get("norm") or {}
    metrics = list(norm)[:MAX_RADAR_AXES]
    figure = go.Figure()
    if not metrics or not runs:
        figure.update_layout(**plotly_layout(460, title="暂无可绘制的指标"))
        figure.add_annotation(
            text="执行对比后显示雷达图",
            showarrow=False,
            font={"color": THEME["muted"]},
        )
        return figure
    for index, run_id in enumerate(runs):
        column = norm.get(metrics[0]) or {}
        if str(run_id) not in column:
            continue
        radii = [
            float((norm.get(metric) or {}).get(str(run_id), 0.0)) for metric in metrics
        ]
        figure.add_trace(
            go.Scatterpolar(
                r=radii + radii[:1],
                theta=metrics + metrics[:1],
                fill="toself",
                name=_run_label(options, run_id),
                line={"color": series_color(index), "width": 2},
                opacity=0.7,
                hovertemplate="%{theta}: %{r:.3f}<extra>%{fullData.name}</extra>",
            )
        )
    figure.update_layout(**plotly_layout(460, title="归一化指标雷达（0–1，越大越好）"))
    figure.update_layout(
        polar={
            "bgcolor": THEME["surface"],
            "radialaxis": {
                "visible": True,
                "range": [0, 1],
                "gridcolor": THEME["grid"],
                "tickfont": {"size": 10},
            },
            "angularaxis": {"gridcolor": THEME["grid"], "tickfont": {"size": 11}},
        },
        showlegend=True,
    )
    return figure


def _matrix_view(
    metric: str | None,
    matrix_data: dict[str, Any] | None,
    runs: list[int] | None,
    options: Any,
) -> Any:
    """显著性矩阵：行列为批次，单元格为 CAP-CMP-04 给出的判定符号。"""
    if not metric or not matrix_data:
        return empty_hint("执行“开始对比”后显示显著性矩阵。")
    pairs = matrix_data.get(metric) or {}
    order = list(runs or [])
    if not order:
        return empty_hint("请选择至少两个批次。")
    headers = ["批次"] + [_run_label(options, run_id) for run_id in order]
    rows = [
        [
            _run_label(options, run_a),
            *[pairs.get(f"{run_a}-{run_b}", "—") for run_b in order],
        ]
        for run_a in order
    ]
    return data_table(headers, rows)


def register(app: Any, ctx: Any) -> None:
    """注册页面四的四个回调。"""

    @app.callback(
        Output("cmp-runs", "options"),
        Output("cmp-runs", "value"),
        Output("cmp-delta-a", "options"),
        Output("cmp-delta-a", "value"),
        Output("cmp-delta-b", "options"),
        Output("cmp-delta-b", "value"),
        Input("app-project", "value"),
        Input("main-tabs", "value"),
        State("cmp-runs", "value"),
        State("cmp-delta-a", "value"),
        State("cmp-delta-b", "value"),
    )
    def _sync_runs(
        project: int | None,
        _tab: str | None,
        current: list[int] | None,
        current_a: int | None,
        current_b: int | None,
    ) -> tuple[Any, ...]:
        options = run_options(ctx, project)
        values = [item["value"] for item in options]
        kept = [value for value in (current or []) if value in values]
        if not kept:
            kept = values[:3]
        return (
            options,
            kept,
            options,
            pick(options, current_a),
            options,
            pick(options, current_b),
        )

    @app.callback(
        Output("cmp-fairness", "children"),
        Output("cmp-radar", "figure"),
        Output("cmp-norm", "children"),
        Output("cmp-metric", "options"),
        Output("cmp-metric", "value"),
        Output("cmp-matrix", "data"),
        Output("cmp-conclusion", "children"),
        Output("cmp-status", "children"),
        Input("cmp-compare", "n_clicks"),
        State("cmp-runs", "value"),
        State("cmp-runs", "options"),
        prevent_initial_call=True,
    )
    def _compare(
        _clicks: int | None,
        runs: list[int] | None,
        options: list[dict[str, Any]] | None,
    ) -> tuple[Any, ...]:
        if not runs:
            return (
                no_update,
                no_update,
                no_update,
                no_update,
                no_update,
                no_update,
                no_update,
                alert("请先选择批次；没有批次时请到指标计算页生成。", "warning"),
            )
        payload = {"run_ids": [int(run_id) for run_id in runs]}
        try:
            fairness = call_cap(ctx, "CAP-CMP-01", payload)
            normalized = call_cap(ctx, "CAP-CMP-05", payload)
            matrix = call_cap(ctx, "CAP-CMP-04", payload)
            conclusion = call_cap(ctx, "CAP-CMP-06", payload)
        except Exception as exc:
            return (
                no_update,
                no_update,
                no_update,
                no_update,
                no_update,
                no_update,
                no_update,
                alert(user_message(exc)),
            )

        metrics = list(normalized.get("norm") or {})
        metric_options = [{"label": key, "value": key} for key in metrics]
        status = banner(
            f"已对比 {len(runs)} 个批次、{len(metrics)} 项指标，"
            f"耗时 {fmt(matrix.get('_ms'))} ms（显著性矩阵）。",
            "success",
        )
        return (
            _fairness_view(fairness),
            _radar_figure(normalized, [int(run_id) for run_id in runs], options),
            _norm_view(normalized, [int(run_id) for run_id in runs], options),
            metric_options,
            metrics[0] if metrics else None,
            matrix,
            html.Div(
                conclusion.get("text") or "—",
                style={"lineHeight": "1.8", "fontSize": THEME["font_size"]},
            ),
            status,
        )

    @app.callback(
        Output("cmp-significance", "children"),
        Input("cmp-metric", "value"),
        State("cmp-matrix", "data"),
        State("cmp-runs", "value"),
        State("cmp-runs", "options"),
    )
    def _show_matrix(
        metric: str | None,
        matrix_data: dict[str, Any] | None,
        runs: list[int] | None,
        options: list[dict[str, Any]] | None,
    ) -> Any:
        return _matrix_view(metric, matrix_data, runs, options)

    @app.callback(
        Output("cmp-align-status", "children"),
        Input("cmp-align", "n_clicks"),
        State("cmp-runs", "value"),
        State("app-project", "value"),
        prevent_initial_call=True,
    )
    def _align(_clicks: int | None, runs: list[int] | None, project: int | None) -> Any:
        if not runs or project is None:
            return alert("请先选择批次与项目。", "warning")
        try:
            result = call_cap(
                ctx,
                "CAP-CMP-02",
                {"project_id": int(project), "run_ids": [int(item) for item in runs]},
            )
        except Exception as exc:
            return alert(user_message(exc))
        mapping = result.get("dataset_ids") or {}
        detail = "；".join(
            f"批次 #{key} → 数据集 #{value}" for key, value in mapping.items()
        )
        return banner(
            f"{result.get('message') or '已完成等量抽样'}（目标样本量 "
            f"{fmt(result.get('n_target'))}）。{detail}",
            "success",
        )

    @app.callback(
        Output("cmp-delta", "children"),
        Input("cmp-delta-run", "n_clicks"),
        State("cmp-delta-a", "value"),
        State("cmp-delta-b", "value"),
        State("cmp-metric", "value"),
        prevent_initial_call=True,
    )
    def _delta(
        _clicks: int | None,
        run_a: int | None,
        run_b: int | None,
        metric: str | None,
    ) -> Any:
        if run_a is None or run_b is None:
            return alert("请选择批次 A 与批次 B。", "warning")
        if not metric:
            return alert("请先在下拉框选择指标。", "warning")
        try:
            result = call_cap(
                ctx,
                "CAP-CMP-03",
                {"run_a": int(run_a), "run_b": int(run_b), "metric": metric},
            )
        except Exception as exc:
            return alert(user_message(exc))
        verdict = result.get("verdict") or "—"
        level = "success" if verdict in (">", "<") else "info"
        return html.Div(
            [
                banner(
                    f"{metric}：Δ = {fmt(result.get('delta'))}，"
                    f"95% CI = {fmt_ci(result.get('ci_low'), result.get('ci_high'))}，"
                    f"判定 {verdict}。",
                    level,
                ),
                html.Div(
                    "判定说明：> / < 表示在 95% 置信水平下差异显著，≈ 表示不显著。",
                    style=muted_style(),
                ),
            ]
        )
