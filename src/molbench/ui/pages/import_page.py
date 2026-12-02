"""import_page.py —— 页面一：数据导入与诊断

职责：文件路径 → CAP-IMP-01/03 诊断 → CAP-IMP-04 登记 → CAP-IMP-05 预览。
依赖：dash、dash_bootstrap_components、molbench.ui.common（能力调用封装）。
对应：04 §2.6 页面一、§11 F-02 ~ F-04。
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
    columns,
    data_table,
    empty_hint,
    fmt,
    fmt_pct,
    kv_rows,
    loading,
    short_text,
    user_message,
)
from molbench.ui.theme import THEME, input_style, muted_style

SAMPLE_HINT = (
    "示例：data/molbench/samples/model_a_good.txt（生成集）、"
    "data/molbench/samples/ref.txt（参考集）"
)


def _field(label: str, control: Any) -> html.Div:
    """带小标题的表单行。"""
    return html.Div(
        [
            html.Div(
                label,
                style={
                    "marginBottom": "6px",
                    "fontWeight": "500",
                    "fontSize": THEME["label_size"],
                    "letterSpacing": "0.01em",
                    "color": THEME["muted"],
                },
            ),
            control,
        ],
        style={"marginBottom": "16px"},
    )


def _form_card() -> html.Div:
    """左侧表单卡片：选择文件、路径、列名、角色、标签与两个动作按钮。"""
    body = html.Div(
        [
            html.Div(
                [
                    dcc.Upload(
                        id="imp-upload",
                        children=html.Button(
                            "选择本机文件…",
                            className="btn btn-secondary",
                            type="button",
                        ),
                        multiple=False,
                        max_size=100 * 1024 * 1024,
                        className="mb-upload",
                    ),
                    html.Span(
                        "选完后会自动填入下方路径，也可以直接粘贴本机路径",
                        style=muted_style(),
                    ),
                ],
                style={
                    "display": "flex",
                    "alignItems": "center",
                    "gap": "12px",
                    "marginBottom": "12px",
                    "flexWrap": "wrap",
                },
            ),
            html.Div(id="imp-upload-note", style={"marginBottom": "12px"}),
            _field(
                "文件路径（本机路径）",
                dcc.Input(
                    id="imp-path",
                    type="text",
                    debounce=True,
                    placeholder="data/molbench/samples/model_a_good.txt",
                    style=input_style(),
                ),
            ),
            _field(
                "SMILES 列名（可选）",
                dcc.Input(
                    id="imp-column",
                    type="text",
                    debounce=True,
                    placeholder="留空则自动识别表头",
                    style=input_style(),
                ),
            ),
            _field(
                "数据集角色",
                dcc.Dropdown(
                    id="imp-role",
                    options=[
                        {"label": "生成集（模型产出）", "value": "generated"},
                        {"label": "参考集（训练 / 参考分布）", "value": "reference"},
                    ],
                    value="generated",
                    clearable=False,
                ),
            ),
            _field(
                "标签（可选）",
                dcc.Input(
                    id="imp-label",
                    type="text",
                    debounce=True,
                    placeholder="留空则用文件名",
                    style=input_style(),
                ),
            ),
            html.Div(
                [
                    dbc.Button(
                        "诊断文件",
                        id="imp-diagnose",
                        color="secondary",
                        n_clicks=0,
                        style={"marginRight": "8px"},
                    ),
                    dbc.Button(
                        "确认导入", id="imp-import", color="primary", n_clicks=0
                    ),
                ],
                style={"marginTop": "4px"},
            ),
            html.Div(SAMPLE_HINT, style=dict(muted_style(), marginTop="12px")),
        ]
    )
    return card("导入参数", body, note="支持 .txt / .csv，每行一个 SMILES")


def layout() -> html.Div:
    """页面一根组件。"""
    return html.Div(
        [
            html.Div(
                [
                    html.H2(
                        "一 数据导入",
                        style={"margin": "0 0 8px", "fontSize": THEME["display_size"], "fontWeight": "600", "letterSpacing": "-0.02em", "lineHeight": "1.1"},
                    ),
                    html.Div(
                        "先用诊断确认有效率与无效原因，再登记为数据集供后续页面使用。",
                        style=muted_style(),
                    ),
                ],
                style={"marginBottom": THEME["gap"]},
            ),
            columns(
                _form_card(),
                card(
                    "诊断结果",
                    html.Div(id="imp-status", style={"marginBottom": "8px"}),
                    note="CAP-IMP-01 编码探测 + CAP-IMP-03 诊断统计",
                ),
                widths=("minmax(320px, 5fr)", "minmax(360px, 7fr)"),
            ),
            card(
                "诊断明细",
                loading(html.Div(id="imp-diagnosis", children=empty_hint())),
            ),
            card(
                "导入结果与预览",
                loading(html.Div(id="imp-result", children=empty_hint())),
                note="CAP-IMP-04 登记 + CAP-IMP-05 预览",
            ),
        ]
    )


def _diagnosis_view(out: dict[str, Any]) -> Any:
    """把 CAP-IMP-03 的出参渲染成摘要 + 归因表。"""
    summary = kv_rows(
        [
            ("编码", fmt(out.get("encoding"))),
            ("总行数", fmt(out.get("total"))),
            ("有效分子", fmt(out.get("n_valid"))),
            ("唯一分子", fmt(out.get("n_unique"))),
            ("空行", fmt(out.get("n_blank"))),
            ("有效率", fmt(out.get("validity"))),
            ("唯一率", fmt(out.get("uniqueness"))),
            ("表头跳过", fmt(bool(out.get("header_skipped")))),
            ("慢行（>50ms）", fmt(out.get("slow_lines"))),
            ("SHA256", short_text(out.get("sha256"), 20)),
        ]
    )
    histogram = out.get("error_hist") or {}
    labels = out.get("labels") or {}
    samples = out.get("samples") or {}
    total = out.get("total") or 0
    rows: list[list[Any]] = []
    for code, count in sorted(histogram.items(), key=lambda item: -item[1]):
        first = (samples.get(code) or [""])[0]
        rows.append(
            [
                labels.get(code, code),
                html.Code(str(code), style={"fontSize": "11px"}),
                fmt(count),
                fmt_pct(count / total if total else 0.0),
                short_text(first, 36),
            ]
        )
    attribution = data_table(
        ["归因", "代码", "行数", "占比", "示例"],
        rows,
        empty_text="全部行解析成功，没有归因记录。",
    )
    return html.Div(
        [
            html.Div(summary, style={"marginBottom": "16px"}),
            html.Div(
                "无效归因",
                style={
                    "fontWeight": "600",
                    "marginBottom": "6px",
                    "color": THEME["brand"],
                },
            ),
            attribution,
        ]
    )


def _preview_view(registered: dict[str, Any], preview: dict[str, Any]) -> Any:
    """导入成功后展示 dataset_id、去重标记与前十行预览。"""
    dataset_id = int(registered.get("dataset_id") or 0)
    duplicated = bool(registered.get("duplicate"))
    level = "warning" if duplicated else "success"
    head = (
        f"该文件此前已登记，复用数据集 #{dataset_id}（去重命中）。"
        if duplicated
        else f"已登记数据集 #{dataset_id}，可直接用于指标计算与化学空间。"
    )
    rows = [
        [
            fmt(row.get("line_no")),
            short_text(row.get("smiles") or row.get("raw"), 56),
            "有效" if row.get("ok") else fmt(row.get("error")),
        ]
        for row in preview.get("rows", [])
    ]
    return html.Div(
        [
            banner(head, level),
            kv_rows(
                [
                    ("数据集 ID", fmt(dataset_id)),
                    ("标签", fmt(registered.get("label"))),
                    ("去重命中", fmt(duplicated)),
                    ("预览条数", fmt(len(rows))),
                ]
            ),
            html.Div(
                "前 10 行预览",
                style={
                    "fontWeight": "600",
                    "margin": "12px 0 6px",
                    "color": THEME["brand"],
                },
            ),
            data_table(["行号", "SMILES", "状态"], rows),
        ]
    )


def register(app: Any, ctx: Any) -> None:
    """注册页面一的三个回调（上传、诊断、登记）。"""

    @app.callback(
        Output("imp-path", "value"),
        Output("imp-upload-note", "children"),
        Input("imp-upload", "contents"),
        State("imp-upload", "filename"),
        prevent_initial_call=True,
    )
    def _on_upload(contents: str | None, filename: str | None) -> tuple[Any, Any]:
        """浏览器选中文件后：落到 data 目录，并把路径回填到输入框。"""
        if not contents:
            return no_update, no_update
        try:
            saved = call_cap(
                ctx,
                "CAP-IMP-08",
                {"filename": filename or "upload.txt", "content": contents},
            )
        except Exception as exc:  # noqa: BLE001
            return no_update, alert(user_message(exc))
        size_kb = max(1, int(saved["size"]) // 1024)
        return saved["path"], banner(
            f"已接收 {saved['filename']}（{size_kb} KB），路径已填入，点「诊断文件」继续。",
            "success",
        )

    @app.callback(
        Output("imp-status", "children"),
        Output("imp-diagnosis", "children"),
        Input("imp-diagnose", "n_clicks"),
        State("imp-path", "value"),
        State("imp-column", "value"),
        prevent_initial_call=True,
    )
    def _diagnose(
        _clicks: int | None, path: str | None, column: str | None
    ) -> tuple[Any, Any]:
        if not path or not str(path).strip():
            return alert("请先填写文件路径。", "warning"), no_update
        target = str(path).strip()
        try:
            encode = call_cap(ctx, "CAP-IMP-01", {"path": target})
            payload: dict[str, Any] = {"path": target, "encoding": encode["encoding"]}
            if column:
                payload["column"] = column
            diagnosis = call_cap(ctx, "CAP-IMP-03", payload)
        except Exception as exc:  # MBError 与意外异常统一转用户提示
            return alert(user_message(exc)), no_update
        status = banner(
            f"诊断完成：{fmt(diagnosis.get('n_valid'))} / "
            f"{fmt(diagnosis.get('total'))} 行为有效分子，"
            f"编码 {fmt(diagnosis.get('encoding'))}，"
            f"耗时 {fmt(diagnosis.get('_ms'))} ms。",
            "success",
        )
        return status, _diagnosis_view(diagnosis)

    @app.callback(
        Output("imp-result", "children"),
        Output("mb-datasets", "data"),
        Input("imp-import", "n_clicks"),
        State("imp-path", "value"),
        State("imp-column", "value"),
        State("imp-role", "value"),
        State("imp-label", "value"),
        State("app-project", "value"),
        State("mb-datasets", "data"),
        prevent_initial_call=True,
    )
    def _confirm(
        _clicks: int | None,
        path: str | None,
        column: str | None,
        role: str | None,
        label: str | None,
        project: int | None,
        datasets: list[dict[str, Any]] | None,
    ) -> tuple[Any, Any]:
        if not path or not str(path).strip():
            return alert("请先填写文件路径。", "warning"), no_update
        if project is None:
            return alert("请先在顶栏选择或新建项目。", "warning"), no_update
        target = str(path).strip()
        payload: dict[str, Any] = {
            "path": target,
            "project_id": int(project),
            "role": role or "generated",
            "label": label or "",
        }
        if column:
            payload["column"] = column
        try:
            registered = call_cap(ctx, "CAP-IMP-04", payload)
            preview = call_cap(
                ctx, "CAP-IMP-05", {"dataset_id": registered["dataset_id"], "limit": 10}
            )
        except Exception as exc:
            return alert(user_message(exc)), no_update

        entries = [
            entry
            for entry in (datasets or [])
            if isinstance(entry, dict) and entry.get("id") is not None
        ]
        dataset_id = int(registered.get("dataset_id") or 0)
        new_entry = {
            "id": dataset_id,
            "label": registered.get("label") or target,
            "project_id": int(project),
        }
        entries = [entry for entry in entries if entry.get("id") != dataset_id]
        entries.append(new_entry)
        return _preview_view(registered, preview), entries
