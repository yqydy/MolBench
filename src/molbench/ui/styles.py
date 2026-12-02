"""styles.py —— 全局 CSS（Apple 风格）

Dash 的内联样式表达不了 :hover / :focus / transition，因此把动效与状态
集中在这里，组件只负责挂 class。令牌与 theme.py 保持一致。

对应：design.md「Components」「Do's and Don'ts」。
"""

from __future__ import annotations

from molbench.ui.theme import THEME

GLOBAL_CSS = f"""
:root {{
  --mb-black: {THEME["black"]};
  --mb-grey: {THEME["bg"]};
  --mb-white: {THEME["surface"]};
  --mb-blue: {THEME["primary"]};
  --mb-blue-hover: {THEME["primary_hover"]};
  --mb-text: {THEME["text"]};
  --mb-muted: {THEME["muted"]};
  --mb-green: {THEME["success"]};
  --mb-red: {THEME["danger"]};
  --mb-radius-card: {THEME["radius"]};
  --mb-radius-input: {THEME["radius_sm"]};
  --mb-radius-pill: {THEME["radius_pill"]};
  --mb-shadow-card: {THEME["shadow"]};
  --mb-shadow-hover: {THEME["shadow_hover"]};
  --mb-shadow-btn: {THEME["shadow_btn"]};
  --mb-ease: {THEME["ease"]};
  --mb-dur: {THEME["dur"]};
}}

* {{ box-sizing: border-box; }}

html, body {{
  margin: 0;
  padding: 0;
  background: var(--mb-grey);
  color: var(--mb-text);
  font-family: {THEME["font"]};
  font-size: 17px;
  line-height: 1.55;
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
  text-rendering: optimizeLegibility;
}}

::selection {{ background: rgba(0,113,227,0.18); }}

/* ---------- 导航：48px 毛玻璃 ---------- */
.mb-nav {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  height: 48px;
  padding: 0 24px;
  background: rgba(255,255,255,0.80);
  backdrop-filter: saturate(180%) blur(20px);
  -webkit-backdrop-filter: saturate(180%) blur(20px);
  border-bottom: 1px solid rgba(0,0,0,0.08);
  position: sticky;
  top: 0;
  z-index: 100;
}}

.mb-brand__title {{
  font-size: 17px;
  font-weight: 600;
  letter-spacing: -0.015em;
  color: var(--mb-text);
  line-height: 1.2;
}}

.mb-brand__sub {{
  font-size: 12px;
  color: var(--mb-muted);
  letter-spacing: 0.01em;
}}

/* ---------- 内容容器：1080 ---------- */
.mb-shell {{
  max-width: {THEME["page_max"]};
  margin: 0 auto;
  padding: 32px 24px 0;
}}

/* ---------- 卡片 ---------- */
.mb-card {{
  position: relative;
  z-index: 0;
  background: var(--mb-white);
  border-radius: var(--mb-radius-card);
  padding: {THEME["card_padding"]};
  margin-bottom: 24px;
  box-shadow: var(--mb-shadow-card);
  transition: transform var(--mb-dur) var(--mb-ease),
              box-shadow var(--mb-dur) var(--mb-ease);
}}

/* 悬停时抬升，但要盖住后面的兄弟卡片，否则下拉菜单会被下一张卡覆盖 */
.mb-card:hover {{
  transform: translateY(-4px);
  box-shadow: var(--mb-shadow-hover);
  z-index: 10;
}}

/* 卡片内有控件聚焦（下拉展开/输入中）时优先级最高，保证弹层在上 */
.mb-card:focus-within {{
  z-index: 20;
}}

/* 兜底：部分浏览器点击后焦点不在卡片内，用 :has 直接看下拉是否展开 */
.mb-card:has(.Select.is-open) {{
  z-index: 30;
}}

.mb-card__title {{
  font-size: 24px;
  font-weight: 600;
  letter-spacing: -0.015em;
  line-height: 1.15;
  color: var(--mb-text);
  margin: 0 0 8px;
}}

.mb-card__note {{
  font-size: 12px;
  font-weight: 400;
  letter-spacing: 0.01em;
  color: var(--mb-muted);
  margin-left: 8px;
}}

.mb-card__body {{ padding: 0; }}

/* ---------- 按钮：全圆角、系统蓝、悬浮上移 ---------- */
.btn {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  height: 44px;
  padding: 12px 24px;
  border: 1px solid transparent;
  border-radius: var(--mb-radius-pill);
  font-family: inherit;
  font-size: 17px;
  font-weight: 500;
  line-height: 1;
  cursor: pointer;
  text-decoration: none;
  transition: transform var(--mb-dur) var(--mb-ease),
              box-shadow var(--mb-dur) var(--mb-ease),
              background-color var(--mb-dur) var(--mb-ease),
              color var(--mb-dur) var(--mb-ease);
}}

.btn-primary {{
  background: var(--mb-blue);
  color: #ffffff;
  box-shadow: var(--mb-shadow-btn);
}}

.btn-primary:hover {{
  background: var(--mb-blue-hover);
  transform: translateY(-2px);
  box-shadow: 0 6px 20px rgba(0,113,227,0.40);
}}

.btn-primary:active {{ transform: scale(0.96); }}

.btn-secondary {{
  background: var(--mb-white);
  color: var(--mb-blue);
  border-color: rgba(0,113,227,0.28);
  box-shadow: none;
}}

.btn-secondary:hover {{
  transform: translateY(-2px);
  box-shadow: 0 6px 20px rgba(0,0,0,0.06);
}}

.btn-sm {{
  height: 34px;
  padding: 8px 16px;
  font-size: 14px;
}}

.btn:disabled, .btn[disabled] {{
  opacity: 0.4;
  cursor: not-allowed;
  transform: none;
  box-shadow: none;
}}

/* ---------- 输入与下拉：白底发丝描边、12px 圆角、聚焦蓝环 ---------- */
/* 关掉 Chromium 的原生外观，否则会在 CSS 边框里再画一圈内嵌输入框 */
input[type="text"], input[type="number"], input[type="search"],
input[type="email"], input[type="password"], textarea {{
  -webkit-appearance: none;
  appearance: none;
  width: 100%;
  height: 44px;
  padding: 11px 16px;
  border: 1px solid rgba(0,0,0,0.12);
  border-radius: var(--mb-radius-input);
  background: var(--mb-white);
  background-clip: padding-box;
  box-shadow: none;
  font-family: inherit;
  font-size: 15px;
  line-height: 20px;
  color: var(--mb-text);
  outline: none;
  transition: border-color var(--mb-dur) var(--mb-ease),
              box-shadow var(--mb-dur) var(--mb-ease);
}}

input[type="text"]:hover, input[type="number"]:hover, textarea:hover {{
  border-color: rgba(0,0,0,0.24);
}}

input[type="text"]:focus, input[type="number"]:focus, textarea:focus {{
  border-color: var(--mb-blue);
  box-shadow: 0 0 0 3px rgba(0,113,227,0.18);
}}

/* 复选框保留原生外观，否则会丢掉勾选图形 */
input[type="checkbox"], input[type="radio"] {{
  -webkit-appearance: auto;
  appearance: auto;
}}

input::placeholder, textarea::placeholder {{ color: var(--mb-muted); opacity: 1; }}

.Select-control {{
  border: 1px solid rgba(0,0,0,0.12) !important;
  border-radius: var(--mb-radius-input) !important;
  background: var(--mb-white) !important;
  box-shadow: none !important;
  height: 44px !important;
  font-size: 15px;
  transition: border-color var(--mb-dur) var(--mb-ease),
              box-shadow var(--mb-dur) var(--mb-ease);
}}

.Select-control:hover {{
  border-color: rgba(0,0,0,0.24) !important;
}}

.is-focused .Select-control,
.Select-control:focus-within {{
  border-color: var(--mb-blue) !important;
  box-shadow: 0 0 0 3px rgba(0,113,227,0.18) !important;
}}

/* 去掉浏览器/组件自带的紫色聚焦环 */
.Select input:focus,
.Select input {{
  outline: none !important;
  box-shadow: none !important;
  border: none !important;
}}

.Select-menu-outer {{
  border: 1px solid rgba(0,0,0,0.08) !important;
  border-radius: var(--mb-radius-input) !important;
  box-shadow: var(--mb-shadow-hover) !important;
  overflow: hidden;
  margin-top: 6px;
  font-size: 15px;
  background: var(--mb-white) !important;
  position: absolute;
  z-index: 3000;
}}

/* 展开时把整个下拉容器抬到兄弟元素之上（含卡片的层叠上下文） */
.Select.is-open {{ z-index: 3001; }}
.Select-menu-outer .VirtualizedSelectOption {{ padding: 10px 16px; }}
.Select-menu-outer .VirtualizedSelectFocusedOption {{ background: rgba(0,113,227,0.08); }}

.Select-option.is-focused {{ background: rgba(0,113,227,0.08) !important; }}
.Select-option.is-selected {{ background: rgba(0,113,227,0.14) !important; color: var(--mb-text) !important; }}
.Select-value-label, .Select-placeholder {{ color: var(--mb-text) !important; }}

/* 复选框：系统蓝 */
input[type="checkbox"] {{
  width: 18px;
  height: 18px;
  accent-color: var(--mb-blue);
  cursor: pointer;
}}

/* ---------- Tab：分段控件 ---------- */
.mb-tabs {{ border: none !important; overflow: visible !important; }}

/* Tab 容器与内容区不能裁切子元素的弹层（下拉菜单会超出卡片） */
.mb-tabs .tab-container,
.mb-tabs .tab-content,
.mb-shell,
.mb-card {{ overflow: visible; }}

.mb-tabs .tab-container {{
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  padding: 6px;
  background: rgba(0,0,0,0.04);
  border-radius: var(--mb-radius-pill);
  border: none !important;
  margin-bottom: 28px;
}}

.mb-tabs .tab {{
  border: none !important;
  background: transparent !important;
  border-radius: var(--mb-radius-pill);
  padding: 10px 20px !important;
  color: #48484a !important;
  font-size: 15px;
  font-weight: 500;
  transition: background var(--mb-dur) var(--mb-ease),
              color var(--mb-dur) var(--mb-ease),
              box-shadow var(--mb-dur) var(--mb-ease);
}}

.mb-tabs .tab:hover {{
  color: var(--mb-text) !important;
  background: rgba(0,0,0,0.04) !important;
}}

.mb-tabs .tab--selected {{
  background: var(--mb-white) !important;
  color: var(--mb-text) !important;
  box-shadow: 0 2px 8px rgba(0,0,0,0.08) !important;
}}

.mb-tabs .tab--selected::after,
.mb-tabs .tab::after {{ display: none !important; }}

/* Dash 4 部分版本用 role=tab 渲染，补一组等价选择器 */
.mb-tabs [role="tab"] {{
  border: none !important;
  background: transparent !important;
  border-radius: var(--mb-radius-pill);
  padding: 10px 20px !important;
  color: #48484a !important;
  font-size: 15px;
  font-weight: 500;
  transition: background var(--mb-dur) var(--mb-ease),
              color var(--mb-dur) var(--mb-ease);
}}

.mb-tabs [role="tab"][aria-selected="true"] {{
  background: var(--mb-white) !important;
  color: var(--mb-text) !important;
  box-shadow: 0 2px 8px rgba(0,0,0,0.08) !important;
}}

/* Dash DataTable（页面五）跟随同一套字体与描边 */
.dash-table-container .dash-spreadsheet-container .dash-spreadsheet-inner table {{
  font-family: {THEME["font"]} !important;
  font-size: 14px !important;
}}

.dash-table-container .dash-header {{
  background: transparent !important;
  color: var(--mb-muted) !important;
}}

/* ---------- 文件选择：贴在路径输入框右侧 ---------- */
.mb-path-field {{
  position: relative;
  display: block;
}}

.mb-upload--inline {{
  position: absolute;
  right: 6px;
  top: 50%;
  transform: translateY(-50%);
  display: block;
  width: max-content;
  max-width: 110px;
  z-index: 2;
}}

.mb-upload__label {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 30px;
  padding: 0 14px;
  border-radius: var(--mb-radius-pill);
  background: rgba(0,113,227,0.10);
  color: var(--mb-blue);
  font-size: 13px;
  font-weight: 500;
  letter-spacing: 0.01em;
  white-space: nowrap;
  cursor: pointer;
  transition: background var(--mb-dur) var(--mb-ease),
              color var(--mb-dur) var(--mb-ease);
}}

.mb-upload--inline:hover .mb-upload__label {{
  background: rgba(0,113,227,0.18);
  color: var(--mb-blue-hover);
}}

.mb-upload--inline:active .mb-upload__label {{ transform: scale(0.96); }}

/* ---------- 表格 ---------- */
.mb-table {{ width: 100%; border-collapse: collapse; font-size: 14px; }}

.mb-table thead th {{
  text-align: left;
  padding: 10px 12px;
  font-size: 12px;
  font-weight: 500;
  letter-spacing: 0.01em;
  color: var(--mb-muted);
  border-bottom: 1px solid rgba(0,0,0,0.08);
  white-space: nowrap;
}}

.mb-table tbody td {{
  padding: 12px;
  border-bottom: 1px solid rgba(0,0,0,0.06);
  color: var(--mb-text);
  font-variant-numeric: tabular-nums;
  vertical-align: top;
}}

.mb-table tbody tr {{ transition: background var(--mb-dur) var(--mb-ease); }}
.mb-table tbody tr:hover {{ background: rgba(0,113,227,0.04); }}

/* ---------- 提示条与标记 ---------- */
.mb-alert {{
  border-radius: var(--mb-radius-input);
  padding: 14px 18px;
  margin-bottom: 16px;
  font-size: 14px;
  line-height: 1.5;
}}

.mb-alert--info {{ background: rgba(0,113,227,0.08); color: var(--mb-blue); }}
.mb-alert--success {{ background: rgba(52,199,89,0.12); color: #1d7a3a; }}
.mb-alert--warning {{ background: rgba(0,0,0,0.04); color: var(--mb-text); }}
.mb-alert--danger {{ background: rgba(255,59,48,0.10); color: var(--mb-red); }}

.mb-badge {{
  display: inline-block;
  padding: 3px 10px;
  border-radius: var(--mb-radius-pill);
  font-size: 12px;
  font-weight: 500;
  letter-spacing: 0.01em;
  background: rgba(0,113,227,0.08);
  color: var(--mb-blue);
}}

/* ---------- 引导步骤 ---------- */
.mb-guide {{
  padding: 22px 32px;
}}

.mb-guide:hover {{
  transform: none;
  box-shadow: var(--mb-shadow-card);
}}

.mb-guide__summary {{
  display: flex;
  align-items: center;
  gap: 10px;
  cursor: pointer;
  list-style: none;
  outline: none;
}}

.mb-guide__summary::-webkit-details-marker {{ display: none; }}
.mb-guide__summary::marker {{ content: ""; }}

.mb-guide__hint {{
  margin-left: auto;
  font-size: 12px;
  color: var(--mb-muted);
  letter-spacing: 0.01em;
}}

.mb-guide__chevron {{
  color: var(--mb-muted);
  font-size: 14px;
  line-height: 1;
  transition: transform var(--mb-dur) var(--mb-ease);
}}

.mb-guide[open] .mb-guide__chevron {{ transform: rotate(180deg); }}
.mb-guide[open] .mb-guide__hint {{ display: none; }}
.mb-guide[open] .mb-guide__summary {{ margin-bottom: 20px; }}

.mb-step {{
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 8px 16px;
  margin: 0 8px 8px 0;
  border-radius: var(--mb-radius-pill);
  border: 1px solid rgba(0,0,0,0.08);
  background: var(--mb-white);
  color: var(--mb-muted);
  font-size: 14px;
  transition: all var(--mb-dur) var(--mb-ease);
}}

.mb-step--done {{
  border-color: rgba(0,113,227,0.35);
  background: rgba(0,113,227,0.06);
  color: var(--mb-text);
}}

/* ---------- 焦点可见性 ---------- */
:focus-visible {{
  outline: 2px solid var(--mb-blue);
  outline-offset: 2px;
  border-radius: 6px;
}}

/* 表单控件已用蓝环表达聚焦，不再叠加外描边 */
input:focus-visible,
textarea:focus-visible,
.Select-control:focus-visible {{
  outline: none;
}}

/* ---------- 滚动条 ---------- */
::-webkit-scrollbar {{ width: 10px; height: 10px; }}
::-webkit-scrollbar-thumb {{
  background: rgba(0,0,0,0.16);
  border-radius: 999px;
}}
::-webkit-scrollbar-track {{ background: transparent; }}

/* ---------- 尊重减少动效 ---------- */
@media (prefers-reduced-motion: reduce) {{
  *, *::before, *::after {{
    transition-duration: 0.01ms !important;
    animation-duration: 0.01ms !important;
  }}
  .mb-card:hover {{ transform: none; }}
  .btn-primary:hover, .btn-secondary:hover {{ transform: none; }}
}}

/* ---------- 窄屏 ---------- */
@media (max-width: 720px) {{
  .mb-shell {{ padding: 20px 16px 0; }}
  .mb-card {{ padding: 24px; border-radius: 20px; }}
  .mb-brand__sub {{ display: none; }}
  .mb-tabs .tab {{ padding: 8px 12px !important; font-size: 13px; }}
}}
"""
