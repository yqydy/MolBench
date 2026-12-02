"""审计：所有回调引用的组件 id 是否都存在于布局中。

Dash 开了 ``suppress_callback_exceptions=True``，缺失组件不会报错，而是
静默变成 None —— 表现就是"点了没反应"。本脚本把这类问题一次性列出来。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from molbench.config import load_settings  # noqa: E402
from molbench.ui.app import build_app  # noqa: E402


def collect_ids(node, acc: set[str]) -> None:
    if isinstance(node, dict):
        node_id = node.get("props", {}).get("id")
        if isinstance(node_id, str):
            acc.add(node_id)
        for value in node.values():
            collect_ids(value, acc)
    elif isinstance(node, list):
        for item in node:
            collect_ids(item, acc)


def main() -> int:
    settings = load_settings(overrides={"home": Path(r"F:\ceshi\temp\audit-home")})
    app = build_app(settings)
    layout = json.loads(json.dumps(app.layout, cls=_Encoder))
    ids: set[str] = set()
    collect_ids(layout, ids)

    problems: list[str] = []
    for key, meta in app.callback_map.items():
        for spec in meta.get("inputs", []) + meta.get("state", []):
            cid = spec["id"]
            if cid not in ids:
                problems.append(f"输入/状态 缺失组件 {cid}  ← {key}")
        for part in key.strip(".").split("..."):
            cid = part.split(".")[0]
            if cid and cid not in ids:
                problems.append(f"输出 缺失组件 {cid}  ← {key}")

    print(f"布局组件 {len(ids)} 个，回调 {len(app.callback_map)} 个")
    if problems:
        print(f"发现 {len(problems)} 处缺失：")
        for item in sorted(set(problems)):
            print(" -", item)
    else:
        print("全部回调引用的组件都存在")
    app.molbench_context.close()
    return 0 if not problems else 1


class _Encoder(json.JSONEncoder):
    def default(self, o):  # noqa: ANN001
        if hasattr(o, "to_plotly_json"):
            return o.to_plotly_json()
        return str(o)


if __name__ == "__main__":
    raise SystemExit(main())
