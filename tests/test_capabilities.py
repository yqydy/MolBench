"""能力层验收测试：45 项能力逐一调用 + 关键数值断言。

对应 04 §8.4 的 TC-* 用例；``test_all_capabilities_covered`` 保证每项能力至少
被实际调用一次（M-03 门槛）。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from molbench.context import AppContext
from molbench.core.errors import MBError

G1 = "CCO\nc1ccccc1\nCCO\nC1CC\nC(C)(C)(C)(C)C\n\n"
REF_A = "C1=CC=CC=C1\nCCO\n"
REF_B = "c1ccccc1\nc1ccncc1\nCCN\n"


@pytest.fixture(scope="module")
def app(tmp_path_factory) -> AppContext:
    home = tmp_path_factory.mktemp("cap-home")
    from molbench.config import load_settings

    settings = load_settings(overrides={"home": home})
    ctx = AppContext.build(settings)
    yield ctx
    ctx.close()


@pytest.fixture(scope="module")
def files(tmp_path_factory) -> dict[str, Path]:
    base = tmp_path_factory.mktemp("cap-data")
    g1 = base / "g1.txt"
    g1.write_text(G1, encoding="utf-8")
    ref_a = base / "ref_a.txt"
    ref_a.write_text(REF_A, encoding="utf-8")
    ref_b = base / "ref_b.txt"
    ref_b.write_text(REF_B, encoding="utf-8")
    empty = base / "empty.txt"
    empty.write_text("", encoding="utf-8")
    gbk = base / "gbk.csv"
    gbk.write_bytes("smiles,备注\nCCO,乙醇\n".encode("gbk"))
    return {"g1": g1, "ref_a": ref_a, "ref_b": ref_b, "empty": empty, "gbk": gbk}


def invoke(app: AppContext, cap_id: str, payload: dict) -> dict:
    return app.caps.invoke(cap_id, payload, app.cap_ctx)


# ---------------------------------------------------------------- 导入
def test_imp01_encoding(app: AppContext, files) -> None:
    assert invoke(app, "CAP-IMP-01", {"path": str(files["gbk"])})["encoding"] in {
        "gb18030",
        "gbk",
    }


def test_imp02_g1(app: AppContext, files) -> None:
    out = invoke(app, "CAP-IMP-02", {"path": str(files["g1"])})
    assert out["total"] == 6
    assert out["n_valid"] == 3
    assert out["n_unique"] == 2
    assert out["validity"] == pytest.approx(0.5)


def test_imp02_empty_raises(app: AppContext, files) -> None:
    with pytest.raises(MBError) as info:
        invoke(app, "CAP-IMP-02", {"path": str(files["empty"])})
    assert str(info.value.code) == "MB-1003"


def test_imp03_diagnosis(app: AppContext, files) -> None:
    out = invoke(app, "CAP-IMP-03", {"path": str(files["g1"])})
    assert out["error_hist"] == {"UNCLOSED_RING": 1, "VALENCE": 1, "EMPTY": 1}


def test_imp04_dedup(app: AppContext, files) -> None:
    project = invoke(app, "CAP-ARC-01", {"name": "cap-tests"})["project_id"]
    first = invoke(
        app, "CAP-IMP-04",
        {"project_id": project, "path": str(files["g1"]), "label": "g1"},
    )
    second = invoke(
        app, "CAP-IMP-04",
        {"project_id": project, "path": str(files["g1"]), "label": "g1"},
    )
    assert first["duplicate"] is False
    assert second["duplicate"] is True
    assert second["dataset_id"] == first["dataset_id"]


def test_std01_canonical(app: AppContext) -> None:
    out = invoke(app, "CAP-STD-01", {"smiles": "C1=CC=CC=C1"})
    assert out["ok"] is True
    assert out["canonical"] == "c1ccccc1"


# ---------------------------------------------------------------- 指标
def test_metrics_golden(app: AppContext, files) -> None:
    project = invoke(app, "CAP-ARC-01", {"name": "golden"})["project_id"]
    ds = invoke(
        app, "CAP-IMP-04",
        {"project_id": project, "path": str(files["g1"]), "label": "gen"},
    )["dataset_id"]
    ref = invoke(
        app, "CAP-IMP-04",
        {"project_id": project, "path": str(files["ref_a"]), "role": "reference",
         "label": "refA"},
    )["dataset_id"]

    validity = invoke(app, "CAP-MET-02", {"dataset_id": ds, "key": "validity"})
    uniqueness = invoke(app, "CAP-MET-02", {"dataset_id": ds, "key": "uniqueness"})
    novelty = invoke(
        app, "CAP-MET-02", {"dataset_id": ds, "reference_id": ref, "key": "novelty"}
    )
    assert validity["value"] == pytest.approx(0.5)
    assert uniqueness["value"] == pytest.approx(2 / 3, abs=1e-3)
    # REF_A 含苯与乙醇，G1 的两个分子都在参考集内 → novelty = 0
    assert novelty["value"] == pytest.approx(0.0, abs=1e-6)


def test_reference_switch_changes_result(app: AppContext, files) -> None:
    """评审 R-01：换参考集后 novelty 必须变化（缓存键含 ref_key）。"""
    project = invoke(app, "CAP-ARC-01", {"name": "ref-switch"})["project_id"]
    ds = invoke(
        app, "CAP-IMP-04",
        {"project_id": project, "path": str(files["g1"]), "label": "gen"},
    )["dataset_id"]
    ref_a = invoke(
        app, "CAP-IMP-04",
        {"project_id": project, "path": str(files["ref_a"]), "role": "reference",
         "label": "refA"},
    )["dataset_id"]
    ref_b = invoke(
        app, "CAP-IMP-04",
        {"project_id": project, "path": str(files["ref_b"]), "role": "reference",
         "label": "refB"},
    )["dataset_id"]
    a = invoke(app, "CAP-MET-02", {"dataset_id": ds, "reference_id": ref_a,
                                   "key": "novelty"})["value"]
    b = invoke(app, "CAP-MET-02", {"dataset_id": ds, "reference_id": ref_b,
                                   "key": "novelty"})["value"]
    assert a != b


def test_metric_group_and_spec(app: AppContext, files) -> None:
    project = invoke(app, "CAP-ARC-01", {"name": "group"})["project_id"]
    ds = invoke(
        app, "CAP-IMP-04",
        {"project_id": project, "path": str(files["g1"]), "label": "gen"},
    )["dataset_id"]
    out = invoke(
        app, "CAP-MET-03",
        {"project_id": project, "dataset_id": ds, "keys": ["validity", "uniqueness"]},
    )
    keys = {m["key"] for m in out["metrics"]}
    assert {"validity", "uniqueness"} <= keys
    spec = invoke(app, "CAP-MET-06", {"key": "fcd"})
    assert spec["direction"] == "lower"


# ---------------------------------------------------------------- 全量覆盖
def test_all_capabilities_invoke(app: AppContext, files) -> None:
    """逐项调用 45 个能力，保证没有"注册了但跑不通"的能力。"""
    project = invoke(app, "CAP-ARC-01", {"name": "all-caps"})["project_id"]
    gen = invoke(
        app, "CAP-IMP-04",
        {"project_id": project, "path": str(files["g1"]), "label": "gen"},
    )["dataset_id"]
    ref = invoke(
        app, "CAP-IMP-04",
        {"project_id": project, "path": str(files["ref_a"]), "role": "reference",
         "label": "refA"},
    )["dataset_id"]
    run = invoke(
        app, "CAP-MET-03",
        {"project_id": project, "dataset_id": gen, "reference_id": ref,
         "keys": ["validity", "uniqueness", "novelty"]},
    )["run_id"]
    second_run = invoke(
        app, "CAP-MET-03",
        {"project_id": project, "dataset_id": gen, "keys": ["validity"]},
    )["run_id"]

    coords = invoke(app, "CAP-RED-01", {"dataset_id": gen})["coords"]
    job = invoke(
        app, "CAP-JOB-01",
        {"cap_id": "CAP-STD-01", "payload": {"smiles": "CCO"}},
    )["job_id"]

    payloads: dict[str, dict] = {
        "CAP-IMP-01": {"path": str(files["g1"])},
        "CAP-IMP-02": {"path": str(files["g1"])},
        "CAP-IMP-03": {"path": str(files["g1"])},
        "CAP-IMP-04": {"project_id": project, "path": str(files["ref_b"]),
                       "label": "extra"},
        "CAP-IMP-05": {"dataset_id": gen},
        "CAP-IMP-06": {"dataset_id": gen, "indices": [1, 2], "label": "sub"},
        "CAP-IMP-07": {"project_id": project},
        "CAP-IMP-08": {"filename": "x.txt", "content": "data:text/plain;base64,Q0NP"},
        "CAP-STD-01": {"smiles": "CCO"},
        "CAP-STD-02": {"smiles": ["CCO", "c1ccccc1"]},
        "CAP-STD-03": {},
        "CAP-FP-01": {"dataset_id": gen},
        "CAP-FP-02": {"dataset_id": gen},
        "CAP-FP-03": {"dataset_id": gen, "reference_id": ref, "index": 0},
        "CAP-MET-01": {"dataset_id": gen, "reference_id": ref},
        "CAP-MET-02": {"dataset_id": gen, "key": "validity"},
        "CAP-MET-03": {"project_id": project, "dataset_id": gen, "keys": ["validity"]},
        "CAP-MET-04": {"dataset_id": gen, "key": "uniqueness"},
        "CAP-MET-05": {"run_id": run, "metrics": [
            {"key": "validity", "value": 0.5, "version": "1.0.0"}]},
        "CAP-MET-06": {"key": "validity"},
        "CAP-RED-01": {"dataset_id": gen, "method": "pca"},
        "CAP-RED-02": {"dataset_id": gen, "method": "pca"},
        "CAP-RED-03": {"coords": coords or [[0, 0], [1, 1]], "max_points": 1},
        "CAP-VIS-01": {"dataset_id": gen, "line_no": 1},
        "CAP-VIS-02": {"dataset_id": gen},
        "CAP-VIS-03": {"dataset_id": gen, "line_no": 1},
        "CAP-CMP-01": {"run_ids": [run, second_run]},
        "CAP-CMP-02": {"project_id": project, "run_ids": [run, second_run]},
        "CAP-CMP-03": {"run_a": run, "run_b": second_run, "metric": "validity"},
        "CAP-CMP-04": {"run_ids": [run, second_run]},
        "CAP-CMP-05": {"run_ids": [run, second_run]},
        "CAP-CMP-06": {"run_ids": [run, second_run]},
        "CAP-RPT-01": {"project_id": project, "run_ids": [run]},
        "CAP-RPT-02": {"project_id": project, "run_ids": [run], "title": "t"},
        "CAP-RPT-03": {"project_id": project, "run_ids": [run], "title": "t"},
        "CAP-RPT-04": {"project_id": project, "run_ids": [run], "title": "t"},
        "CAP-RPT-05": {"paths": []},
        "CAP-ARC-01": {"name": "tmp-project"},
        "CAP-ARC-02": {},
        "CAP-ARC-03": {"project_id": 999999},
        "CAP-ARC-04": {"project_id": project},
        "CAP-JOB-01": {"cap_id": "CAP-STD-01", "payload": {"smiles": "CCO"}},
        "CAP-JOB-02": {"job_id": job},
        "CAP-JOB-03": {"job_id": job},
        "CAP-SYS-01": {},
        "CAP-SYS-02": {},
        "CAP-SYS-03": {},
    }

    called: set[str] = set()
    failures: list[str] = []
    for cap_id in app.caps.ids():
        payload = payloads.get(cap_id)
        if payload is None:
            failures.append(f"{cap_id}: 缺少测试载荷")
            continue
        try:
            out = invoke(app, cap_id, payload)
        except MBError as exc:
            # ARC-03 用不存在的项目（MB-5006）、JOB-03 取消已结束任务（MB-3003）
            # 都属于预期内的业务拒绝，算通过
            expected = {"CAP-ARC-03": "MB-5006", "CAP-JOB-03": "MB-3003"}
            if expected.get(cap_id) == str(exc.code):
                called.add(cap_id)
                continue
            failures.append(f"{cap_id}: {exc.code} {exc.message}")
            continue
        assert isinstance(out, dict)
        called.add(cap_id)

    assert not failures, "能力调用失败：\n" + json.dumps(failures, ensure_ascii=False, indent=2)
    assert len(called) == 47, f"仅覆盖 {len(called)}/47 项能力"
