"""app.py —— Dash 应用装配：主题、六页 Tab、回调注册

职责：``build_app(settings)`` 构建 AppContext，装配六个 Tab 并挂载全部回调。
依赖：dash、dash_bootstrap_components、molbench.context、molbench.ui.*。
对应：04 §2.6 页面映射、§5.3 交互规范、§11 F-01（首页与导航）。
"""

from __future__ import annotations

from typing import Any

import dash
from dash import Input, Output, State, no_update

from molbench import __version__
from molbench.config import AppSettings
from molbench.context import AppContext
from molbench.ui import layout as ui_layout
from molbench.ui.common import call_cap, user_message
from molbench.ui.pages import (
    compare_page,
    detail_page,
    guide,
    import_page,
    metrics_page,
    report_page,
    space_page,
)

_INDEX = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
{%metas%}
<title>{%title%}</title>
{%favicon%}
{%css%}
<style>
  html, body { margin: 0; padding: 0; background: #F4F6F9; }
  body { font-family: "Microsoft YaHei", "Segoe UI", Arial, sans-serif;
         color: #1F2933; }
  .btn { border: 1px solid transparent; border-radius: 6px; padding: 6px 14px;
         font-size: 14px; font-family: inherit; cursor: pointer; }
  .btn-primary { background: #2C5F8A; border-color: #2C5F8A; color: #FFFFFF; }
  .btn-primary:hover { background: #255074; }
  .btn-secondary { background: #FFFFFF; border-color: #B9C6D6;
                   color: #2C5F8A; }
  .btn-secondary:hover { background: #E8F0F7; }
  .btn-sm { padding: 4px 10px; font-size: 12px; }
  .badge { display: inline-block; padding: 2px 10px; border-radius: 10px;
           font-size: 12px; font-weight: 600; }
  .badge-secondary { background: #E5E7EB; color: #374151; }
  .badge-success { background: #E8F5E9; color: #2E7D32; }
  .badge-warning { background: #FFF4E0; color: #B26A00; }
  .badge-danger { background: #FDECEA; color: #C0392B; }
  table { border-spacing: 0; }
  ::-webkit-scrollbar { height: 10px; width: 10px; }
  ::-webkit-scrollbar-thumb { background: #C9D3DF; border-radius: 5px; }
  .dash-spreadsheet-inner td { font-family: inherit; }
</style>
</head>
<body>
<noscript>
  <div style="padding:16px;font-family:sans-serif">
    MolBench 需要启用 JavaScript。导航：一 数据导入 / 二 指标计算 /
    三 化学空间 / 四 多模型对比 / 五 明细归因 / 六 报告档案。
  </div>
</noscript>
{%app_entry%}
<footer>
{%config%}
{%scripts%}
{%renderer%}
</footer>
</body>
</html>
"""


def build_app(settings: AppSettings) -> dash.Dash:
    """构建 Dash 应用：装配 AppContext、布局与全部回调。

    Args:
        settings: 应用配置（home、端口、指纹与指标参数等）。

    Returns:
        可直接 ``run()`` 的 ``dash.Dash`` 实例；``molbench_context`` 属性
        保留 ``AppContext``，供测试或启动器在退出时关闭资源。
    """
    context = AppContext.build(settings)
    # 全离线：不引用任何 CDN 样式，按钮/表格/徽标由 index_string 内嵌 CSS 提供
    app = dash.Dash(
        __name__,
        external_stylesheets=[],
        suppress_callback_exceptions=True,
        title=f"MolBench {__version__} · 分子生成模型多维评测",
        update_title=None,
        meta_tags=[
            {"name": "viewport", "content": "width=device-width, initial-scale=1"}
        ],
    )
    app.index_string = _INDEX
    app.layout = ui_layout.build_layout()
    app.molbench_context = context
    register_callbacks(app, context)
    return app


def register_callbacks(app: dash.Dash, ctx: AppContext) -> None:
    """注册顶栏回调与六个页面的回调。

    Args:
        app: Dash 应用实例。
        ctx: 已装配的 ``AppContext``；页面只通过它调用能力。
    """
    _register_projects(app, ctx)
    _register_status(app, ctx)
    for module in (
        guide,
        import_page,
        metrics_page,
        space_page,
        compare_page,
        detail_page,
        report_page,
    ):
        module.register(app, ctx)


def _register_projects(app: dash.Dash, ctx: AppContext) -> None:
    """顶栏项目选择：CAP-ARC-02 列项目、CAP-ARC-01 建项目。"""
    cache: dict[str, Any] = {}

    @app.callback(
        Output("app-project", "options"),
        Output("app-project", "value"),
        Output("app-project-status", "children"),
        Output("app-new-project", "value"),
        Input("app-create-project", "n_clicks"),
        Input("mb-refresh", "data"),
        State("app-new-project", "value"),
        State("app-project", "value"),
    )
    def _sync_projects(
        clicks: int | None,
        _token: int | None,
        new_name: str | None,
        current: int | None,
    ) -> tuple[Any, Any, Any, Any]:
        message = ""
        if clicks:
            name = (new_name or "").strip()
            if not name:
                message = "请输入项目名称"
            else:
                try:
                    created = call_cap(
                        ctx, "CAP-ARC-01", {"name": name, "description": ""}
                    )
                    current = int(created["project_id"])
                    message = f"已新建项目「{name}」（#{current}）"
                    cache.clear()
                except Exception as exc:  # MBError → 用户文案
                    message = user_message(exc)
        try:
            listed = call_cap(ctx, "CAP-ARC-02", {})
        except Exception as exc:
            return [], None, user_message(exc), no_update
        options = [
            {
                "label": f"{item.get('name')}（#{item.get('project_id')}）",
                "value": int(item.get("project_id") or 0),
            }
            for item in listed.get("projects", [])
        ]
        values = [item["value"] for item in options]
        if current not in values:
            current = values[0] if values else None
        return options, current, message, ""


def _register_status(app: dash.Dash, ctx: AppContext) -> None:
    """顶栏状态：CAP-SYS-03 版本信息 + CAP-SYS-01 环境自检（只跑一次）。"""
    cache: dict[str, Any] = {}

    @app.callback(
        Output("app-version", "children"),
        Output("app-check", "children"),
        Output("app-check", "color"),
        Input("main-tabs", "value"),
    )
    def _status(_tab: str | None) -> tuple[Any, Any, Any]:
        if not cache:
            try:
                cache["version"] = call_cap(ctx, "CAP-SYS-03", {})
                cache["check"] = call_cap(ctx, "CAP-SYS-01", {})
            except Exception as exc:
                return user_message(exc), "环境未知", "secondary"
        version = cache["version"]
        check = cache["check"]
        text = (
            f"v{version.get('app')} · 能力 {version.get('capabilities')} 项 · "
            f"schema {version.get('schema_version')} · "
            f"Python {version.get('python')}"
        )
        if check.get("ok"):
            return text, "环境自检通过", "success"
        warnings = check.get("warnings") or ["存在未通过项"]
        return text, f"自检警告：{warnings[0]}", "warning"
