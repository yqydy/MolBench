"""layout.py —— 顶栏与六页导航容器

职责：拼装"软件名 + 项目选择 + 导航"顶栏，挂载六个 Tab 与全局 Store。
依赖：dash、dash_bootstrap_components、molbench.ui.theme、各页面 layout。
对应：04 §2.6 页面映射、§11 F-01（首页与导航）。
"""

from __future__ import annotations

import dash_bootstrap_components as dbc
from dash import dcc, html

from molbench.ui.pages import (
    compare_page,
    detail_page,
    guide,
    import_page,
    metrics_page,
    report_page,
    space_page,
)
from molbench.ui.theme import (
    THEME,
    body_style,
    muted_style,
    page_style,
    topbar_style,
)

APP_TITLE = "MolBench"
SOFTWARE_NAME = "人工智能分子生成模型多维评测与基准对比软件 V1.0"

#: (Tab 值, 导航文案)；顺序即说明书章节顺序
TABS: tuple[tuple[str, str], ...] = (
    ("tab-import", "一 数据导入"),
    ("tab-metrics", "二 指标计算"),
    ("tab-space", "三 化学空间"),
    ("tab-compare", "四 多模型对比"),
    ("tab-detail", "五 明细归因"),
    ("tab-report", "六 报告档案"),
)


def topbar() -> html.Header:
    """顶栏：左侧软件名，中间项目选择，右侧自检与版本。"""
    brand = html.Div(
        [
            html.Div(
                APP_TITLE,
                style={
                    "fontSize": "20px",
                    "fontWeight": "700",
                    "color": THEME["brand"],
                    "letterSpacing": "0.5px",
                    "lineHeight": "1.2",
                },
            ),
            html.Div(SOFTWARE_NAME, style=muted_style()),
        ]
    )

    picker = html.Div(
        [
            html.Span("项目", style=muted_style()),
            dcc.Dropdown(
                id="app-project",
                options=[],
                value=None,
                placeholder="选择项目",
                clearable=False,
                style={"width": "240px"},
            ),
            dcc.Input(
                id="app-new-project",
                type="text",
                placeholder="新项目名称",
                debounce=True,
                style={
                    "width": "150px",
                    "padding": "6px 10px",
                    "border": f"1px solid {THEME['border']}",
                    "borderRadius": THEME["radius_sm"],
                },
            ),
            dbc.Button(
                "新建项目",
                id="app-create-project",
                color="primary",
                size="sm",
                n_clicks=0,
                style={"whiteSpace": "nowrap"},
            ),
            html.Span(id="app-project-status", style=muted_style()),
        ],
        style={
            "display": "flex",
            "alignItems": "center",
            "gap": "8px",
            "flexWrap": "wrap",
        },
    )

    status = html.Div(
        [
            dbc.Badge(
                "环境自检",
                id="app-check",
                color="secondary",
                pill=True,
                style={"marginRight": "10px"},
            ),
            html.Span(id="app-version", style=muted_style()),
        ],
        style={"display": "flex", "alignItems": "center"},
    )

    return html.Header([brand, picker, status], style=topbar_style())


def build_layout() -> html.Div:
    """构建整页布局：顶栏 + 六个 Tab + 全局数据集 Store。"""
    tabs = dcc.Tabs(
        id="main-tabs",
        value=TABS[0][0],
        children=[
            dcc.Tab(
                label=label,
                value=value,
                children=html.Div(_page_layout(value), style={"paddingTop": "12px"}),
            )
            for value, label in TABS
        ],
        colors={
            "border": THEME["border"],
            "primary": THEME["primary"],
            "background": THEME["bg"],
        },
    )

    return html.Div(
        [
            topbar(),
            html.Div(guide.layout(), style={"margin": "0 0 12px"}),
            html.Div(tabs, style=body_style()),
            dcc.Store(id="mb-datasets", storage_type="session", data=[]),
            dcc.Store(id="mb-refresh", data=0),
        ],
        style=page_style(),
    )


def _page_layout(tab_value: str) -> html.Div:
    """按 Tab 值返回对应页面的根组件。"""
    builders = {
        "tab-import": import_page.layout,
        "tab-metrics": metrics_page.layout,
        "tab-space": space_page.layout,
        "tab-compare": compare_page.layout,
        "tab-detail": detail_page.layout,
        "tab-report": report_page.layout,
    }
    return builders[tab_value]()
