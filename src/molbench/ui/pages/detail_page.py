"""detail_page.py —— 页面五：明细归因

职责：CAP-IMP-05 预览 → 行点击 → CAP-VIS-01/03 结构卡 → CAP-FP-03 最近邻 → MET-06 口径。
依赖：dash、dash_bootstrap_components、molbench.ui.common。
对应：04 §2.6 页面五、§11 F-14 ~ F-15。
"""

from __future__ import annotations

from typing import Any

import dash_bootstrap_components as dbc
from dash import Input, Output, State, dash_table, dcc, html, no_update

from molbench.ui.common import (
    alert,
    banner,
    call_cap,
    card,
    data_table,
    dataset_options,
    empty_hint,
    fmt,
    kv_rows,
    loading,
    pick,
    short_text,
    svg_block,
    user_message,
)
from molbench.ui.theme import THEME, muted_style

COLUMNS = [
    {"name": "行号", "id": "line_no", "type": "numeric"},
    {"name": "SMILES", "id": "smiles"},
    {"name": "状态", "id": "status"},
    {"name": "错误码", "id": "error"},
]


def _table_style() -> dict[str, Any]:
    """DataTable 的统一样式。"""
    return {
        "style_table": {"overflowX": "auto"},
        "style_cell": {
            "fontFamily": THEME["font"],
            "fontSize": THEME["small_size"],
            "padding": "6px 8px",
            "textAlign": "left",
            "maxWidth": "420px",
            "overflow": "hidden",
            "textOverflow": "ellipsis",
        },
        "style_header": {
            "fontWeight": "500",
            "background": "transparent",
            "color": THEME["muted"],
            "border": "none",
            "borderBottom": f"1px solid {THEME['border']}",
            "fontSize": THEME["label_size"],
        },
        "style_data_conditional": [
            {"if": {"row_index": "odd"}, "backgroundColor": "rgba(0,0,0,0.02)"},
            {
                "if": {"filter_query": '{status} = "无效"'},
                "color": THEME["danger"],
            },
        ],
    }


def layout() -> html.Div:
    """页面五根组件。"""
    controls = html.Div(
        [
            html.Div(
                [
                    html.Div(
                        "数据集",
                        style={
                            "fontSize": THEME["small_size"],
                            "fontWeight": "500",
                            "marginBottom": "4px",
                        },
                    ),
                    dcc.Dropdown(
                        id="det-dataset",
                        options=[],
                        value=None,
                        placeholder="选择数据集",
                        clearable=False,
                    ),
                ],
                style={"flex": "1 1 240px", "minWidth": "220px"},
            ),
            html.Div(
                [
                    html.Div(
                        "参考集（最近邻，可选）",
                        style={
                            "fontSize": THEME["small_size"],
                            "fontWeight": "500",
                            "marginBottom": "4px",
                        },
                    ),
                    dcc.Dropdown(
                        id="det-reference",
                        options=[{"label": "（不绑定参考集）", "value": 0}],
                        value=0,
                        clearable=False,
                    ),
                ],
                style={"flex": "1 1 240px", "minWidth": "220px"},
            ),
            html.Div(
                [
                    html.Div(
                        "预览行数",
                        style={
                            "fontSize": THEME["small_size"],
                            "fontWeight": "500",
                            "marginBottom": "4px",
                        },
                    ),
                    dcc.Input(
                        id="det-limit",
                        type="number",
                        value=100,
                        min=1,
                        max=1000,
                        step=1,
                        style={
                            "width": "100px",
                            "padding": "6px 10px",
                            "border": f"1px solid {THEME['border']}",
                            "borderRadius": THEME["radius_sm"],
                        },
                    ),
                ]
            ),
            html.Div(
                dbc.Button(
                    "加载预览",
                    id="det-load",
                    color="primary",
                    n_clicks=0,
                    style={"marginTop": "18px"},
                )
            ),
        ],
        style={
            "display": "flex",
            "gap": "12px",
            "flexWrap": "wrap",
            "alignItems": "flex-start",
        },
    )

    table = dash_table.DataTable(
        id="det-table",
        columns=COLUMNS,
        data=[],
        row_selectable="single",
        selected_rows=[],
        page_size=15,
        sort_action="none",
        **_table_style(),
    )

    return html.Div(
        [
            html.Div(
                [
                    html.H2(
                        "五 明细归因",
                        style={"margin": "0 0 8px", "fontSize": THEME["display_size"], "fontWeight": "500", "letterSpacing": "-0.01em", "lineHeight": "1.1"},
                    ),
                    html.Div(
                        "逐行查看解析结果与无效原因；点击任意一行查看结构、属性与最近邻。",
                        style=muted_style(),
                    ),
                ],
                style={"marginBottom": THEME["gap"]},
            ),
            card("预览参数", controls, note="CAP-IMP-05 生成预览"),
            html.Div(id="det-status", style={"marginBottom": "8px"}),
            card(
                "归因统计",
                loading(html.Div(id="det-summary", children=empty_hint())),
            ),
            card("明细表", loading(html.Div(table)), note="单选一行后下方显示结构卡"),
            card(
                "结构卡与最近邻",
                loading(
                    html.Div(
                        id="det-card",
                        children=empty_hint("在明细表中选择一行后显示。"),
                    )
                ),
                note="CAP-VIS-01 / CAP-VIS-03 / CAP-FP-03 / CAP-MET-06",
            ),
        ]
    )


def _summary_view(rows: list[dict[str, Any]], total: int) -> Any:
    """按错误码统计归因，并给出有效率。"""
    valid = sum(1 for row in rows if row.get("ok"))
    histogram: dict[str, int] = {}
    for row in rows:
        if row.get("ok"):
            continue
        code = str(row.get("error") or "UNKNOWN")
        histogram[code] = histogram.get(code, 0) + 1
    pairs = [
        ("预览行数", fmt(len(rows))),
        ("有效行", fmt(valid)),
        ("无效行", fmt(len(rows) - valid)),
        ("文件总行数", fmt(total)),
        ("预览有效率", fmt(valid / len(rows) if rows else 0.0)),
    ]
    table_rows = [
        [code, fmt(count), fmt(count / len(rows) if rows else 0.0)]
        for code, count in sorted(histogram.items(), key=lambda item: -item[1])
    ]
    return html.Div(
        [
            kv_rows(pairs),
            html.Div(
                "无效归因",
                style={
                    "fontWeight": "500",
                    "margin": "12px 0 6px",
                    "color": THEME["brand"],
                },
            ),
            data_table(
                ["错误码", "行数", "占比"],
                table_rows,
                empty_text="预览范围内全部行有效。",
            ),
        ]
    )


def _detail_view(
    dataset_id: int,
    line_no: int,
    row: dict[str, Any],
    svg_payload: dict[str, Any],
    card_payload: dict[str, Any],
    neighbor: dict[str, Any] | None,
    spec: dict[str, Any] | None,
) -> Any:
    """结构卡：SVG + SMILES + 物化属性 + 最近邻 + 口径说明。"""
    props = card_payload.get("props") or {}
    parts: list[Any] = [
        banner(
            f"数据集 #{dataset_id} · 行号 {line_no} · "
            f"{'有效分子' if row.get('ok') else '无效行（' + str(row.get('error')) + '）'}",
            "info" if row.get("ok") else "warning",
        ),
        html.Div(
            [
                html.Div(
                    svg_block(svg_payload.get("svg") or "", width=280),
                    style={"flex": "0 0 300px"},
                ),
                html.Div(
                    [
                        html.Div(
                            "SMILES",
                            style={
                                "fontWeight": "500",
                                "fontSize": THEME["small_size"],
                                "color": THEME["brand"],
                            },
                        ),
                        html.Div(
                            short_text(
                                svg_payload.get("smiles") or row.get("smiles"), 120
                            ),
                            style={
                                "fontFamily": THEME["mono"],
                                "fontSize": THEME["small_size"],
                                "wordBreak": "break-all",
                                "marginBottom": "10px",
                            },
                        ),
                        data_table(
                            ["属性", "值"],
                            [[key, fmt(value)] for key, value in props.items()],
                            empty_text="该行没有可用物化属性。",
                        ),
                    ],
                    style={"flex": "1 1 240px"},
                ),
            ],
            style={"display": "flex", "gap": "16px", "flexWrap": "wrap"},
        ),
    ]
    if neighbor is not None:
        parts.append(
            html.Div(
                banner(
                    f"参考集最近邻：参考集第 {fmt(neighbor.get('neighbor_index'))} 个分子，"
                    f"Tanimoto = {fmt(neighbor.get('tanimoto'))}。",
                    "success" if not neighbor.get("missing") else "warning",
                ),
                style={"marginTop": "12px"},
            )
        )
    else:
        parts.append(
            html.Div(
                "未绑定参考集，最近邻未计算。",
                style=dict(muted_style(), marginTop="12px"),
            )
        )
    if spec is not None:
        parts.append(
            html.Div(
                [
                    html.Div(
                        "有效率口径（CAP-MET-06）",
                        style={
                            "fontWeight": "500",
                            "margin": "12px 0 6px",
                            "color": THEME["brand"],
                        },
                    ),
                    kv_rows(
                        [
                            ("指标", fmt(spec.get("name_zh"))),
                            ("公式", fmt(spec.get("formula"))),
                            ("分母", fmt(spec.get("denominator"))),
                        ]
                    ),
                ]
            )
        )
    return html.Div(parts)


def register(app: Any, ctx: Any) -> None:
    """注册页面五的三个回调。"""

    @app.callback(
        Output("det-dataset", "options"),
        Output("det-dataset", "value"),
        Output("det-reference", "options"),
        Output("det-reference", "value"),
        Input("app-project", "value"),
        Input("mb-datasets", "data"),
        Input("mb-refresh", "data"),
        State("det-dataset", "value"),
        State("det-reference", "value"),
    )
    def _sync_datasets(
        project: int | None,
        datasets: list[dict[str, Any]] | None,
        _token: int | None,
        current: int | None,
        current_ref: int | None,
    ) -> tuple[Any, Any, Any, Any]:
        options = dataset_options(ctx, project, datasets)
        reference_options = [{"label": "（不绑定参考集）", "value": 0}] + options
        ref_values = [item["value"] for item in reference_options]
        return (
            options,
            pick(options, current),
            reference_options,
            current_ref if current_ref in ref_values else 0,
        )

    @app.callback(
        Output("det-summary", "children"),
        Output("det-status", "children"),
        Output("det-table", "data"),
        Output("det-table", "columns"),
        Input("det-load", "n_clicks"),
        State("det-dataset", "value"),
        State("det-limit", "value"),
        prevent_initial_call=True,
    )
    def _load(
        _clicks: int | None, dataset: int | None, limit: int | None
    ) -> tuple[Any, Any, Any, Any]:
        if not dataset:
            return no_update, alert("请先选择数据集。", "warning"), no_update, no_update
        size = max(1, min(int(limit or 100), 1000))
        try:
            preview = call_cap(
                ctx, "CAP-IMP-05", {"dataset_id": int(dataset), "limit": size}
            )
        except Exception as exc:
            return no_update, alert(user_message(exc)), no_update, no_update
        rows = preview.get("rows", [])
        table_rows = [
            {
                "line_no": int(row.get("line_no") or 0),
                "smiles": short_text(row.get("smiles") or row.get("raw"), 80),
                "status": "有效" if row.get("ok") else "无效",
                "error": row.get("error") or "",
                "_ok": bool(row.get("ok")),
            }
            for row in rows
        ]
        status = banner(
            f"已加载 {fmt(len(table_rows))} 行（文件总行数 "
            f"{fmt(preview.get('total'))}），单选一行查看结构。",
            "success",
        )
        return (
            _summary_view(table_rows, int(preview.get("total") or 0)),
            status,
            (table_rows),
            COLUMNS,
        )

    @app.callback(
        Output("det-card", "children"),
        Input("det-table", "selected_rows"),
        State("det-table", "data"),
        State("det-dataset", "value"),
        State("det-reference", "value"),
    )
    def _row(
        selected: list[int] | None,
        rows: list[dict[str, Any]] | None,
        dataset: int | None,
        reference: int | None,
    ) -> Any:
        if not selected or not rows or not dataset:
            return empty_hint("在明细表中选择一行后显示。")
        index = int(selected[0])
        if index < 0 or index >= len(rows):
            return empty_hint("所选行已失效，请重新加载预览。")
        row = rows[index]
        line_no = int(row.get("line_no") or 0)
        try:
            svg_payload = call_cap(
                ctx, "CAP-VIS-01", {"dataset_id": int(dataset), "line_no": line_no}
            )
            card_payload = call_cap(
                ctx, "CAP-VIS-03", {"dataset_id": int(dataset), "line_no": line_no}
            )
        except Exception as exc:
            return alert(user_message(exc))

        neighbor: dict[str, Any] | None = None
        if reference and row.get("status") == "有效":
            valid_index = (
                sum(1 for item in rows[: index + 1] if item.get("status") == "有效") - 1
            )
            try:
                neighbor = call_cap(
                    ctx,
                    "CAP-FP-03",
                    {
                        "dataset_id": int(dataset),
                        "reference_id": int(reference),
                        "index": max(valid_index, 0),
                    },
                )
            except Exception:  # noqa: BLE001 - 最近邻可选，失败不阻塞结构卡
                neighbor = None

        spec: dict[str, Any] | None = None
        try:
            spec = call_cap(ctx, "CAP-MET-06", {"key": "validity"})
        except Exception:  # noqa: BLE001 - 口径说明为附加信息
            spec = None
        return _detail_view(
            int(dataset), line_no, row, svg_payload, card_payload, neighbor, spec
        )
