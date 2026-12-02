"""report_page.py —— 页面六：报告档案

职责：CAP-RPT-02/03/04/05 导出、CAP-RPT-01 复现清单、CAP-ARC-04 历史批次。
依赖：dash、dash_bootstrap_components、molbench.ui.common。
对应：04 §2.6 页面六、§11 F-16 ~ F-18。
"""

from __future__ import annotations

from typing import Any

import dash_bootstrap_components as dbc
from dash import Input, Output, State, dcc, html, no_update
from dash import ctx as dash_ctx

from molbench.ui.common import (
    alert,
    banner,
    call_cap,
    card,
    data_table,
    empty_hint,
    fmt,
    loading,
    run_options,
    user_message,
)
from molbench.ui.theme import THEME, input_style, muted_style

DEFAULT_TITLE = "分子生成模型评测报告"


def layout() -> html.Div:
    """页面六根组件。"""
    controls = html.Div(
        [
            html.Div(
                [
                    html.Div(
                        "选择批次（可多选）",
                        style={
                            "fontSize": THEME["small_size"],
                            "fontWeight": "600",
                            "marginBottom": "4px",
                        },
                    ),
                    dcc.Dropdown(
                        id="rpt-runs",
                        options=[],
                        value=[],
                        multi=True,
                        placeholder="选择要写入报告的批次",
                        clearable=False,
                    ),
                ],
                style={"flex": "1 1 360px", "minWidth": "280px"},
            ),
            html.Div(
                [
                    html.Div(
                        "报告标题",
                        style={
                            "fontSize": THEME["small_size"],
                            "fontWeight": "600",
                            "marginBottom": "4px",
                        },
                    ),
                    dcc.Input(
                        id="rpt-title",
                        type="text",
                        value=DEFAULT_TITLE,
                        debounce=True,
                        style=input_style(),
                    ),
                ],
                style={"flex": "1 1 260px", "minWidth": "220px"},
            ),
            html.Div(
                [
                    html.Div(
                        "作者 / 单位",
                        style={
                            "fontSize": THEME["small_size"],
                            "fontWeight": "600",
                            "marginBottom": "4px",
                        },
                    ),
                    dcc.Input(
                        id="rpt-author",
                        type="text",
                        value="",
                        placeholder="作者",
                        debounce=True,
                        style=dict(input_style(), marginBottom="6px"),
                    ),
                    dcc.Input(
                        id="rpt-org",
                        type="text",
                        value="",
                        placeholder="单位",
                        debounce=True,
                        style=input_style(),
                    ),
                ],
                style={"flex": "1 1 200px", "minWidth": "180px"},
            ),
        ],
        style={
            "display": "flex",
            "gap": "12px",
            "flexWrap": "wrap",
            "alignItems": "flex-start",
        },
    )

    buttons = html.Div(
        [
            dbc.Button(
                "生成 HTML",
                id="rpt-html",
                color="primary",
                n_clicks=0,
                style={"marginRight": "8px"},
            ),
            dbc.Button(
                "导出 Excel",
                id="rpt-excel",
                color="secondary",
                n_clicks=0,
                style={"marginRight": "8px"},
            ),
            dbc.Button(
                "导出 PNG",
                id="rpt-png",
                color="secondary",
                n_clicks=0,
                style={"marginRight": "8px"},
            ),
            dbc.Button("打包 ZIP", id="rpt-zip", color="secondary", n_clicks=0),
        ],
        style={"marginTop": "12px"},
    )

    return html.Div(
        [
            html.Div(
                [
                    html.H2(
                        "六 报告档案",
                        style={"margin": "0 0 8px", "fontSize": THEME["display_size"], "fontWeight": "600", "letterSpacing": "-0.02em", "lineHeight": "1.1"},
                    ),
                    html.Div(
                        "HTML 为单文件自包含，断网可打开；Excel 与 PNG 供二次编辑。",
                        style=muted_style(),
                    ),
                ],
                style={"marginBottom": THEME["gap"]},
            ),
            card(
                "报告配置",
                html.Div([controls, buttons]),
                note="CAP-RPT-01 ~ 05",
            ),
            html.Div(id="rpt-status", style={"marginBottom": "8px"}),
            card(
                "导出结果",
                loading(html.Div(id="rpt-files", children=empty_hint("尚未导出。"))),
                note="显示产物路径与大小",
            ),
            card(
                "历史批次",
                loading(html.Div(id="rpt-history", children=empty_hint())),
                note="CAP-ARC-04 查询批次",
            ),
            dcc.Store(id="rpt-artifacts", data=[]),
        ]
    )


def _history_view(listed: dict[str, Any]) -> Any:
    """历史批次表。"""
    rows = [
        [
            fmt(run.get("run_id")),
            fmt(run.get("model_label")),
            fmt(run.get("status")),
            fmt(run.get("dataset_id")),
            fmt(run.get("started_at")),
            fmt(run.get("duration_ms")),
        ]
        for run in listed.get("runs", [])
    ]
    return data_table(
        ["批次", "模型", "状态", "数据集", "开始时间", "耗时(ms)"],
        rows,
        empty_text="本项目还没有批次，先到指标计算页生成。",
    )


def _payload(
    project: int,
    runs: list[int],
    title: str | None,
    author: str | None,
    org: str | None,
) -> dict[str, Any]:
    """拼装 ReportReq 入参。"""
    return {
        "project_id": int(project),
        "run_ids": [int(run_id) for run_id in runs],
        "title": (title or "").strip() or DEFAULT_TITLE,
        "author": (author or "").strip(),
        "org": (org or "").strip(),
    }


def _artifact_view(
    kind: str, result: dict[str, Any], extra: list[Any] | None = None
) -> Any:
    """导出结果占位：路径、大小与附加信息。"""
    parts: list[Any] = [
        banner(f"{kind} 导出成功。", "success"),
        data_table(
            ["产物", "值"],
            [
                ["路径", fmt(result.get("path"))],
                ["大小（字节）", fmt(result.get("size"))],
            ],
        ),
    ]
    if extra:
        parts.extend(extra)
    return html.Div(parts)


def register(app: Any, ctx: Any) -> None:
    """注册页面六的三个回调。"""

    @app.callback(
        Output("rpt-runs", "options"),
        Output("rpt-runs", "value"),
        Input("app-project", "value"),
        Input("main-tabs", "value"),
        State("rpt-runs", "value"),
    )
    def _sync_runs(
        project: int | None, _tab: str | None, current: list[int] | None
    ) -> tuple[Any, Any]:
        options = run_options(ctx, project)
        values = [item["value"] for item in options]
        kept = [value for value in (current or []) if value in values]
        if not kept:
            kept = values[:3]
        return options, kept

    @app.callback(
        Output("rpt-history", "children"),
        Input("app-project", "value"),
        Input("main-tabs", "value"),
    )
    def _history(project: int | None, _tab: str | None) -> Any:
        if project is None:
            return empty_hint("请先在顶栏选择项目。")
        try:
            listed = call_cap(ctx, "CAP-ARC-04", {"project_id": int(project)})
        except Exception as exc:
            return alert(user_message(exc))
        return _history_view(listed)

    @app.callback(
        Output("rpt-files", "children"),
        Output("rpt-status", "children"),
        Output("rpt-artifacts", "data"),
        Input("rpt-html", "n_clicks"),
        Input("rpt-excel", "n_clicks"),
        Input("rpt-png", "n_clicks"),
        Input("rpt-zip", "n_clicks"),
        State("app-project", "value"),
        State("rpt-runs", "value"),
        State("rpt-title", "value"),
        State("rpt-author", "value"),
        State("rpt-org", "value"),
        State("rpt-artifacts", "data"),
        prevent_initial_call=True,
    )
    def _export(
        _html_clicks: int | None,
        _excel_clicks: int | None,
        _png_clicks: int | None,
        _zip_clicks: int | None,
        project: int | None,
        runs: list[int] | None,
        title: str | None,
        author: str | None,
        org: str | None,
        artifacts: list[str] | None,
    ) -> tuple[Any, Any, Any]:
        trigger = dash_ctx.triggered_id
        if project is None:
            return alert("请先在顶栏选择项目。", "warning"), no_update, no_update
        if not runs and trigger != "rpt-zip":
            return alert("请先选择批次。", "warning"), no_update, no_update
        payload = _payload(project, runs or [], title, author, org)

        try:
            if trigger == "rpt-html":
                manifest = call_cap(ctx, "CAP-RPT-01", payload)
                result = call_cap(ctx, "CAP-RPT-02", payload)
                keys = list(manifest.get("manifest") or {})
                extra = [
                    html.Div(
                        "复现清单顶层键：" + "、".join(keys),
                        style=dict(muted_style(), marginTop="8px"),
                    )
                ]
                view = _artifact_view("HTML 报告", result, extra)
                paths = [str(result.get("path"))]
                status = banner(f"HTML 已生成：{fmt(result.get('path'))}", "success")
            elif trigger == "rpt-excel":
                result = call_cap(ctx, "CAP-RPT-03", payload)
                view = _artifact_view("Excel 工作簿", result)
                paths = [str(result.get("path"))]
                status = banner(f"Excel 已导出：{fmt(result.get('path'))}", "success")
            elif trigger == "rpt-png":
                result = call_cap(ctx, "CAP-RPT-04", payload)
                paths = [str(item) for item in result.get("paths") or []]
                view = html.Div(
                    [
                        banner(f"PNG 已导出 {len(paths)} 张。", "success"),
                        data_table(
                            ["图名", "路径"],
                            [[path.rsplit("\\", 1)[-1], path] for path in paths],
                        ),
                    ]
                )
                status = banner("PNG 图表已导出到报告目录 figures/。", "success")
            else:
                existing = [str(item) for item in (artifacts or [])]
                if not existing:
                    return (
                        alert(
                            "还没有可打包的产物，先生成 HTML / Excel / PNG。", "warning"
                        ),
                        no_update,
                        no_update,
                    )
                result = call_cap(
                    ctx,
                    "CAP-RPT-05",
                    {"paths": existing, "name": (title or DEFAULT_TITLE).strip()},
                )
                view = _artifact_view("ZIP 压缩包", result)
                paths = [str(result.get("path"))]
                status = banner(f"ZIP 已生成：{fmt(result.get('path'))}", "success")
        except Exception as exc:
            return alert(user_message(exc)), no_update, no_update

        merged = list(dict.fromkeys(list(artifacts or []) + paths))
        return view, status, merged
