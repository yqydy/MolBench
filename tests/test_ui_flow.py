"""界面接线回归测试：组件完整性 + 一键引导真实落库。

这两个用例专治"点了没反应"：
- ``test_all_callback_components_exist``：回调引用的组件必须都在布局里
  （历史 bug：``met-keys`` 漏在布局外，导致指标页永远算不出批次）
- ``test_bootstrap_writes_project_datasets_run``：一键引导必须真的写库
"""

from __future__ import annotations

import json
from pathlib import Path

from molbench.config import load_settings
from molbench.context import AppContext
from molbench.ui.pages import guide


def _collect_ids(node, acc: set[str]) -> None:
    if isinstance(node, dict):
        node_id = node.get("props", {}).get("id")
        if isinstance(node_id, str):
            acc.add(node_id)
        for value in node.values():
            _collect_ids(value, acc)
    elif isinstance(node, list):
        for item in node:
            _collect_ids(item, acc)


class _Encoder(json.JSONEncoder):
    def default(self, o):  # noqa: ANN001
        if hasattr(o, "to_plotly_json"):
            return o.to_plotly_json()
        return str(o)


def test_all_callback_components_exist(tmp_path: Path) -> None:
    from molbench.ui.app import build_app

    settings = load_settings(overrides={"home": tmp_path / "ui-home"})
    app = build_app(settings)
    try:
        layout = json.loads(json.dumps(app.layout, cls=_Encoder))
        ids: set[str] = set()
        _collect_ids(layout, ids)

        missing: list[str] = []
        for key, meta in app.callback_map.items():
            for spec in meta.get("inputs", []) + meta.get("state", []):
                if spec["id"] not in ids:
                    missing.append(f"{spec['id']} ← {key}")
            for part in key.strip(".").split("..."):
                cid = part.split(".")[0]
                if cid and cid not in ids:
                    missing.append(f"{cid} ← {key}")
        assert not missing, "回调引用了不存在的组件：\n" + "\n".join(sorted(set(missing)))
    finally:
        app.molbench_context.close()


def test_bootstrap_writes_project_datasets_run(tmp_path: Path) -> None:
    settings = load_settings(overrides={"home": tmp_path / "boot-home"})
    ctx = AppContext.build(settings)
    try:
        lines, project = guide.run_bootstrap(ctx, None)
        assert project > 0
        assert any("导入" in line for line in lines)

        datasets = ctx.caps.invoke(
            "CAP-IMP-07", {"project_id": project}, ctx.cap_ctx
        )["datasets"]
        roles = {d["role"] for d in datasets}
        assert roles == {"generated", "reference"}

        runs = ctx.caps.invoke("CAP-ARC-04", {"project_id": project}, ctx.cap_ctx)["runs"]
        assert runs, "一键引导没有产出批次"

        second, _pid = guide.run_bootstrap(ctx, project)
        assert any("复用" in line for line in second), "重复执行应复用已有数据"

        runs2 = ctx.caps.invoke("CAP-ARC-04", {"project_id": project}, ctx.cap_ctx)["runs"]
        assert len(runs2) >= len(runs)
    finally:
        ctx.close()
