"""theme.py —— Apple 风格设计令牌与样式工厂

严格遵循 design.md：苹果灰画布 + 白卡片、唯一系统蓝、48px 毛玻璃导航、
卡片 24px / 按钮全圆角 / 输入 12px、500ms 缓入缓出。

职责：集中定义 ``THEME`` 与样式工厂；页面里不出现颜色字面量（除 CSS 文件）。
依赖：仅标准库 typing；不 import dash / core / services。
对应：design.md「Colors / Typography / Spacing & Layout / Components」。
"""

from __future__ import annotations

from typing import Any

#: Apple 风格令牌。键名与历史版本保持兼容，只换值，页面无需改动。
THEME: dict[str, Any] = {
    # ---- 颜色：一支系统蓝 + 灰阶，禁用第二强调色
    "brand": "#1d1d1f",           # 标题用近黑，代替原来的深蓝
    "primary": "#0071e3",         # 唯一强调色
    "primary_hover": "#0077ed",
    "primary_soft": "rgba(0,113,227,0.08)",
    "accent": "#0071e3",          # 原橙色强调并入系统蓝
    "bg": "#f5f5f7",              # 画布 Apple Grey
    "surface": "#ffffff",         # 卡片 Card White
    "black": "#000000",
    "text": "#1d1d1f",
    "muted": "#86868b",
    "border": "rgba(0,0,0,0.08)",
    "grid": "rgba(0,0,0,0.06)",
    "success": "#34c759",
    "success_soft": "rgba(52,199,89,0.12)",
    "warning": "#1d1d1f",         # 不引入第三色：警示用近黑字 + 灰底
    "warning_soft": "#f5f5f7",
    "danger": "#ff3b30",
    "danger_soft": "rgba(255,59,48,0.10)",
    # ---- 圆角：只允许三档（卡片 24 / 输入 12 / 全圆角 999）
    "radius": "24px",
    "radius_sm": "12px",
    "radius_pill": "999px",
    "radius_media": "18px",
    # ---- 间距：8 的倍数
    "s8": "8px",
    "s16": "16px",
    "s24": "24px",
    "s32": "32px",
    "s48": "48px",
    "s64": "64px",
    "card_padding": "32px",
    "page_max": "1080px",
    "gap": "24px",
    # ---- 字体
    "font": (
        '-apple-system, BlinkMacSystemFont, "SF Pro Display", "Segoe UI", '
        '"Microsoft YaHei", system-ui, sans-serif'
    ),
    "mono": 'ui-monospace, SFMono-Regular, Consolas, "Courier New", monospace',
    "font_size": "17px",
    "small_size": "14px",
    "label_size": "12px",
    "title_size": "24px",
    "display_size": "40px",
    # ---- 阴影与动效：轻阴影、500ms 缓入缓出
    "shadow": "0 4px 12px rgba(0,0,0,0.04)",
    "shadow_hover": "0 20px 40px rgba(0,0,0,0.08)",
    "shadow_btn": "0 4px 14px rgba(0,113,227,0.30)",
    "ease": "cubic-bezier(0.25, 0.1, 0.25, 1)",
    "dur": "500ms",
    "header_height": "48px",
}

#: 多序列图表配色：系统蓝优先，其余走灰阶，保证"一屏一处强调色"
CATEGORICAL: tuple[str, ...] = (
    "#0071e3",
    "#1d1d1f",
    "#86868b",
    "#34c759",
    "#5ac8fa",
    "#b0b0b5",
    "#48484a",
)


def page_style() -> dict[str, str]:
    """整页容器：Apple 灰画布 + 系统字体栈。"""
    return {
        "minHeight": "100vh",
        "background": THEME["bg"],
        "fontFamily": THEME["font"],
        "fontSize": THEME["font_size"],
        "color": THEME["text"],
        "lineHeight": "1.55",
        "WebkitFontSmoothing": "antialiased",
        "paddingBottom": THEME["s64"],
    }


def topbar_style() -> dict[str, str]:
    """顶部导航：48px 高、白 80% 透明、毛玻璃、底部发丝线。"""
    return {
        "display": "flex",
        "alignItems": "center",
        "justifyContent": "space-between",
        "gap": THEME["s16"],
        "padding": "0 24px",
        "height": THEME["header_height"],
        "background": "rgba(255,255,255,0.80)",
        "backdropFilter": "saturate(180%) blur(20px)",
        "WebkitBackdropFilter": "saturate(180%) blur(20px)",
        "borderBottom": "1px solid rgba(0,0,0,0.08)",
        "position": "sticky",
        "top": "0",
        "zIndex": "100",
        "flexWrap": "nowrap",
    }


def body_style() -> dict[str, str]:
    """内容区：最大 1080，左右 24 留白。"""
    return {
        "maxWidth": THEME["page_max"],
        "margin": "0 auto",
        "padding": "32px 24px 0",
    }


def card_style() -> dict[str, str]:
    """卡片容器：白底、24px 圆角、32px 内边距、极轻阴影。"""
    return {
        "background": THEME["surface"],
        "border": "none",
        "borderRadius": THEME["radius"],
        "boxShadow": THEME["shadow"],
        "padding": THEME["card_padding"],
        "marginBottom": THEME["gap"],
        "transition": f"transform {THEME['dur']} {THEME['ease']}, "
        f"box-shadow {THEME['dur']} {THEME['ease']}",
    }


def card_header_style() -> dict[str, str]:
    """卡片标题：24px/600、紧字距，无底色。"""
    return {
        "padding": "0",
        "marginBottom": THEME["s8"],
        "background": "transparent",
        "borderBottom": "none",
        "fontWeight": "600",
        "color": THEME["text"],
        "fontSize": THEME["title_size"],
        "letterSpacing": "-0.015em",
        "lineHeight": "1.15",
    }


def card_body_style() -> dict[str, str]:
    """卡片正文：无额外内边距（由卡片统一给 32px）。"""
    return {"padding": "0"}


def muted_style() -> dict[str, str]:
    """次要说明文字：14px、苹果灰字。"""
    return {
        "color": THEME["muted"],
        "fontSize": THEME["small_size"],
        "lineHeight": "1.5",
    }


def table_style() -> dict[str, str]:
    """表格：14px，行高宽松，无竖线。"""
    return {
        "width": "100%",
        "borderCollapse": "collapse",
        "fontSize": THEME["small_size"],
        "fontVariantNumeric": "tabular-nums",
    }


def th_style() -> dict[str, str]:
    """表头：12px 大写标签、字距 0.01em。"""
    return {
        "textAlign": "left",
        "padding": "10px 12px",
        "borderBottom": f"1px solid {THEME['border']}",
        "background": "transparent",
        "color": THEME["muted"],
        "fontWeight": "500",
        "fontSize": THEME["label_size"],
        "letterSpacing": "0.01em",
        "whiteSpace": "nowrap",
    }


def td_style() -> dict[str, str]:
    """数据单元格：发丝分隔线。"""
    return {
        "padding": "12px",
        "borderBottom": f"1px solid {THEME['grid']}",
        "verticalAlign": "top",
        "color": THEME["text"],
    }


def input_style() -> dict[str, str]:
    """输入控件：苹果灰底、12px 圆角、无描边、17px 字。"""
    return {
        "width": "100%",
        "padding": "12px 16px",
        "border": "none",
        "borderRadius": THEME["radius_sm"],
        "background": THEME["bg"],
        "fontSize": THEME["font_size"],
        "color": THEME["text"],
        "outline": "none",
    }


def banner_style(level: str = "info") -> dict[str, str]:
    """横幅：极浅底 + 单色文字，不用重描边。"""
    background = {
        "success": THEME["success_soft"],
        "warning": THEME["warning_soft"],
        "danger": THEME["danger_soft"],
    }.get(level, THEME["primary_soft"])
    color = {
        "success": "#1d7a3a",
        "warning": THEME["text"],
        "danger": THEME["danger"],
    }.get(level, THEME["primary"])
    return {
        "background": background,
        "color": color,
        "border": "none",
        "borderRadius": THEME["radius_sm"],
        "padding": "14px 18px",
        "marginBottom": THEME["s16"],
        "fontSize": THEME["small_size"],
        "lineHeight": "1.5",
    }


def plotly_layout(height: int = 420, title: str = "") -> dict[str, Any]:
    """Plotly 图：白底、极浅网格、系统字体。"""
    return {
        "height": height,
        "title": {
            "text": title,
            "font": {"size": 17, "color": THEME["text"], "family": THEME["font"]},
            "x": 0,
            "xanchor": "left",
        },
        "margin": {"l": 56, "r": 24, "t": 48 if title else 20, "b": 44},
        "paper_bgcolor": "rgba(0,0,0,0)",
        "plot_bgcolor": "rgba(0,0,0,0)",
        "font": {"family": THEME["font"], "size": 12, "color": THEME["muted"]},
        "xaxis": {
            "gridcolor": THEME["grid"],
            "zeroline": False,
            "linecolor": THEME["grid"],
            "title": {"font": {"size": 12, "color": THEME["muted"]}},
        },
        "yaxis": {
            "gridcolor": THEME["grid"],
            "zeroline": False,
            "linecolor": THEME["grid"],
            "title": {"font": {"size": 12, "color": THEME["muted"]}},
        },
        "legend": {"orientation": "h", "y": -0.18, "font": {"size": 11}},
        "hoverlabel": {"font": {"family": THEME["font"], "size": 12}},
    }
