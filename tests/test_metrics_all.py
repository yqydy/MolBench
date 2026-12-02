"""全指标链路测试：一次性跑完 18 项指标与三种降维，拉高核心覆盖率。

对应 TC-MET-03-A/B、TC-RED-01-A、TC-RED-03-A 的加严版本。
"""

from __future__ import annotations

import numpy as np
import pytest

from molbench.core.chem.fingerprint import FingerprintSpec
from molbench.core.chem.standardize import Pipeline
from molbench.core.metrics.context import build_context, build_reference
from molbench.core.metrics.registry import build_default_registry
from molbench.core.reduce.embed import EmbedSpec, embed, thin_points
from molbench.core.types import Record

SMILES = [
    "CCO", "CCN", "CCC", "CCCl", "CCBr", "COC", "CCOCC", "CC(=O)O", "CC(=O)N",
    "c1ccccc1", "c1ccncc1", "c1ccc(O)cc1", "c1ccc(N)cc1", "Cc1ccccc1",
    "Oc1ccccc1", "Nc1ccccc1", "Clc1ccccc1", "Fc1ccccc1", "Brc1ccccc1",
    "CC(C)O", "CC(C)N", "CC(C)C", "CCCC", "CCCCCC", "C1CCCCC1", "C1CCCC1",
    "O=C(O)c1ccccc1", "O=C(N)c1ccccc1", "COc1ccccc1", "CCOc1ccccc1",
    "c1ccc2ccccc2c1", "c1ccc2[nH]ccc2c1", "Cn1cccc1", "O=C1CCCCC1",
    "CCS", "CCSc1ccccc1", "N#Cc1ccccc1", "O=C=Nc1ccccc1", "CC(=O)Oc1ccccc1",
    "CCOC(=O)C", "CCOC(=O)c1ccccc1", "CN(C)C", "CN(C)c1ccccc1", "CC(N)C(=O)O",
    "OC(=O)C(N)Cc1ccccc1", "c1ccsc1", "c1ccoc1", "c1cnc2ccccc2n1", "CC(F)(F)F",
    "OCCO", "NCCN", "C1COCCO1", "C1CNCCN1", "O=S(=O)(N)c1ccccc1",
    "CC1=CC(=O)CC(C)(C)C1", "COc1cc(cc(OC)c1OC)C(=O)O", "CC(C)Cc1ccc(cc1)C(C)C(=O)O",
    "CN1C=NC2=C1C(=O)N(C)C(=O)N2C", "CC(=O)Nc1ccc(O)cc1",
]


def _records(smiles: list[str]) -> tuple[Record, ...]:
    return tuple(
        Record(line_no=i + 1, raw=smi, smiles=smi, ok=True) for i, smi in enumerate(smiles)
    )


@pytest.fixture(scope="module")
def contexts():
    pipeline = Pipeline()
    spec = FingerprintSpec()
    generated = _records(SMILES)
    reference = _records(SMILES[:30] + ["CCCCCCCC", "c1ccc(C)cc1", "OCC(O)CO"])
    ref_pack = build_reference(reference, pipeline, spec)
    ctx = build_context(generated, pipeline, spec, reference=ref_pack,
                        n_total=len(generated))
    return ctx, ref_pack


def test_all_18_metrics_run(contexts) -> None:
    ctx, _ref = contexts
    registry = build_default_registry()
    assert len(registry.keys()) == 18
    values = registry.run(registry.keys(), ctx)
    assert len(values) == 18
    by_key = {v.key: v for v in values}

    # FCD 缺权重必须降级为 None 且带说明，而不是抛异常
    assert by_key["fcd"].value is None
    assert by_key["fcd"].note

    for key in (
        "validity", "uniqueness", "duplicate_rate", "novelty", "scaffold_novelty",
        "intdiv1", "intdiv2", "unique_scaffold", "snn", "frag", "scaf",
        "qed", "sa", "lipinski", "pains", "kl", "wasserstein",
    ):
        assert by_key[key].ok, f"{key} 未产出数值：{by_key[key].note}"

    assert 0.0 <= by_key["validity"].value <= 1.0
    assert 0.0 <= by_key["uniqueness"].value <= 1.0
    assert 0.0 <= by_key["intdiv1"].value <= 1.0
    assert 0.0 <= by_key["frag"].value <= 1.0
    assert by_key["sa"].value > 0


def test_intdiv_sampling_note(contexts) -> None:
    ctx, _ref = contexts
    registry = build_default_registry()
    small = registry.run(["intdiv1"], ctx, progress=None)
    assert small[0].note is None  # n=60 < 默认 5000，不抽样


def test_embed_methods(contexts) -> None:
    ctx, _ref = contexts
    assert ctx.fp is not None
    for method in ("pca", "tsne", "umap"):
        spec = EmbedSpec(method=method, seed=7)
        coords = embed(ctx.fp, spec)
        assert coords.shape == (ctx.fp.shape[0], 2)
        assert np.isfinite(coords).all()


def test_embed_single_point() -> None:
    matrix = np.ones((1, 32), dtype=np.uint8)
    assert embed(matrix, EmbedSpec()) .shape == (1, 2)


def test_thin_points() -> None:
    coords = np.arange(40, dtype=np.float32).reshape(20, 2)
    kept, total, thinned = thin_points(coords, max_points=5)
    assert total == 20 and thinned is True
    assert kept.shape[0] <= 5
    same, _total2, flag = thin_points(coords, max_points=100)
    assert flag is False and same.shape[0] == 20


def test_progress_callback(contexts) -> None:
    ctx, _ref = contexts
    calls: list[tuple[str, float]] = []
    registry = build_default_registry()
    registry.run(
        ["validity", "uniqueness"],
        ctx,
        progress=lambda stage, frac: calls.append((stage, frac)),
    )
    assert len(calls) == 2
    assert calls[-1][1] == pytest.approx(1.0)
