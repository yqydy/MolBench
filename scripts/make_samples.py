"""生成示例数据（已知答案的四个"模型"输出 + 参考集）。

用法::

    python scripts/make_samples.py --out data/molbench/samples --n 500

构造逻辑见 04 §8.2：
- model_a_good   干净样本，Validity 1.0、Uniqueness 高
- model_b_collapse 少量骨架重复，Uniqueness 极低
- model_c_noisy  12% 字符扰动，Validity ≈0.88
- model_d_small  小样本，置信区间更宽
- ref.txt        参考集（训练集角色）
"""

from __future__ import annotations

import argparse
import random
from pathlib import Path

from rdkit import Chem

BASE = [
    "CC(=O)Oc1ccccc1C(=O)O", "CC(C)Cc1ccc(cc1)C(C)C(=O)O", "CN1C=NC2=C1C(=O)N(C)C(=O)N2C",
    "CC(=O)Nc1ccc(O)cc1", "Clc1ccccc1C(=O)Nc1ccc(cc1)S(=O)(=O)N", "CC(C)NCC(O)COc1cccc2ccccc12",
    "COc1ccc2[nH]cc(CCN)c2c1", "OC(=O)c1ccccc1O", "CCN(CC)CCNC(=O)c1ccc(N)cc1",
    "C1CCN(CC1)C(=O)c1ccncc1", "Cc1ccc(cc1)S(=O)(=O)N1CCN(CC1)c1ncccn1",
    "FC(F)(F)c1ccc(NC(=O)c2ccccc2)cc1", "COc1cc2c(cc1OC)CCN(C)C2",
    "O=C(O)c1ccc(cc1)N1CCN(CC1)c1ccccc1", "CC1=C(C(=O)OC(C)C)C(c2cccc(Cl)c2)NC(=O)N1",
    "Nc1ncnc2ncnc12", "OCCO", "CC(C)(C)OC(=O)N", "c1ccc2c(c1)ccc1ccccc12",
    "CCOC(=O)c1ccccc1N",
]

SUBSTITUENTS = ("C", "O", "F", "Cl", "N", "OC", "C(F)(F)F")


def mutate(smiles: str, rng: random.Random, times: int = 1) -> str | None:
    """在随机原子上接一个小取代基，返回新的合法 SMILES。"""
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return None
    for _ in range(times):
        candidates = [
            atom.GetIdx()
            for atom in mol.GetAtoms()
            if atom.GetTotalNumHs() > 0 and atom.GetSymbol() in {"C", "N", "O"}
        ]
        if not candidates:
            return None
        idx = rng.choice(candidates)
        rw = Chem.RWMol(mol)
        frag = Chem.MolFromSmiles(rng.choice(SUBSTITUENTS))
        if frag is None:
            return None
        combo = Chem.RWMol(Chem.CombineMols(rw, frag))
        base_atom = idx
        frag_atom = mol.GetNumAtoms()
        combo.AddBond(base_atom, frag_atom, Chem.BondType.SINGLE)
        try:
            new_mol = combo.GetMol()
            Chem.SanitizeMol(new_mol)
        except Exception:  # noqa: BLE001
            return None
        mol = new_mol
    return Chem.MolToSmiles(mol)


def perturb(smiles: str, rng: random.Random) -> str:
    """字符级扰动，制造无效分子。"""
    ops = rng.choice(["insert", "delete", "replace"])
    pos = rng.randrange(len(smiles))
    if ops == "insert":
        return smiles[:pos] + rng.choice("CNO()[]=1") + smiles[pos:]
    if ops == "delete":
        return smiles[:pos] + smiles[pos + 1 :]
    return smiles[:pos] + rng.choice("XQZ") + smiles[pos + 1 :]


def build_pool(rng: random.Random, n: int, times: int) -> list[str]:
    pool: list[str] = []
    guard = 0
    while len(pool) < n and guard < n * 60:
        guard += 1
        base = rng.choice(BASE)
        new = mutate(base, rng, times=rng.randint(1, times))
        if new:
            pool.append(new)
    return pool


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="data/molbench/samples")
    parser.add_argument("--n", type=int, default=500)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    rng = random.Random(args.seed)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    ref = build_pool(rng, args.n * 2, times=2)
    gen = build_pool(rng, args.n, times=3)

    (out / "ref.txt").write_text("\n".join(ref) + "\n", encoding="utf-8")
    (out / "model_a_good.txt").write_text("\n".join(gen) + "\n", encoding="utf-8")

    collapse = [gen[i % max(1, len(gen) // 40)] for i in range(args.n)]
    rng.shuffle(collapse)
    (out / "model_b_collapse.txt").write_text("\n".join(collapse) + "\n", encoding="utf-8")

    noisy = list(gen)
    for i in range(0, len(noisy), 8):
        noisy[i] = perturb(noisy[i], rng)
    (out / "model_c_noisy.txt").write_text("\n".join(noisy) + "\n", encoding="utf-8")

    small = gen[: max(50, args.n // 5)]
    (out / "model_d_small.txt").write_text("\n".join(small) + "\n", encoding="utf-8")

    for path in sorted(out.glob("*.txt")):
        lines = path.read_text(encoding="utf-8").strip().splitlines()
        valid = sum(1 for line in lines if Chem.MolFromSmiles(line))
        print(f"{path.name}: {len(lines)} 行, 有效 {valid}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
