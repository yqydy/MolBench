"""分子指纹与分块相似度计算。

依赖 rdkit + numpy。对应 02 §3.3：0/1 矩阵 + float32 分块矩阵乘，
只累加不保存整张相似度矩阵，把内存从 O(n²) 降到 O(block·n)。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from rdkit import Chem, DataStructs
from rdkit.Chem import MACCSkeys, rdFingerprintGenerator

_DEFAULT_BLOCK = 1024
_MAX_FLOAT_BLOCK = 4096


@dataclass(frozen=True)
class FingerprintSpec:
    """指纹参数；``key()`` 进入缓存键。"""

    kind: str = "morgan"
    radius: int = 2
    nbits: int = 2048

    def key(self) -> str:
        return f"{self.kind}:{self.radius}:{self.nbits}"

    def to_dict(self) -> dict[str, object]:
        return {"kind": self.kind, "radius": self.radius, "nbits": self.nbits}


def _generator(spec: FingerprintSpec):
    if spec.kind == "maccs":
        return None
    return rdFingerprintGenerator.GetMorganGenerator(
        radius=spec.radius, fpSize=spec.nbits
    )


def mol_fingerprint(mol: Chem.Mol, spec: FingerprintSpec) -> np.ndarray:
    """单分子指纹，返回长度 nbits 的 uint8 数组。"""
    if spec.kind == "maccs":
        fp = MACCSkeys.GenMACCSKeys(mol)
        nbits = 167
    else:
        fp = _generator(spec).GetFingerprint(mol)
        nbits = spec.nbits
    arr = np.zeros(nbits, dtype=np.uint8)
    DataStructs.ConvertToNumpyArray(fp, arr)
    return arr


def build_matrix(mols: list[Chem.Mol], spec: FingerprintSpec) -> np.ndarray:
    """批量构建 (n, nbits) 的 0/1 uint8 矩阵。"""
    if not mols:
        return np.zeros((0, spec.nbits if spec.kind != "maccs" else 167), dtype=np.uint8)
    rows = [mol_fingerprint(mol, spec) for mol in mols]
    width = max(len(r) for r in rows)
    matrix = np.zeros((len(rows), width), dtype=np.uint8)
    for i, row in enumerate(rows):
        matrix[i, : len(row)] = row
    return matrix


def matrix_from_smiles(smiles: list[str], spec: FingerprintSpec) -> np.ndarray:
    """从规范化 SMILES 构建矩阵（跳过无法解析的行由调用方保证）。"""
    mols = [Chem.MolFromSmiles(s) for s in smiles]
    valid = [m for m in mols if m is not None]
    return build_matrix(valid, spec)


def _as_float(matrix: np.ndarray) -> np.ndarray:
    return np.ascontiguousarray(matrix, dtype=np.float32)


def tanimoto_sum(
    mat_a: np.ndarray,
    mat_b: np.ndarray | None = None,
    *,
    block: int = _DEFAULT_BLOCK,
    exclude_self: bool = True,
) -> tuple[float, int]:
    """分块累加相似度之和，返回 (总和, 对数)。

    Args:
        mat_a: (n, d) 0/1 矩阵。
        mat_b: (m, d)；None 表示与自身比较。
        block: 每次处理的行数。
        exclude_self: 自身比较时去掉对角线（T=1）。
    """
    a = _as_float(mat_a)
    same = mat_b is None
    b = a if same else _as_float(mat_b)
    n, m = a.shape[0], b.shape[0]
    if n == 0 or m == 0:
        return 0.0, 0
    norms_a = a.sum(axis=1)
    norms_b = b.sum(axis=1)
    bt = b.T if not same else None

    total = 0.0
    for start in range(0, n, block):
        chunk = a[start : start + block]
        sim = (chunk @ bt if bt is not None else chunk @ b.T) if same else chunk @ bt
        union = norms_a[start : start + block, None] + norms_b[None, :] - sim
        np.maximum(union, 1e-9, out=union)
        sim /= union
        if same and exclude_self:
            idx = np.arange(chunk.shape[0])
            sim[idx, start + idx] = 0.0
        total += float(sim.sum())
    if same and not exclude_self:
        return total, n * n
    if same:
        return total / 2.0, n * (n - 1) // 2
    return total, n * m


def similarity_blocks(
    mat_a: np.ndarray,
    mat_b: np.ndarray,
    *,
    block: int = _DEFAULT_BLOCK,
):
    """逐块产出 (行起始, 块内相似度矩阵)，供最近邻与阈值统计使用。"""
    a = _as_float(mat_a)
    b = _as_float(mat_b)
    if a.shape[0] == 0 or b.shape[0] == 0:
        return
    norms_a = a.sum(axis=1)
    norms_b = b.sum(axis=1)
    bt = b.T
    for start in range(0, a.shape[0], block):
        chunk = a[start : start + block]
        sim = chunk @ bt
        union = norms_a[start : start + block, None] + norms_b[None, :] - sim
        np.maximum(union, 1e-9, out=union)
        sim /= union
        yield start, sim


def nearest_neighbors(
    mat_a: np.ndarray,
    mat_b: np.ndarray,
    *,
    k: int = 1,
    block: int = _DEFAULT_BLOCK,
) -> tuple[np.ndarray, np.ndarray]:
    """返回 (相似度, 索引) 两个 (n, k) 数组。"""
    n = mat_a.shape[0]
    if n == 0 or mat_b.shape[0] == 0:
        return np.zeros((n, k), dtype=np.float32), np.zeros((n, k), dtype=np.int64)
    sims = np.zeros((n, k), dtype=np.float32)
    idxs = np.zeros((n, k), dtype=np.int64)
    for start, sim in similarity_blocks(mat_a, mat_b, block=block):
        take = min(k, sim.shape[1])
        part = np.argpartition(-sim, take - 1, axis=1)[:, :take]
        part_sim = np.take_along_axis(sim, part, axis=1)
        order = np.argsort(-part_sim, axis=1)
        sims[start : start + sim.shape[0]] = np.take_along_axis(part_sim, order, axis=1)
        idxs[start : start + sim.shape[0]] = np.take_along_axis(part, order, axis=1)
    return sims, idxs


def sample_indices(n: int, k: int | None, seed: int = 42) -> np.ndarray:
    """无放回抽样下标；k 为 None 或 ≥n 时返回全量（保持原序）。"""
    if k is None or k >= n:
        return np.arange(n)
    rng = np.random.default_rng(seed)
    picked = rng.choice(n, size=k, replace=False)
    return np.sort(picked)


def mean_pairwise_similarity(
    matrix: np.ndarray, *, sample: int | None = 5000, seed: int = 42
) -> tuple[float, int, int]:
    """返回 (平均两两相似度, 使用样本数, 总分子数)。

    平均两两相似度是总体均值的无偏估计（U 统计量），抽样只增大方差。
    """
    n = matrix.shape[0]
    idx = sample_indices(n, sample, seed)
    sub = matrix[idx]
    total, pairs = tanimoto_sum(sub)
    if pairs == 0:
        return 0.0, int(idx.size), n
    return total / pairs, int(idx.size), n
