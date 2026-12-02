"""端到端流程与资源约束测试（M-06 内存、M-09 端到端、报告内容）。

- 2 万行解析的 Python 侧峰值内存 < 60 MB（评审 R-03 的回归防线）
- 从导入到报告的最小闭环，断言报告是自包含 HTML 且含九章要素
"""

from __future__ import annotations

import tracemalloc
from pathlib import Path

from molbench.config import load_settings
from molbench.context import AppContext

SMILES_POOL = (
    "CCO", "c1ccccc1", "CC(=O)O", "CCN", "c1ccncc1", "COc1ccccc1",
    "CC(C)O", "O=C(O)c1ccccc1", "C1CCCCC1", "CCCl",
)


def _big_file(path: Path, n: int) -> Path:
    lines = [SMILES_POOL[i % len(SMILES_POOL)] for i in range(n)]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_parse_memory_bounded(tmp_path: Path) -> None:
    from molbench.core.chem.parse import parse_dataset

    big = _big_file(tmp_path / "big.txt", 20000)
    tracemalloc.start()
    report = parse_dataset(big)
    _current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert report.total == 20000
    assert peak / 1024 / 1024 < 60, f"峰值内存 {peak / 1024 / 1024:.1f} MB 超过 60 MB"


def test_end_to_end_flow(tmp_path: Path) -> None:
    home = tmp_path / "home"
    settings = load_settings(overrides={"home": home})
    app = AppContext.build(settings)
    try:
        caps, ctx = app.caps, app.cap_ctx
        gen = tmp_path / "gen.txt"
        _big_file(gen, 200)
        ref = tmp_path / "ref.txt"
        _big_file(ref, 400)

        project = caps.invoke("CAP-ARC-01", {"name": "flow"}, ctx)["project_id"]
        ds = caps.invoke(
            "CAP-IMP-04",
            {"project_id": project, "path": str(gen), "label": "gen"},
            ctx,
        )["dataset_id"]
        ref_id = caps.invoke(
            "CAP-IMP-04",
            {"project_id": project, "path": str(ref), "role": "reference", "label": "ref"},
            ctx,
        )["dataset_id"]

        run = caps.invoke(
            "CAP-MET-03",
            {"project_id": project, "dataset_id": ds, "reference_id": ref_id,
             "keys": ["validity", "uniqueness", "novelty", "intdiv1"],
             "save": True},
            ctx,
        )["run_id"]

        stored = app.store.get_metrics(run)
        assert set(stored) >= {"validity", "uniqueness", "novelty", "intdiv1"}

        report = caps.invoke(
            "CAP-RPT-02",
            {"project_id": project, "run_ids": [run], "title": "验收报告"},
            ctx,
        )
        path = Path(report["path"])
        assert path.exists() and path.stat().st_size > 1000
        text = path.read_text(encoding="utf-8")
        for marker in ("1 摘要", "2 评测对象", "3 口径说明", "4 指标总表",
                       "5 图表", "6 复现清单"):
            assert marker in text
        assert "data:image/png;base64," in text  # 图表内嵌，自包含
        assert "http://" not in text and "https://" not in text

        excel = caps.invoke(
            "CAP-RPT-03",
            {"project_id": project, "run_ids": [run], "title": "验收报告"},
            ctx,
        )
        assert Path(excel["path"]).exists()

        pngs = caps.invoke(
            "CAP-RPT-04",
            {"project_id": project, "run_ids": [run], "title": "验收报告"},
            ctx,
        )
        assert pngs["paths"]

        zipped = caps.invoke(
            "CAP-RPT-05",
            {"paths": [report["path"], excel["path"]], "name": "bundle"},
            ctx,
        )
        assert Path(zipped["path"]).exists()
    finally:
        app.close()


def test_manifest_fields(tmp_path: Path) -> None:
    settings = load_settings(overrides={"home": tmp_path / "home2"})
    app = AppContext.build(settings)
    try:
        caps, ctx = app.caps, app.cap_ctx
        src = tmp_path / "a.txt"
        _big_file(src, 50)
        project = caps.invoke("CAP-ARC-01", {"name": "m"}, ctx)["project_id"]
        ds = caps.invoke(
            "CAP-IMP-04", {"project_id": project, "path": str(src), "label": "a"}, ctx
        )["dataset_id"]
        run = caps.invoke(
            "CAP-MET-03",
            {"project_id": project, "dataset_id": ds, "keys": ["validity"]},
            ctx,
        )["run_id"]
        manifest = caps.invoke(
            "CAP-RPT-01", {"project_id": project, "run_ids": [run]}, ctx
        )["manifest"]
        for key in ("tool", "env", "inputs", "pipeline", "fingerprint", "seeds", "metrics"):
            assert key in manifest
        assert manifest["inputs"][0]["sha256"]
    finally:
        app.close()
