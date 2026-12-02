"""核心层单元测试（T0）：解析、标准化、指纹、指标公式、统计。

这些用例不依赖界面与数据库，直接验证数值正确性，是 M-04 门槛的基础。
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from molbench.core.chem.fingerprint import (
    FingerprintSpec,
    matrix_from_smiles,
    mean_pairwise_similarity,
    nearest_neighbors,
    sample_indices,
    tanimoto_sum,
)
from molbench.core.chem.parse import classify_error, detect_encoding, parse_dataset
from molbench.core.chem.standardize import Pipeline, smiles_to_canonical
from molbench.core.metrics.fcd import frechet_distance
from molbench.core.metrics.registry import build_default_registry
from molbench.core.stats.bootstrap import bootstrap_ci, diff_ci, verdict
from molbench.core.stats.significance import compare_values, normalize

G1 = "CCO\nc1ccccc1\nCCO\nC1CC\nC(C)(C)(C)(C)C\n\n"


@pytest.fixture()
def g1(tmp_path: Path) -> Path:
    path = tmp_path / "g1.txt"
    path.write_text(G1, encoding="utf-8")
    return path


# ---------------------------------------------------------------- 解析
def test_parse_counts(g1: Path) -> None:
    report = parse_dataset(g1)
    assert (report.total, report.n_valid, report.n_unique, report.n_blank) == (6, 3, 2, 1)
    assert report.error_hist == {"UNCLOSED_RING": 1, "VALENCE": 1, "EMPTY": 1}


def test_parse_ignore_blank(g1: Path) -> None:
    report = parse_dataset(g1, ignore_blank=True)
    assert report.total == 5
    assert report.n_valid / report.total == pytest.approx(0.6)


def test_parse_header_and_column(tmp_path: Path) -> None:
    path = tmp_path / "t.csv"
    path.write_text("id,smiles\n1,CCO\n2,c1ccccc1\n", encoding="utf-8")
    report = parse_dataset(path, column="smiles")
    assert report.header_skipped is True
    assert report.total == 2 and report.n_valid == 2


def test_encoding_detection(tmp_path: Path) -> None:
    gbk = tmp_path / "gbk.csv"
    gbk.write_bytes("smiles,名称\nCCO,乙醇\n".encode("gbk"))
    assert detect_encoding(gbk) in {"gb18030", "gbk"}
    utf8 = tmp_path / "u8.csv"
    utf8.write_bytes("smiles,名称\nCCO,乙醇\n".encode())
    assert detect_encoding(utf8) == "utf-8"


def test_classify_error() -> None:
    assert classify_error("C1CC") == "UNCLOSED_RING"
    assert classify_error("Xx123") == "BAD_ELEMENT"


# ---------------------------------------------------------------- 标准化
def test_canonicalize_equivalence() -> None:
    pipe = Pipeline()
    assert smiles_to_canonical("C1=CC=CC=C1", pipe) == "c1ccccc1"
    assert smiles_to_canonical("c1ccccc1", pipe) == "c1ccccc1"


def test_pipeline_id_stable() -> None:
    assert Pipeline().pipeline_id() == Pipeline().pipeline_id()
    assert Pipeline().pipeline_id() != Pipeline(neutralize=True).pipeline_id()


def test_salt_stripped() -> None:
    pipe = Pipeline()
    # 默认中和关闭：去盐只去掉钠离子，羧酸根电荷保留
    assert smiles_to_canonical("CC(=O)[O-].[Na+]", pipe) == "CC(=O)[O-]"
    neutral = Pipeline(neutralize=True)
    assert smiles_to_canonical("CC(=O)[O-].[Na+]", neutral) == "CC(=O)O"


# ---------------------------------------------------------------- 指纹
def test_fingerprint_shape() -> None:
    matrix = matrix_from_smiles(["CCO", "c1ccccc1"], FingerprintSpec())
    assert matrix.shape == (2, 2048)
    assert matrix.dtype == np.uint8


def test_tanimoto_self_is_one() -> None:
    matrix = matrix_from_smiles(["CCO", "CCO"], FingerprintSpec())
    total, pairs = tanimoto_sum(matrix)
    assert pairs == 1
    assert total == pytest.approx(1.0)


def test_empty_matrix() -> None:
    matrix = np.zeros((0, 2048), dtype=np.uint8)
    assert tanimoto_sum(matrix) == (0.0, 0)
    assert mean_pairwise_similarity(matrix)[0] == 0.0


def test_nearest_neighbor() -> None:
    matrix = matrix_from_smiles(["CCO", "CCO", "c1ccccc1"], FingerprintSpec())
    sims, idx = nearest_neighbors(matrix, matrix, k=1)
    assert sims[0, 0] == pytest.approx(1.0)
    assert idx[0, 0] in {0, 1}


def test_sample_indices() -> None:
    assert sample_indices(10, None).tolist() == list(range(10))
    picked = sample_indices(100, 10, seed=7)
    assert len(picked) == 10 and len(set(picked.tolist())) == 10


# ---------------------------------------------------------------- 指标注册
def test_registry_contract() -> None:
    registry = build_default_registry()
    assert len(registry.keys()) == 18
    for spec in registry.specs():
        assert spec.formula and spec.denominator
        assert spec.version.count(".") == 2
        assert spec.direction in {"higher", "lower"}


def test_registry_rejects_duplicate() -> None:
    from molbench.core.errors import MBError

    registry = build_default_registry()
    with pytest.raises(MBError):
        registry.register(registry.get("validity"))


# ---------------------------------------------------------------- 统计
def test_bootstrap_reproducible() -> None:
    rng = np.random.default_rng(0)
    sample = rng.normal(0.5, 0.1, 200)
    first = bootstrap_ci(sample, b=200, seed=42)
    second = bootstrap_ci(sample, b=200, seed=42)
    assert first == second
    assert first[0] < first[1]


def test_bootstrap_tiny_sample() -> None:
    assert bootstrap_ci([1.0], b=100) is None


def test_diff_ci_detects_shift() -> None:
    a = np.full(200, 0.8)
    b = np.full(200, 0.2)
    delta, lo, hi = diff_ci(a, b, b_resample=200, seed=1)
    assert delta == pytest.approx(0.6)
    assert lo > 0
    assert verdict(delta, lo, hi) == "↑"


def test_compare_values_direction() -> None:
    result = compare_values(
        "fcd", 1, 2, 1.0, (0.9, 1.1), 2.0, (1.9, 2.1), direction="lower"
    )
    assert result is not None
    assert result.delta == pytest.approx(-1.0)
    assert result.verdict in {"↑", "↓", "≈"}


def test_normalize_direction() -> None:
    up = normalize({1: 0.1, 2: 0.9}, "higher")
    low = normalize({1: 0.1, 2: 0.9}, "lower")
    assert up[2] > up[1]
    assert low[1] > low[2]


# ---------------------------------------------------------------- FCD 数学
def test_frechet_identical_is_zero() -> None:
    rng = np.random.default_rng(0)
    data = rng.normal(size=(300, 8))
    mu = data.mean(axis=0)
    cov = np.cov(data, rowvar=False)
    assert frechet_distance(mu, cov, mu, cov) == pytest.approx(0.0, abs=1e-6)


def test_frechet_mean_shift() -> None:
    cov = np.eye(4)
    d = frechet_distance(np.zeros(4), cov, np.full(4, 1.0), cov)
    assert d == pytest.approx(4.0, abs=1e-6)


def test_frechet_rejects_nan() -> None:
    cov = np.eye(3)
    value = frechet_distance(np.zeros(3), cov, np.zeros(3), cov)
    assert not math.isnan(value)
