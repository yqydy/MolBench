"""分子描述符与成药性规则。

依赖 rdkit。SA Score 使用 RDKit 自带的 Contrib/SA_Score 实现（库调用，不复制源码），
缺失时降级为 None 并在指标中标注。
"""

from __future__ import annotations

import importlib.util
import sys
from functools import lru_cache
from pathlib import Path

from rdkit import Chem
from rdkit.Chem import QED, Descriptors, RDConfig

_sas_module = None


def _load_sascorer():
    """惰性加载 SA_Score；缺失时返回 None。"""
    global _sas_module
    if _sas_module is not None:
        return _sas_module
    path = Path(RDConfig.RDContribDir) / "SA_Score" / "sascorer.py"
    if not path.exists():
        return None
    try:
        if str(path.parent) not in sys.path:
            sys.path.insert(0, str(path.parent))
        spec = importlib.util.spec_from_file_location("_mb_sascorer", path)
        module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
        assert spec and spec.loader
        spec.loader.exec_module(module)  # type: ignore[union-attr]
        _sas_module = module
        return module
    except Exception:  # noqa: BLE001
        return None


@lru_cache(maxsize=4096)
def sa_score(smiles: str) -> float | None:
    """合成可及性分数，1（易）~10（难）。"""
    module = _load_sascorer()
    if module is None:
        return None
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return None
    try:
        return float(module.calculateScore(mol))
    except Exception:  # noqa: BLE001
        return None


def qed_score(smiles: str) -> float | None:
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return None
    try:
        return float(QED.qed(mol))
    except Exception:  # noqa: BLE001
        return None


def physical_properties(smiles: str) -> dict[str, float] | None:
    """MW / LogP / TPSA / HBD / HBA / RotB。"""
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return None
    try:
        return {
            "mw": float(Descriptors.MolWt(mol)),
            "logp": float(Descriptors.MolLogP(mol)),
            "tpsa": float(Descriptors.TPSA(mol)),
            "hbd": float(Descriptors.NumHDonors(mol)),
            "hba": float(Descriptors.NumHAcceptors(mol)),
            "rotb": float(Descriptors.NumRotatableBonds(mol)),
        }
    except Exception:  # noqa: BLE001
        return None


LIPINSKI_LIMITS: dict[str, float] = {
    "mw": 500.0,
    "logp": 5.0,
    "hbd": 5.0,
    "hba": 10.0,
}


def lipinski_violations(props: dict[str, float]) -> int:
    """五项中违反的项数（MW/LogP/HBD/HBA 四项 + 可旋转键不参与）。"""
    count = 0
    for key, limit in LIPINSKI_LIMITS.items():
        if props.get(key, 0.0) > limit:
            count += 1
    return count


_pains_catalog = None


def pains_hits(smiles: str) -> int:
    """PAINS 命中数，0 表示未命中。"""
    global _pains_catalog
    if _pains_catalog is None:
        from rdkit.Chem import FilterCatalog

        params = FilterCatalog.FilterCatalogParams()
        params.AddCatalog(FilterCatalog.FilterCatalogParams.FilterCatalogs.PAINS)
        _pains_catalog = FilterCatalog.FilterCatalog(params)
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return 0
    try:
        return len(_pains_catalog.GetFilterMatches(mol))
    except Exception:  # noqa: BLE001
        return 0


def murcko_scaffold(smiles: str) -> str:
    """Murcko 骨架 SMILES；无环分子返回空串。"""
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return ""
    try:
        from rdkit.Chem.Scaffolds import MurckoScaffold

        return Chem.MolToSmiles(MurckoScaffold.GetScaffoldForMol(mol))
    except Exception:  # noqa: BLE001
        return ""


def brics_fragments(smiles: str, min_atoms: int = 4) -> list[str]:
    """BRICS 片段，过滤掉小于 min_atoms 的碎片并在片段内排序去重。"""
    from rdkit.Chem import BRICS

    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return []
    try:
        frags = BRICS.BRICSDecompose(mol, returnMols=False)
    except Exception:  # noqa: BLE001
        return []
    out: list[str] = []
    for frag in frags:
        small = Chem.MolFromSmiles(frag)
        if small is None or small.GetNumAtoms() < min_atoms:
            continue
        out.append(frag)
    return out
