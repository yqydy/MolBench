"""引导页：五步上手条 + 一键准备示例数据。

解决"第一次打开不知道先做什么"和"前置条件没满足时点击无反馈"两类问题：
- 步骤条直接显示每一步是否已完成（数据来自真实能力调用，不猜）
- 一键按钮按 项目 → 导入生成集 → 导入参考集 → 计算指标 的顺序跑完，
  每步都写进状态行，失败时给出可读原因
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from dash import Input, Output, State, html, no_update

from molbench.ui.common import alert, call_cap, muted_style, user_message

STEPS = (
    ("① 选项目", "顶栏「新建项目」或选择已有项目"),
    ("② 导入数据", "填文件路径 → 诊断 → 确认导入"),
    ("③ 计算指标", "勾选指标 → 开始计算（生成批次）"),
    ("④ 对比可视", "选 2 个以上批次看雷达与显著性"),
    ("⑤ 生成报告", "导出 HTML / Excel / PNG"),
)


def _samples_dir() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = parent / "data" / "molbench" / "samples"
        if candidate.exists():
            return candidate
    return Path("data/molbench/samples")


def _badge(done: bool, text: str) -> Any:
    """步骤胶囊：完成时蓝边浅蓝底，未完成时灰边白底。"""
    return html.Div(
        [
            html.Span("✓" if done else "·", style={"fontWeight": "500"}),
            html.Span(text),
        ],
        className="mb-step mb-step--done" if done else "mb-step",
    )


def layout() -> Any:
    """引导卡片：默认收起，只露一行标题，点开才展开步骤与一键按钮。"""
    body = html.Div(
        [
            html.Div(
                id="guide-steps",
                children=[_badge(False, s[0]) for s in STEPS],
                style={"marginBottom": "8px"},
            ),
            html.Div(
                " ｜ ".join(f"{s[0]} {s[1]}" for s in STEPS),
                style={**muted_style(), "marginBottom": "16px", "lineHeight": "1.8"},
            ),
            html.Div(
                [
                    html.Button(
                        "一键准备示例数据",
                        id="guide-run",
                        n_clicks=0,
                        className="btn btn-primary",
                    ),
                    html.Span(
                        "（自动建项目、导入 2 个示例文件并算一遍指标）",
                        style={**muted_style(), "marginLeft": "12px"},
                    ),
                ],
                style={"display": "flex", "alignItems": "center", "flexWrap": "wrap",
                       "gap": "8px"},
            ),
            html.Div(id="guide-status", style={"marginTop": "12px"}),
        ]
    )
    return html.Details(
        [
            html.Summary(
                [
                    html.Span("上手引导", className="mb-card__title"),
                    html.Span("GUIDE", className="mb-card__note"),
                    html.Span("展开", className="mb-guide__hint"),
                    html.Span("⌄", className="mb-guide__chevron"),
                ],
                className="mb-guide__summary",
            ),
            body,
        ],
        className="mb-card mb-guide",
        open=False,
    )


def run_bootstrap(ctx: Any, project: int | None) -> tuple[list[str], int]:
    """一键准备：项目 → 导入两个示例文件 → 计算指标。

    抽成普通函数便于直接测试，回调只负责渲染。

    Args:
        ctx: ``AppContext``。
        project: 当前项目 id；None 时自动挑第一个或新建。

    Returns:
        (逐行日志, 生效的项目 id)。

    Raises:
        FileNotFoundError: 示例数据缺失。
        ValueError: 导入后仍找不到生成集。
    """
    lines: list[str] = []
    if project is None:
        projects = call_cap(ctx, "CAP-ARC-02", {}).get("projects", [])
        if projects:
            project = int(projects[0]["project_id"])
            lines.append(f"沿用已有项目「{projects[0]['name']}」#{project}")
        else:
            created = call_cap(ctx, "CAP-ARC-01", {"name": "示例项目"})
            project = int(created["project_id"])
            lines.append(f"新建项目「示例项目」#{project}")

    samples = _samples_dir()
    for filename, role, label in (
        ("model_a_good.txt", "generated", "model_a"),
        ("ref.txt", "reference", "ref"),
    ):
        path = samples / filename
        if not path.exists():
            raise FileNotFoundError(f"缺少示例文件 {filename}")
        result = call_cap(
            ctx,
            "CAP-IMP-04",
            {"project_id": project, "path": str(path), "role": role, "label": label},
        )
        lines.append(
            f"导入 {filename} → 数据集 #{result['dataset_id']}"
            + ("（已存在，复用）" if result.get("duplicate") else "")
        )

    datasets = call_cap(ctx, "CAP-IMP-07", {"project_id": project})["datasets"]
    generated = next((d for d in datasets if d["role"] == "generated"), None)
    reference = next((d for d in datasets if d["role"] == "reference"), None)
    if generated is None:
        raise ValueError("没有可用的生成集")

    run = call_cap(
        ctx,
        "CAP-MET-03",
        {
            "project_id": project,
            "dataset_id": generated["dataset_id"],
            "reference_id": reference["dataset_id"] if reference else None,
            "keys": ["validity", "uniqueness", "novelty", "intdiv1", "qed"],
            "save": True,
            "label": generated["label"],
        },
    )
    lines.append(f"计算指标完成 → 批次 #{run['run_id']}")
    return lines, project


def register(app: Any, ctx: Any) -> None:
    """注册引导回调。"""

    @app.callback(
        Output("guide-steps", "children"),
        Output("guide-status", "children"),
        Output("mb-refresh", "data"),
        Input("guide-run", "n_clicks"),
        State("app-project", "value"),
        State("mb-refresh", "data"),
        prevent_initial_call=True,
    )
    def _one_click(_clicks: int | None, project: int | None, token: int | None) -> tuple:
        try:
            lines, project = run_bootstrap(ctx, project)
        except Exception as exc:  # noqa: BLE001
            return (
                [_badge(False, s[0]) for s in STEPS],
                alert(f"一键准备失败：{user_message(exc)}"),
                no_update,
            )

        steps = _render_steps(ctx, project)
        body = html.Div(
            [
                alert("示例数据已就绪，接下来去「二 指标计算」确认结果。", "success"),
                html.Ul([html.Li(line) for line in lines], style={"margin": "6px 0 0 18px"}),
            ]
        )
        return steps, body, (token or 0) + 1

    @app.callback(
        Output("guide-steps", "children", allow_duplicate=True),
        Input("app-project", "value"),
        Input("mb-refresh", "data"),
        prevent_initial_call=True,
    )
    def _refresh_steps(project: int | None, _token: int | None) -> Any:
        return _render_steps(ctx, project)


def _render_steps(ctx: Any, project: int | None) -> list[Any]:
    done = [project is not None, False, False, False, False]
    if project is not None:
        try:
            datasets = call_cap(ctx, "CAP-IMP-07", {"project_id": int(project)})["datasets"]
            done[1] = len(datasets) > 0
        except Exception:  # noqa: BLE001
            datasets = []
        try:
            runs = call_cap(ctx, "CAP-ARC-04", {"project_id": int(project)})["runs"]
            done[2] = len(runs) > 0
            done[3] = len(runs) >= 2
            done[4] = len(runs) >= 1
        except Exception:  # noqa: BLE001
            pass
    return [
        _badge(flag, text)
        for flag, (text, _hint) in zip(done, STEPS, strict=False)
    ]
