"""space_page.py —— 页面三：化学空间

职责：CAP-RED-02/01 取坐标 → CAP-RED-03 抽稀 → 散点图 → 点选调 CAP-VIS-03 出结构。
依赖：dash、dash_bootstrap_components、plotly.graph_objects、molbench.ui.common。
对应：04 §2.6 页面三、§11 F-08 ~ F-10。
"""

from __future__ import annotations

from typing import Any

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import Input, Output, State, dcc, html, no_update
from dash import ctx as dash_ctx

from molbench.ui.common import (
    alert,
    banner,
    call_cap,
    card,
    data_table,
    dataset_options,
    empty_hint,
    fmt,
    loading,
    pick,
    svg_block,
    user_message,
)
from molbench.ui.theme import THEME, muted_style, plotly_layout

METHODS: tuple[tuple[str, str], ...] = (
    ("umap", "UMAP（默认，邻域保持）"),
    ("tsne", "t-SNE（局部结构）"),
    ("pca", "PCA（线性，快速）"),
)

MAX_POINTS = 20000


def layout() -> html.Div:
    """页面三根组件。"""
    controls = html.Div(
        [
            html.Div(
                [
                    html.Div(
                        "数据集",
                        style={
                            "fontSize": THEME["small_size"],
                            "fontWeight": "600",
                            "marginBottom": "4px",
                        },
                    ),
                    dcc.Dropdown(
                        id="spc-dataset",
                        options=[],
                        value=None,
                        placeholder="选择数据集",
                        clearable=False,
                    ),
                ],
                style={"flex": "1 1 260px", "minWidth": "240px"},
            ),
            html.Div(
                [
                    html.Div(
                        "降维方法",
                        style={
                            "fontSize": THEME["small_size"],
                            "fontWeight": "600",
                            "marginBottom": "4px",
                        },
                    ),
                    dcc.Dropdown(
                        id="spc-method",
                        options=[
                            {"label": label, "value": value} for value, label in METHODS
                        ],
                        value="umap",
                        clearable=False,
                    ),
                ],
                style={"flex": "1 1 220px", "minWidth": "200px"},
            ),
            html.Div(
                dbc.Button(
                    "生成空间图",
                    id="spc-compute",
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

    return html.Div(
        [
            html.Div(
                [
                    html.H2(
                        "三 化学空间",
                        style={"margin": "0 0 8px", "fontSize": THEME["display_size"], "fontWeight": "600", "letterSpacing": "-0.02em", "lineHeight": "1.1"},
                    ),
                    html.Div(
                        "先读缓存嵌入（CAP-RED-02），未命中再计算（CAP-RED-01）；"
                        "点击或悬停散点查看结构。",
                        style=muted_style(),
                    ),
                ],
                style={"marginBottom": THEME["gap"]},
            ),
            card("投影参数", controls, note="n<50 时能力内部自动降级为 PCA"),
            html.Div(id="spc-status", style={"marginBottom": "8px"}),
            card(
                "空间总览",
                loading(
                    html.Div(
                        dcc.Graph(
                            id="spc-graph",
                            figure=go.Figure(layout=plotly_layout(520)),
                            config={"displaylogo": False},
                        )
                    )
                ),
                note="颜色按分子序号；悬停显示坐标",
            ),
            card(
                "分子结构卡",
                loading(
                    html.Div(
                        id="spc-card",
                        children=empty_hint("点击散点后显示 SMILES 与结构式。"),
                    )
                ),
                note="CAP-VIS-03 悬停卡组装",
            ),
            dcc.Store(id="spc-map", data={}),
            dcc.Store(id="spc-last", data={}),
        ]
    )


def _figure(points: list[list[float]], method: str) -> go.Figure:
    """按坐标画散点；颜色取序号，便于截图时看出分布密度。"""
    if not points:
        figure = go.Figure(layout=plotly_layout(520, title="暂无坐标"))
        figure.add_annotation(
            text="尚未生成投影，请点击“生成空间图”",
            showarrow=False,
            font={"color": THEME["muted"]},
        )
        return figure
    xs = [float(point[0]) for point in points]
    ys = [float(point[1]) for point in points]
    indexes = list(range(len(points)))
    figure = go.Figure(
        go.Scattergl(
            x=xs,
            y=ys,
            mode="markers",
            marker={
                "size": 7,
                "color": indexes,
                "colorscale": "Viridis",
                "showscale": True,
                "colorbar": {"title": "序号", "thickness": 10},
                "line": {"width": 0},
            },
            customdata=indexes,
            hovertemplate="序号 %{customdata}<br>x=%{x:.3f}<br>y=%{y:.3f}<extra></extra>",
            name=method,
        )
    )
    figure.update_layout(
        **plotly_layout(520, title=f"{method} 投影 · {len(points)} 点")
    )
    return figure


def _card_view(dataset_id: int, line_no: int, payload: dict[str, Any]) -> Any:
    """结构卡：SVG + SMILES + 物化属性。"""
    props = payload.get("props") or {}
    smiles = payload.get("smiles")
    return html.Div(
        [
            banner(f"数据集 #{dataset_id} · 行号 {line_no}", "info"),
            html.Div(
                [
                    html.Div(
                        svg_block(payload.get("svg") or "", width=280),
                        style={"flex": "0 0 300px"},
                    ),
                    html.Div(
                        [
                            html.Div(
                                "SMILES",
                                style={
                                    "fontWeight": "600",
                                    "fontSize": THEME["small_size"],
                                    "color": THEME["brand"],
                                },
                            ),
                            html.Div(
                                smiles or "—",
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
    )


def register(app: Any, ctx: Any) -> None:
    """注册页面三的三个回调。"""

    @app.callback(
        Output("spc-dataset", "options"),
        Output("spc-dataset", "value"),
        Input("app-project", "value"),
        Input("mb-datasets", "data"),
        Input("mb-refresh", "data"),
        State("spc-dataset", "value"),
    )
    def _sync_datasets(
        project: int | None,
        datasets: list[dict[str, Any]] | None,
        _token: int | None,
        current: int | None,
    ) -> tuple[Any, Any]:
        options = dataset_options(ctx, project, datasets)
        return options, pick(options, current)

    @app.callback(
        Output("spc-graph", "figure"),
        Output("spc-status", "children"),
        Output("spc-map", "data"),
        Input("spc-compute", "n_clicks"),
        State("spc-dataset", "value"),
        State("spc-method", "value"),
        prevent_initial_call=True,
    )
    def _compute(
        _clicks: int | None, dataset: int | None, method: str | None
    ) -> tuple[Any, Any, Any]:
        if not dataset:
            return no_update, alert("请先选择数据集。", "warning"), no_update
        request = {"dataset_id": int(dataset), "method": method or "umap"}
        try:
            cached = call_cap(ctx, "CAP-RED-02", request)
            if cached.get("coords"):
                coords: list[list[float]] = cached["coords"]
                source = "缓存命中"
            else:
                fresh = call_cap(ctx, "CAP-RED-01", request)
                coords = fresh["coords"]
                source = "首次计算"
            thinned = call_cap(
                ctx, "CAP-RED-03", {"coords": coords, "max_points": MAX_POINTS}
            )
            preview = call_cap(
                ctx, "CAP-IMP-05", {"dataset_id": int(dataset), "limit": 1000}
            )
        except Exception as exc:
            return no_update, alert(user_message(exc)), no_update

        points = thinned.get("points") or []
        line_nos = [
            int(row["line_no"]) for row in preview.get("rows", []) if row.get("ok")
        ]
        figure = _figure(points, str(method or "umap").upper())
        if thinned.get("thinned"):
            size = (
                f"抽稀显示 {fmt(len(points))} / {fmt(thinned.get('total'))} 点"
                f"（{source}）。"
            )
        else:
            size = f"共 {fmt(len(points))} 点（{source}）。"
        status = banner(
            size + f"可定位行号 {fmt(len(line_nos))} 个，点击散点查看结构。",
            "success",
        )
        mapping = {
            "dataset_id": int(dataset),
            "method": str(method or "umap"),
            "line_nos": line_nos,
            "n": len(points),
        }
        return figure, status, mapping

    @app.callback(
        Output("spc-card", "children"),
        Output("spc-last", "data"),
        Input("spc-graph", "clickData"),
        Input("spc-graph", "hoverData"),
        State("spc-map", "data"),
        State("spc-last", "data"),
    )
    def _inspect(
        click_data: dict[str, Any] | None,
        hover_data: dict[str, Any] | None,
        mapping: dict[str, Any] | None,
        last: dict[str, Any] | None,
    ) -> tuple[Any, Any]:
        prop_ids = list(dash_ctx.triggered_prop_ids)
        kind = prop_ids[0] if prop_ids else ""
        point: dict[str, Any] | None = None
        if kind.endswith("clickData") and click_data:
            point = (click_data.get("points") or [None])[0]
        elif kind.endswith("hoverData") and hover_data:
            point = (hover_data.get("points") or [None])[0]
        if not point:
            return no_update, no_update

        dataset_id = int((mapping or {}).get("dataset_id") or 0)
        line_nos: list[int] = list((mapping or {}).get("line_nos") or [])
        if not dataset_id:
            return empty_hint("请先点击“生成空间图”。"), no_update
        index = int(point.get("pointNumber", -1))
        if index < 0 or index >= len(line_nos):
            return (
                empty_hint("该点超出预览映射范围（仅前 1000 个有效行可定位）。"),
                no_update,
            )
        line_no = line_nos[index]
        if kind.endswith("hoverData") and (last or {}).get("line_no") == line_no:
            return no_update, no_update
        try:
            payload = call_cap(
                ctx, "CAP-VIS-03", {"dataset_id": dataset_id, "line_no": line_no}
            )
        except Exception as exc:
            return alert(user_message(exc)), no_update
        return _card_view(dataset_id, line_no, payload), {"line_no": line_no}
