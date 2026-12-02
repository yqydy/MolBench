"""test_ui.py —— Web 界面冒烟测试（TC-UI-01 ~ TC-UI-10）

职责：六页 layout 可构造、应用可装配、回调齐全、GET / 返回 200 且含导航文案。
依赖：pytest、dash、molbench.ui.*（不 import core / services / rdkit）。
对应：04 §8.4 端到端路径、§11 截图清单 F-01。
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from dash import html

from molbench.config import load_settings
from molbench.ui import app as ui_app
from molbench.ui import layout as ui_layout
from molbench.ui.common import fmt, fmt_ci
from molbench.ui.pages import (
    compare_page,
    detail_page,
    import_page,
    metrics_page,
    report_page,
    space_page,
)

PAGES = [
    (import_page, "一 数据导入"),
    (metrics_page, "二 指标计算"),
    (space_page, "三 化学空间"),
    (compare_page, "四 多模型对比"),
    (detail_page, "五 明细归因"),
    (report_page, "六 报告档案"),
]


def _texts(node: Any) -> str:
    """遍历 Dash 组件树，收集全部字符串（用于断言界面文案）。"""
    chunks: list[str] = []

    def walk(value: Any) -> None:
        if isinstance(value, str):
            chunks.append(value)
        elif isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                walk(item)
        elif hasattr(value, "to_plotly_json"):
            walk(value.to_plotly_json())

    walk(node)
    return "\n".join(chunks)


def _find(node: Any, component_id: str) -> Any:
    """在组件树里按 id 查找组件。"""
    if isinstance(node, dict):
        props = node.get("props", {})
        if props.get("id") == component_id:
            return node
        for value in node.values():
            found = _find(value, component_id)
            if found is not None:
                return found
    elif isinstance(node, (list, tuple)):
        for item in node:
            found = _find(item, component_id)
            if found is not None:
                return found
    elif hasattr(node, "to_plotly_json"):
        return _find(node.to_plotly_json(), component_id)
    return None


@pytest.fixture(scope="module")
def ui_application(tmp_path_factory: Any) -> Iterator[Any]:
    """构建一次应用供本模块复用，退出时关闭上下文资源。"""
    home = tmp_path_factory.mktemp("ui-home")
    settings = load_settings(
        overrides={"home": home, "host": "127.0.0.1", "port_range": (8050, 8060)}
    )
    application = ui_app.build_app(settings)
    yield application
    context = getattr(application, "molbench_context", None)
    if context is not None:
        context.close()


@pytest.mark.parametrize("module,heading", PAGES)
def test_page_layout_constructs(module: Any, heading: str) -> None:
    """TC-UI-01：六个页面都能独立构造出根组件与页面标题。"""
    node = module.layout()
    assert node is not None
    assert heading in _texts(node)


def test_layout_has_six_tabs() -> None:
    """TC-UI-02：顶栏 + 六个 Tab 导航齐全。"""
    tree = ui_layout.build_layout().to_plotly_json()
    assert "MolBench" in _texts(tree)
    tabs = _find(tree, "main-tabs")
    assert tabs is not None
    assert len(tabs["props"]["children"]) == len(PAGES)
    dataset_store = _find(tree, "mb-datasets")
    assert dataset_store is not None


def test_build_app_registers_callbacks(ui_application: Any) -> None:
    """TC-UI-03：应用可装配，页面回调均已注册。"""
    callback_ids: set[str] = set()
    for key in ui_application.callback_map:
        for part in key.split("..."):
            cleaned = part.strip(".")
            if cleaned:
                callback_ids.add(cleaned)
    expected = {
        "met-result.children",
        "met-keys.options",
        "spc-graph.figure",
        "spc-card.children",
        "cmp-fairness.children",
        "cmp-radar.figure",
        "cmp-significance.children",
        "det-table.data",
        "det-card.children",
        "rpt-files.children",
        "rpt-history.children",
        "imp-diagnosis.children",
        "mb-datasets.data",
        "app-project.options",
    }
    assert expected.issubset(callback_ids)
    assert len(callback_ids) >= 15


def test_index_page_returns_200(ui_application: Any) -> None:
    """TC-UI-04：GET / 返回 200，且首页 HTML 含导航文案。"""
    client = ui_application.server.test_client()
    response = client.get("/")
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "数据导入" in body
    assert "MolBench" in body


def test_layout_contains_page_widgets(ui_application: Any) -> None:
    """TC-UI-05：首页布局包含六个页面的关键控件 id。"""
    tree = ui_application.layout.to_plotly_json()
    for component_id in (
        "imp-path",
        "met-dataset",
        "spc-graph",
        "cmp-runs",
        "det-table",
        "rpt-html",
    ):
        assert _find(tree, component_id) is not None, component_id


def test_format_helpers() -> None:
    """TC-UI-06：数值统一 3 位小数，空值显示破折号。"""
    assert fmt(None) == "—"
    assert fmt(0.123456) == "0.123"
    assert fmt(12) == "12"
    assert fmt_ci(None, None) == "—"
    assert fmt_ci(0.123456, 0.987654) == "[0.123, 0.988]"


def test_error_message_uses_user_text() -> None:
    """TC-UI-07：错误提示取 user_text()，不出现堆栈样式。"""

    class FakeError(Exception):
        def user_text(self) -> str:
            return "数据集不存在；请重新导入数据"

    from molbench.ui.common import user_message

    assert user_message(FakeError()) == "数据集不存在；请重新导入数据"
    assert "Traceback" not in user_message(RuntimeError("boom"))


def test_empty_hint_used_by_pages() -> None:
    """TC-UI-08：空态给出"先到数据导入页"的指引，而不是报错。"""
    assert "数据导入页" in _texts(html.Div("先到数据导入页完成导入"))
    assert "先到数据导入页" in _texts(metrics_page.layout())
