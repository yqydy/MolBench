"""metrics_page.py —— 页面二：指标计算

职责：选数据集/参考集 → CAP-MET-01 列可用指标 → CAP-MET-03 计算并落库 → 表格。
依赖：dash、dash_bootstrap_components、molbench.ui.common。
对应：04 §2.6 页面二、§11 F-05 ~ F-07。
"""

from __future__ import annotations

from typing import Any

import dash_bootstrap_components as dbc
from dash import Input, Output, State, dcc, html, no_update

from molbench.ui.common import (
    alert,
    banner,
    call_cap,
    card,
    data_table,
    dataset_options,
    empty_hint,
    fmt,
    fmt_ci,
    kv_rows,
    loading,
    pick,
    user_message,
)
from molbench.ui.theme import THEME, muted_style

#: 默认勾选的指标（其余可手动追加，避免一上来就全量计算）
DEFAULT_KEYS: tuple[str, ...] = (
    "validity",
    "uniqueness",
    "novelty",
    "intdiv1",
    "qed",
)


def layout() -> html.Div:
    """页面二根组件。"""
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
                        id="met-dataset",
                        options=[],
                        value=None,
                        placeholder="选择数据集",
                        clearable=False,
                    ),
                ],
                style={"flex": "1 1 220px", "minWidth": "220px"},
            ),
            html.Div(
                [
                    html.Div(
                        "参考集（可选）",
                        style={
                            "fontSize": THEME["small_size"],
                            "fontWeight": "600",
                            "marginBottom": "4px",
                        },
                    ),
                    dcc.Dropdown(
                        id="met-reference",
                        options=[{"label": "（不绑定参考集）", "value": 0}],
                        value=0,
                        clearable=False,
                    ),
                ],
                style={"flex": "1 1 220px", "minWidth": "220px"},
            ),
            html.Div(
                [
                    html.Div(
                        "标签",
                        style={
                            "fontSize": THEME["small_size"],
                            "fontWeight": "600",
                            "marginBottom": "4px",
                        },
                    ),
                    dcc.Input(
                        id="met-label",
                        type="text",
                        debounce=True,
                        placeholder="例如 model_a",
                        style={
                            "width": "100%",
                            "padding": "6px 10px",
                            "border": f"1px solid {THEME['border']}",
                            "borderRadius": THEME["radius_sm"],
                        },
                    ),
                ],
                style={"flex": "0 1 180px", "minWidth": "160px"},
            ),
            html.Div(
                dbc.Button(
                    "开始计算",
                    id="met-run",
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
                        "二 指标计算",
                        style={"margin": "0 0 8px", "fontSize": THEME["display_size"], "fontWeight": "600", "letterSpacing": "-0.02em", "lineHeight": "1.1"},
                    ),
                    html.Div(
                        "按可用指标清单勾选后计算；结果自动落库并生成批次号（run_id）。",
                        style=muted_style(),
                    ),
                ],
                style={"marginBottom": THEME["gap"]},
            ),
            card("计算对象与参数", controls, note="CAP-MET-01 / CAP-MET-03"),
            html.Div(id="met-status", style={"marginBottom": "8px"}),
            card(
                "选择指标",
                html.Div(
                    [
                        dcc.Checklist(
                            id="met-keys",
                            options=[],
                            value=[],
                            inline=True,
                            labelStyle={
                                "display": "inline-block",
                                "marginRight": "14px",
                                "marginBottom": "6px",
                                "fontSize": "13px",
                            },
                            inputStyle={"marginRight": "6px"},
                        ),
                        html.Div(
                            "勾选后点右上角「开始计算」；默认已勾选核心指标。",
                            style=muted_style(),
                        ),
                    ]
                ),
                note="勾选项即本次计算的指标集合",
            ),
            card(
                "可用指标",
                loading(html.Div(id="met-available", children=empty_hint())),
                note="不可用项会给出原因，不会中断计算",
            ),
            card(
                "计算结果",
                loading(html.Div(id="met-result", children=empty_hint())),
                note="key / value / 置信区间 / 有效样本 / 备注",
            ),
            card(
                "指标口径",
                html.Div(
                    [
                        dcc.Dropdown(
                            id="met-spec-key",
                            options=[],
                            value=None,
                            placeholder="选择指标查看口径",
                            clearable=False,
                            style={"maxWidth": "320px", "marginBottom": "12px"},
                        ),
                        html.Div(
                            id="met-spec",
                            children=empty_hint("选择指标后显示公式与分母。"),
                        ),
                    ]
                ),
                note="CAP-MET-06",
            ),
        ]
    )


def _result_view(result: dict[str, Any]) -> Any:
    """渲染 CAP-MET-03 的指标结果表。"""
    rows = [
        [
            item.get("key"),
            fmt(item.get("value")),
            fmt_ci(item.get("ci_low"), item.get("ci_high")),
            fmt(item.get("n_eff")),
            item.get("note") or "",
        ]
        for item in result.get("metrics", [])
    ]
    skipped = result.get("skipped") or {}
    parts: list[Any] = [
        kv_rows(
            [
                ("批次 run_id", fmt(result.get("run_id"))),
                ("指标条数", fmt(len(rows))),
                ("跳过指标", fmt(len(skipped))),
            ]
        ),
        data_table(["指标", "值", "置信区间", "有效样本", "备注"], rows),
    ]
    if skipped:
        parts.append(
            html.Div(
                "跳过原因",
                style={
                    "fontWeight": "600",
                    "margin": "12px 0 6px",
                    "color": THEME["brand"],
                },
            )
        )
        parts.append(
            data_table(
                ["指标", "原因"],
                [[key, reason] for key, reason in skipped.items()],
            )
        )
    return html.Div(parts)


def register(app: Any, ctx: Any) -> None:
    """注册页面二的四个回调。"""

    @app.callback(
        Output("met-dataset", "options"),
        Output("met-dataset", "value"),
        Output("met-reference", "options"),
        Output("met-reference", "value"),
        Input("app-project", "value"),
        Input("mb-datasets", "data"),
        Input("mb-refresh", "data"),
        State("met-dataset", "value"),
        State("met-reference", "value"),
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
        Output("met-keys", "options"),
        Output("met-keys", "value"),
        Output("met-available", "children"),
        Output("met-spec-key", "options"),
        Output("met-spec-key", "value"),
        Input("met-dataset", "value"),
        Input("met-reference", "value"),
    )
    def _list_metrics(
        dataset: int | None, reference: int | None
    ) -> tuple[Any, Any, Any, Any, Any]:
        if not dataset:
            return [], [], empty_hint(), [], None
        payload = {
            "dataset_id": int(dataset),
            "reference_id": int(reference) if reference else None,
        }
        try:
            listed = call_cap(ctx, "CAP-MET-01", payload)
        except Exception as exc:
            return [], [], alert(user_message(exc)), [], None

        keys = [item["key"] for item in listed.get("metrics", [])]
        options = [{"label": key, "value": key} for key in keys]
        defaults = [key for key in DEFAULT_KEYS if key in keys] or keys[:5]
        skipped = listed.get("skipped") or {}
        summary = html.Div(
            [
                banner(
                    f"当前数据可用指标 {len(keys)} 项；"
                    f"另有 {len(skipped)} 项因数据或依赖缺失被跳过。",
                    "info" if not skipped else "warning",
                ),
                data_table(
                    ["不可用指标", "原因"],
                    [[key, reason] for key, reason in skipped.items()],
                    empty_text="当前数据支持全部已注册指标。",
                ),
            ]
        )
        return options, defaults, summary, options, keys[0] if keys else None

    @app.callback(
        Output("met-result", "children"),
        Output("met-status", "children"),
        Input("met-run", "n_clicks"),
        State("met-dataset", "value"),
        State("met-reference", "value"),
        State("met-keys", "value"),
        State("met-label", "value"),
        State("app-project", "value"),
        prevent_initial_call=True,
    )
    def _compute(
        _clicks: int | None,
        dataset: int | None,
        reference: int | None,
        keys: list[str] | None,
        label: str | None,
        project: int | None,
    ) -> tuple[Any, Any]:
        if not dataset:
            return alert("请先选择数据集。", "warning"), no_update
        if project is None:
            return alert("请先在顶栏选择项目。", "warning"), no_update
        if not keys:
            return alert("请至少勾选一个指标。", "warning"), no_update
        payload = {
            "project_id": int(project),
            "dataset_id": int(dataset),
            "reference_id": int(reference) if reference else None,
            "keys": list(keys),
            "save": True,
            "label": (label or "").strip() or f"ds-{dataset}",
        }
        try:
            result = call_cap(ctx, "CAP-MET-03", payload)
        except Exception as exc:
            return alert(user_message(exc)), no_update
        status = banner(
            f"计算完成：{fmt(len(result.get('metrics', [])))} 项指标，"
            f"批次 run_id = {fmt(result.get('run_id'))}，"
            f"耗时 {fmt(result.get('_ms'))} ms。",
            "success",
        )
        return _result_view(result), status

    @app.callback(
        Output("met-spec", "children"),
        Input("met-spec-key", "value"),
    )
    def _show_spec(key: str | None) -> Any:
        if not key:
            return empty_hint("选择指标后显示公式与分母。")
        try:
            spec = call_cap(ctx, "CAP-MET-06", {"key": key})
        except Exception as exc:
            return alert(user_message(exc))
        return kv_rows(
            [
                ("指标", fmt(spec.get("name_zh"))),
                ("英文名", fmt(spec.get("name_en"))),
                ("公式", fmt(spec.get("formula"))),
                ("分母", fmt(spec.get("denominator"))),
                (
                    "方向",
                    "越大越好" if spec.get("direction") == "higher" else "越小越好",
                ),
                ("版本", fmt(spec.get("version"))),
                ("依赖", "、".join(spec.get("requires") or []) or "—"),
            ]
        )
