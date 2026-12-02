"""theme.py —— 界面主题：配色、字体、卡片与图表统一样式

职责：集中定义 ``THEME`` 常量与样式工厂，页面里不出现颜色字面量。
依赖：仅标准库 typing；不 import dash / core / services。
对应：04 §5.3 交互规范、§11 截图清单（统一 1440×900 视觉基线）。
"""

from __future__ import annotations

from typing import Any

THEME: dict[str, Any] = {
    # 主色取深蓝，避免与分子结构图的黑色键线冲突
    "brand": "#16324F",
    "primary": "#2C5F8A",
    "primary_soft": "#E8F0F7",
    "accent": "#D97757",
    "bg": "#F4F6F9",
    "surface": "#FFFFFF",
    "text": "#1F2933",
    "muted": "#6B7280",
    "border": "#DCE3EC",
    "grid": "#E5EAF1",
    "success": "#2E7D32",
    "success_soft": "#E8F5E9",
    "warning": "#B26A00",
    "warning_soft": "#FFF4E0",
    "danger": "#C0392B",
    "danger_soft": "#FDECEA",
    "radius": "10px",
    "radius_sm": "6px",
    "shadow": "0 1px 2px rgba(16,24,40,0.06), 0 1px 3px rgba(16,24,40,0.10)",
    "font": '"Microsoft YaHei", "Segoe UI", "Helvetica Neue", Arial, sans-serif',
    "mono": 'Consolas, "Courier New", monospace',
    "gap": "16px",
    "font_size": "14px",
    "small_size": "12px",
    "title_size": "18px",
    "header_height": "64px",
}

#: 多序列图表配色（雷达图 / 多模型柱状），顺序固定以便截图可复现
CATEGORICAL: tuple[str, ...] = (
    "#2C5F8A",
    "#D97757",
    "#4E9F6B",
    "#8E6FB0",
    "#C9A227",
    "#4C9DB8",
    "#8C8C8C",
)


def page_style() -> dict[str, str]:
    """整页容器样式：浅灰底、全局字体。"""
    return {
        "minHeight": "100vh",
        "background": THEME["bg"],
        "fontFamily": THEME["font"],
        "fontSize": THEME["font_size"],
        "color": THEME["text"],
        "paddingBottom": "40px",
    }


def topbar_style() -> dict[str, str]:
    """顶栏样式：白底、下边框、两端对齐。"""
    return {
        "display": "flex",
        "alignItems": "center",
        "justifyContent": "space-between",
        "gap": THEME["gap"],
        "padding": "10px 24px",
        "minHeight": THEME["header_height"],
        "background": THEME["surface"],
        "borderBottom": f"1px solid {THEME['border']}",
        "boxShadow": THEME["shadow"],
        "flexWrap": "wrap",
    }


def body_style() -> dict[str, str]:
    """内容区样式：最大宽度 1440，居中留白。"""
    return {
        "maxWidth": "1440px",
        "margin": "0 auto",
        "padding": "16px 24px 0",
    }


def card_style() -> dict[str, str]:
    """卡片容器样式。"""
    return {
        "background": THEME["surface"],
        "border": f"1px solid {THEME['border']}",
        "borderRadius": THEME["radius"],
        "boxShadow": THEME["shadow"],
        "marginBottom": THEME["gap"],
        "overflow": "hidden",
    }


def card_header_style() -> dict[str, str]:
    """卡片标题栏样式。"""
    return {
        "padding": "10px 16px",
        "background": THEME["primary_soft"],
        "borderBottom": f"1px solid {THEME['border']}",
        "fontWeight": "600",
        "color": THEME["brand"],
        "fontSize": THEME["font_size"],
    }


def card_body_style() -> dict[str, str]:
    """卡片正文样式。"""
    return {"padding": THEME["gap"]}


def muted_style() -> dict[str, str]:
    """次要说明文字样式。"""
    return {
        "color": THEME["muted"],
        "fontSize": THEME["small_size"],
        "lineHeight": "1.6",
    }


def table_style() -> dict[str, str]:
    """表格样式：紧凑、斑马纹由行内样式补充。"""
    return {
        "width": "100%",
        "borderCollapse": "collapse",
        "fontSize": THEME["small_size"],
    }


def th_style() -> dict[str, str]:
    """表头单元格样式。"""
    return {
        "textAlign": "left",
        "padding": "6px 8px",
        "borderBottom": f"1px solid {THEME['border']}",
        "background": "#F0F4F9",
        "color": THEME["brand"],
        "fontWeight": "600",
        "whiteSpace": "nowrap",
    }


def td_style() -> dict[str, str]:
    """数据单元格样式。"""
    return {
        "padding": "6px 8px",
        "borderBottom": f"1px solid {THEME['grid']}",
        "verticalAlign": "top",
        "fontVariantNumeric": "tabular-nums",
    }


def input_style() -> dict[str, str]:
    """输入控件统一样式。"""
    return {
        "width": "100%",
        "padding": "6px 10px",
        "border": f"1px solid {THEME['border']}",
        "borderRadius": THEME["radius_sm"],
        "fontSize": THEME["font_size"],
    }


def banner_style(level: str = "info") -> dict[str, str]:
    """横幅样式；level 取 info / success / warning / danger。"""
    background = {
        "success": THEME["success_soft"],
        "warning": THEME["warning_soft"],
        "danger": THEME["danger_soft"],
    }.get(level, THEME["primary_soft"])
    color = {
        "success": THEME["success"],
        "warning": THEME["warning"],
        "danger": THEME["danger"],
    }.get(level, THEME["brand"])
    return {
        "background": background,
        "color": color,
        "border": f"1px solid {color}33",
        "borderRadius": THEME["radius_sm"],
        "padding": "10px 14px",
        "marginBottom": "12px",
        "fontSize": THEME["small_size"],
        "lineHeight": "1.6",
    }


def plotly_layout(height: int = 420, title: str = "") -> dict[str, Any]:
    """Plotly 图的统一 layout 片段（字体、留白、网格）。"""
    return {
        "height": height,
        "title": {"text": title, "font": {"size": 14, "color": THEME["text"]}},
        "margin": {"l": 56, "r": 24, "t": 40 if title else 16, "b": 44},
        "paper_bgcolor": THEME["surface"],
        "plot_bgcolor": THEME["surface"],
        "font": {"family": THEME["font"], "size": 12, "color": THEME["text"]},
        "xaxis": {
            "gridcolor": THEME["grid"],
            "zerolinecolor": THEME["border"],
            "title": {"font": {"size": 12}},
        },
        "yaxis": {
            "gridcolor": THEME["grid"],
            "zerolinecolor": THEME["border"],
            "title": {"font": {"size": 12}},
        },
        "legend": {"orientation": "h", "y": -0.18, "font": {"size": 11}},
        "hoverlabel": {"font": {"family": THEME["font"], "size": 12}},
    }
